alter table public.generations add column admin_validation boolean not null default false;

create or replace function public.enforce_single_draft_validation() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.admin_validation and new.user_type = 'authenticated' then
    new.admin_validation := exists (
      select 1 from auth.users
      where id = new.user_id::uuid and lower(email) = 'jakejohnson3700@gmail.com'
        and email_confirmed_at is not null and is_anonymous is not true
    );
  else
    new.admin_validation := false;
  end if;

  perform 1 from public.generations where id = new.validation_source_id
    and (new.admin_validation or validation_source_id is null) for no key update;
  if not found or (not new.admin_validation and exists (
    select 1 from public.generations where validation_source_id = new.validation_source_id
      and not admin_validation
  )) then
    raise unique_violation using message = 'This draft already has a validation attempt';
  end if;

  return new;
end;
$$;

create function public.alert_validation_cancellation() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.owner_failure_alerts(incident, subject, detail) values (
    'validation/' || new.id, 'Pip validation cancelled',
    'Review this model within 24 hours and email the customer. Source revision: '
    || new.validation_source_id || '. Validation: https://brickai-generations-viewer.vercel.app/?table=generations&view=detail&generation=' || new.id
  ) on conflict do nothing;
  return new;
end;
$$;
revoke all on function public.alert_validation_cancellation() from public, anon, authenticated;

create trigger alert_validation_cancellation after update of status on public.generations
for each row when (new.billing_livemode and new.validation_source_id is not null
  and not new.admin_validation and new.status = 'cancelled' and old.status is distinct from new.status)
execute function public.alert_validation_cancellation();

notify pgrst, 'reload schema';
