-- Preserve the public draft message while passing checker findings to the owner outbox
-- in the same transaction as the status change. No private diagnostic on the model row.
create function public.record_generation_failure(p_id uuid, p_error_message text, p_reason text)
returns void language plpgsql security invoker set search_path = '' as $$
begin
  perform set_config('brickbuilder.failure_reason', left(p_reason, 1600), true);
  update public.generations set status = 'failed', error_message = p_error_message, updated_at = now()
    where id = p_id and status <> 'cancelled';
  perform set_config('brickbuilder.failure_reason', '', true);
end;
$$;
revoke all on function public.record_generation_failure(uuid, text, text) from public, anon, authenticated;
grant execute on function public.record_generation_failure(uuid, text, text) to service_role;

create or replace function public.alert_generation_failure() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  reason text;
begin
  if new.billing_livemode and new.status = 'failed' and (tg_op = 'INSERT' or old.status is distinct from new.status) then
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
notify pgrst, 'reload schema';
