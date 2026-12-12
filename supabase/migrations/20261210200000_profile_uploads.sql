-- Original model bytes live in the owner-only generation-output bucket.
alter table public.generations add column uploaded_filename text;
grant select (uploaded_filename) on public.generations to authenticated;
do $$
declare columns text;
begin
  select string_agg(quote_ident(attname), ', ' order by attnum) into columns
    from pg_attribute where attrelid = 'public.latest_generations'::regclass and attnum > 0 and not attisdropped;
  execute format('create or replace view public.latest_generations with (security_invoker=true) as
    select distinct on (user_id,user_type,generation_id) %s, uploaded_filename
    from public.generations where deleted_at is null order by user_id,user_type,generation_id,version desc', columns);
end $$;
notify pgrst, 'reload schema';
