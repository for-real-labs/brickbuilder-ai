-- Start the grace period when the archive becomes available, even for a long build.
-- Failed customer validations still use the existing immediate recovery path.
create function public.schedule_idle_draft_validation() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if exists (select 1 from auth.users where id::text = new.user_id
             and lower(email) = 'jakejohnson3700@gmail.com')
     or exists (select 1 from public.generations where validation_source_id = new.id) then
    return new;
  end if;
  insert into public.validation_recoveries(validation_id, available_at, deadline)
    values (new.id, now() + interval '30 minutes', now() + interval '4 hours 30 minutes')
    on conflict (validation_id) do nothing;
  return new;
end;
$$;
revoke all on function public.schedule_idle_draft_validation() from public, anon, authenticated;
create trigger schedule_idle_draft_validation after insert or update of status on public.generations
for each row when (new.billing_livemode and new.endpoint = 'pipModelCall'
  and new.validation_source_id is null and new.deleted_at is null
  and new.status = 'failed' and new.model_used_3d in ('pip-agent', 'fable-lean-v2-gpt-6.2-sol')
  and new.error_message = 'Fable could not finish a model that passes its checks. Download the unverified draft and its failed checks.')
execute function public.schedule_idle_draft_validation();

-- a_enforce_single_draft_validation already locks the source before admission.
-- Whoever inserts first wins, including when a worker already leased the timer.
create function public.track_pip_validation_start() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  timer public.validation_recoveries%rowtype;
  description text;
begin
  select * into timer from public.validation_recoveries
    where validation_id = new.validation_source_id for update;
  if found then
    if new.id = timer.first_id then
      if timer.available_at is null then
        raise unique_violation using message = 'The scheduled validation was superseded';
      end if;
    elsif exists (select 1 from public.generations where id = timer.first_id) then
      if not new.admin_validation then
        raise unique_violation using message = 'Automatic validation already started';
      end if;
    elsif exists (select 1 from public.generations where id = new.validation_source_id
                  and validation_source_id is null) then
      update public.validation_recoveries set available_at = null, lease = null
        where validation_id = timer.validation_id;
    end if;
  end if;

  description := case
    when new.id = timer.first_id then 'Automatic attempt 1 of 2'
    when exists (select 1 from public.validation_recoveries where second_id = new.id)
      then 'Automatic attempt 2 of 2'
    when new.admin_validation then 'Manual admin validation'
    else 'Customer validation' end;
  insert into public.owner_failure_alerts(incident, subject, detail) values (
    'validation-start/' || new.id, 'Pip validation started',
    description || E' started.\nModel: https://brickbuilder.ai/?id=' || new.validation_source_id
      || E'&exact=1\nValidation: https://brickbuilder.ai/?id=' || new.id || '&exact=1'
  ) on conflict (incident) do nothing;
  return new;
end;
$$;
revoke all on function public.track_pip_validation_start() from public, anon, authenticated;
create trigger track_pip_validation_start after insert on public.generations
for each row when (new.billing_livemode and new.endpoint = 'pipModelCall'
  and new.validation_source_id is not null and new.status in ('started','queued','processing'))
execute function public.track_pip_validation_start();

-- Only confirm after the email provider returns a receipt. No customer address
-- or provider identifier is included in the owner notification.
create function public.confirm_validation_delivery() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if exists (select 1 from public.generations where id = new.generation_id and billing_livemode) then
    insert into public.owner_failure_alerts(incident, subject, detail) values (
      'validation-delivered/' || new.generation_id, 'Pip validation passed and customer emailed',
      E'Pip validated the model and the email provider accepted the customer email.\nModel: https://brickbuilder.ai/?id='
        || coalesce(new.review_revision_id, new.generation_id) || '&exact=1'
    ) on conflict (incident) do nothing;
  end if;
  return new;
end;
$$;
revoke all on function public.confirm_validation_delivery() from public, anon, authenticated;
create trigger confirm_validation_delivery after update of state on public.generation_email_outbox
for each row when (new.validation_review and new.state = 'sent' and old.state is distinct from new.state
  and new.provider_id is not null)
execute function public.confirm_validation_delivery();

notify pgrst, 'reload schema';
