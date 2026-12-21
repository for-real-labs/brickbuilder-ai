create function public.alert_admin_validation_success() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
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
revoke all on function public.alert_admin_validation_success() from public, anon, authenticated;

create trigger alert_admin_validation_success after update of status on public.generations
for each row when (new.billing_livemode and new.admin_validation and new.endpoint = 'pipModelCall'
  and new.user_type = 'authenticated' and new.validation_source_id is not null and new.deleted_at is null
  and new.status = 'completed' and old.status is distinct from new.status)
execute function public.alert_admin_validation_success();

create function public.claim_owner_failure_alert(p_include_validation_success boolean)
returns setof public.owner_failure_alerts
language sql set search_path = '' as $$
  update public.owner_failure_alerts set available_at = now() + interval '2 minutes', lease = gen_random_uuid()
  where incident = (
    select incident from public.owner_failure_alerts
    where sent_at is null and available_at <= now()
      and (p_include_validation_success or subject <> 'Pip validation succeeded')
    order by available_at for update skip locked limit 1
  )
  returning *;
$$;
revoke all on function public.claim_owner_failure_alert(boolean) from public, anon, authenticated;
grant execute on function public.claim_owner_failure_alert(boolean) to service_role;

-- Older workers can continue delivering existing alerts during the rollout.
create or replace function public.claim_owner_failure_alert() returns setof public.owner_failure_alerts
language sql set search_path = '' as $$
  select * from public.claim_owner_failure_alert(false);
$$;

notify pgrst, 'reload schema';
