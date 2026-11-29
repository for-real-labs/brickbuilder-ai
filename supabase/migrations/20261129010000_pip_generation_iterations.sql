-- Pip emits one usage record per completed model turn. Its step-zero example
-- search shares the source tag. Titles and other calls have their own sources.
create function public.pip_generation_iterations(row_id uuid, usage jsonb)
returns integer language sql immutable strict parallel safe set search_path = '' as $$
  select count(*) filter (where entry->>'model' not like 'jev-%')::integer
  from jsonb_array_elements(
    case when jsonb_typeof(usage->'calls') = 'array' then usage->'calls' end
  ) as calls(entry)
  where entry->>'usage_source' = 'fable-' || row_id::text
    and entry->>'model' <> ''
  having count(*) > 0
$$;

alter table public.generations add column iterations integer generated always as (
  case when model_used_3d in ('pip-agent', 'fable-lean-v2-gpt-6.2-sol')
    then public.pip_generation_iterations(id, ai_usage) end
) stored;

comment on column public.generations.iterations is
  'Completed Pip build-model turns in this generation’s latest usage checkpoint. NULL when no Pip usage is recorded.';

notify pgrst, 'reload schema';
