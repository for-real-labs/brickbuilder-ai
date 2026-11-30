create table public.owner_failure_alerts (
  incident text primary key,
  subject text not null,
  detail text not null,
  available_at timestamptz not null default now(),
  lease uuid,
  sent_at timestamptz
);
alter table public.owner_failure_alerts enable row level security;
revoke all on public.owner_failure_alerts from public, anon, authenticated;
grant select, insert, update on public.owner_failure_alerts to service_role;
create index owner_failure_alerts_ready on public.owner_failure_alerts(available_at) where sent_at is null;

create function public.claim_owner_failure_alert() returns setof public.owner_failure_alerts
language sql set search_path = '' as $$
  update public.owner_failure_alerts set available_at=now()+interval '2 minutes', lease=gen_random_uuid()
  where incident=(select incident from public.owner_failure_alerts
    where sent_at is null and available_at<=now() order by available_at for update skip locked limit 1)
  returning *;
$$;
revoke all on function public.claim_owner_failure_alert() from public, anon, authenticated;
grant execute on function public.claim_owner_failure_alert() to service_role;

create function public.alert_generation_failure() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.billing_livemode and new.status = 'failed' and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    insert into public.owner_failure_alerts(incident,subject,detail) values
      ('generation/' || new.id || '/' || gen_random_uuid(), 'Generation failed',
       'Generation ' || new.id || ' entered failed status. Check its error_message and backend logs. Model: https://brickbuilder.ai/?id=' || new.id || '&exact=1');
  end if;
  return new;
end;
$$;
revoke all on function public.alert_generation_failure() from public, anon, authenticated;
create trigger owner_generation_failure after insert or update of status on public.generations
for each row execute function public.alert_generation_failure();

create function public.alert_postcard_review() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.owner_failure_alerts(incident,subject,detail) values
    ('postcard-review/' || new.id || '/' || new.postcard_attempts, 'Postcard needs review',
     'Order ' || new.id || case when old.postcard_status = 'submitting'
     then ': submission may have reached MyPostcard. Check the supplier receipts before retrying.'
     else ': postcard preparation failed before submission. Check the worker logs.' end)
    on conflict do nothing;
  return new;
end;
$$;
revoke all on function public.alert_postcard_review() from public, anon, authenticated;
create trigger owner_postcard_review after update of postcard_status on public.orders
for each row when (new.postcard_status='review' and old.postcard_status is distinct from new.postcard_status)
execute function public.alert_postcard_review();

-- A supplier receipt confirms purchase. Continue checking for print/postage failures.
alter table public.orders add column postcard_check_at timestamptz,
  add column postcard_postage_status text;
update public.orders set postcard_check_at=now() where postcard_job_id is not null;
create index orders_postcard_checks on public.orders(postcard_check_at) where postcard_check_at is not null;
create function public.schedule_postcard_check() returns trigger language plpgsql set search_path='' as $$
begin
  new.postcard_check_at := now()+interval '1 hour';
  return new;
end;
$$;
create trigger orders_postcard_check before update of postcard_job_id on public.orders
for each row when (new.postcard_job_id is not null and new.postcard_job_id is distinct from old.postcard_job_id)
execute function public.schedule_postcard_check();
