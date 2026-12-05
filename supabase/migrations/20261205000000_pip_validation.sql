-- Link each paid repair attempt to the exact draft it validates.
alter table public.generations add column validation_source_id uuid;
grant select (validation_source_id) on public.generations to authenticated;

-- Preserve the existing view projection, including its column order and privacy grants.
do $$
declare columns text;
begin
  select string_agg(quote_ident(attname), ', ' order by attnum) into columns
    from pg_attribute where attrelid = 'public.latest_generations'::regclass and attnum > 0 and not attisdropped;
  execute format('create or replace view public.latest_generations with (security_invoker=true) as
    select distinct on (user_id,user_type,generation_id) %s, validation_source_id
    from public.generations where deleted_at is null order by user_id,user_type,generation_id,version desc', columns);
end $$;

create or replace function public.alert_generation_failure() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.billing_livemode and new.status = 'failed' and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    if new.validation_source_id is not null then
      insert into public.owner_failure_alerts(incident,subject,detail) values
        ('validation/' || new.id, 'Pip validation failed',
         'Review this model within 24 hours and email the customer when the fix is live. Source revision: '
         || new.validation_source_id || '. Validation: https://brickai-generations-viewer.vercel.app/?table=generations&view=detail&generation=' || new.id)
        on conflict do nothing;
    else
      insert into public.owner_failure_alerts(incident,subject,detail) values
        ('generation/' || new.id || '/' || gen_random_uuid(), 'Generation failed',
         'Generation ' || new.id || ' entered failed status. Check its error_message and backend logs. Model: https://brickbuilder.ai/?id=' || new.id || '&exact=1');
    end if;
  end if;
  return new;
end;
$$;
notify pgrst, 'reload schema';
