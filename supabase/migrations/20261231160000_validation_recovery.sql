-- Reserve both generation IDs before starting any work. A lease can expire during
-- a deploy, but two workers cannot insert or bill the same attempt twice.
create table public.validation_recoveries (
  validation_id uuid primary key references public.generations(id) on delete cascade,
  first_id uuid unique not null default gen_random_uuid(),
  second_id uuid unique not null default gen_random_uuid(),
  available_at timestamptz default now(),
  deadline timestamptz not null default now() + interval '4 hours',
  lease uuid
);
alter table public.validation_recoveries enable row level security;
revoke all on public.validation_recoveries from public, anon, authenticated;
grant select, update on public.validation_recoveries to service_role;
create index validation_recovery_pending on public.validation_recoveries(available_at)
  where available_at is not null;

create function public.claim_validation_recovery() returns jsonb
language sql security definer set search_path = '' as $$
  update public.validation_recoveries r
  set available_at = now() + interval '1 minute', lease = gen_random_uuid()
  where validation_id = (
    select validation_id from public.validation_recoveries
    where available_at <= now() order by available_at for update skip locked limit 1
  )
  returning to_jsonb(r) || jsonb_build_object('expired', deadline <= now(), 'admin_id', (
    select id from auth.users where lower(email) = 'jakejohnson3700@gmail.com'
      and email_confirmed_at is not null and is_anonymous is not true
  ));
$$;
revoke all on function public.claim_validation_recovery() from public, anon, authenticated;
grant execute on function public.claim_validation_recovery() to service_role;

-- Keep manual review notifications unchanged, including the support copy.
alter table public.generation_email_outbox add column automatic_validation boolean not null default false;
create function public.mark_automatic_validation() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  new.automatic_validation := exists (select 1 from public.validation_recoveries
    where new.generation_id in (first_id, second_id));
  return new;
end;
$$;
revoke all on function public.mark_automatic_validation() from public, anon, authenticated;
create trigger mark_automatic_validation before insert on public.generation_email_outbox
for each row when (new.validation_review) execute function public.mark_automatic_validation();

create or replace function public.alert_generation_failure() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  reason text;
begin
  if new.billing_livemode and new.status = 'failed' and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    if new.validation_source_id is not null and new.endpoint = 'pipModelCall'
        and not new.admin_validation and new.deleted_at is null then
      insert into public.validation_recoveries(validation_id) values (new.id) on conflict do nothing;
      return new;
    end if;
    if new.admin_validation and exists (
      select 1 from public.validation_recoveries where new.id in (first_id, second_id)
    ) then
      return new;
    end if;
    reason := coalesce(nullif(trim(current_setting('brickbuilder.failure_reason', true)), ''),
                       nullif(trim(new.error_message), ''), 'The worker did not record a cause.');
    reason := 'Reason: ' || left(regexp_replace(reason, '[[:space:]]+', ' ', 'g'), 1600) || E'\n\n';
    if new.validation_source_id is not null then
      insert into public.owner_failure_alerts(incident,subject,detail) values
        ('validation/' || new.id, 'Pip validation failed', reason ||
         'Review this model within 24 hours and email the customer when the fix is live. Source revision: '
         || new.validation_source_id || '. Validation: https://brickai-generations-viewer.vercel.app/?table=generations&view=detail&generation=' || new.id)
        on conflict do nothing;
    else
      insert into public.owner_failure_alerts(incident,subject,detail) values
        ('generation/' || new.id || '/' || gen_random_uuid(), 'Generation failed', reason ||
         'Model: https://brickbuilder.ai/?id=' || new.id || '&exact=1');
    end if;
  end if;
  return new;
end;
$$;

create or replace function public.alert_admin_validation_success() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if exists (select 1 from public.validation_recoveries where new.id in (first_id, second_id)) then
    return new;
  end if;
  if exists (
    select 1 from auth.users
    where id::text = new.user_id and lower(email) = 'jakejohnson3700@gmail.com'
      and email_confirmed_at is not null and is_anonymous is not true
  ) then
    insert into public.owner_failure_alerts(incident, subject, detail) values (
      'validation-success/' || new.id, 'Pip validation succeeded',
      'Your Pip validation passed. Open the validated model: https://brickbuilder.ai/?id=' || new.id || '&exact=1'
    ) on conflict (incident) do nothing;
  end if;
  return new;
end;
$$;

notify pgrst, 'reload schema';
