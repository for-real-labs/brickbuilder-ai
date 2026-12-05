-- Shared edits may fork a viewable Pip draft. Private and unfinished jobs stay protected.
create or replace function public.guard_generation_fork_source() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' then
    if new.forked_from_id is distinct from old.forked_from_id then
      raise exception 'BB_FORK_SOURCE_FORBIDDEN';
    end if;
  elsif new.forked_from_id is not null then
    if current_user not in ('service_role', 'postgres') or new.id <> new.generation_id
      or not exists (
        select 1 from public.generations source
        where source.id = new.forked_from_id and source.deleted_at is null
          and (source.user_id, source.user_type) is distinct from (new.user_id, new.user_type)
          and (source.status = 'completed' or (
            new.endpoint = 'pipModelCall'
            and source.status = 'failed'
            and source.model_used_3d in ('pip-agent', 'fable-lean-v2-gpt-6.2-sol')
            and (source.validation_source_id is not null
              or source.error_message = 'Fable could not finish a model that passes its checks. Download the unverified draft and its failed checks.')
          ))
      )
    then
      raise exception 'BB_FORK_SOURCE_FORBIDDEN';
    end if;
  end if;
  return new;
end;
$$;
