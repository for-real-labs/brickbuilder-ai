-- Restore a verified snapshot when a later Pip draft is the newest usable revision.
create or replace function public.finalize_generation_restore() returns trigger
language plpgsql set search_path = '' as $$
declare source public.generations%rowtype;
begin
  if tg_op = 'UPDATE' then
    if new.restored_from_id is distinct from old.restored_from_id then
      raise exception 'BB_RESTORE_FORBIDDEN';
    end if;
    return new;
  end if;
  if new.restored_from_id is null then return new; end if;
  if current_user not in ('service_role', 'postgres') or new.endpoint <> 'updateModel'
     or new.status <> 'completed' then
    raise exception 'BB_RESTORE_FORBIDDEN';
  end if;

  select * into source from public.generations g
  where g.id = new.restored_from_id and g.generation_id = new.generation_id
    and g.user_id = new.user_id and g.user_type = new.user_type
    and g.status = 'completed' and to_jsonb(g)->>'deleted_at' is null
    and (g.ldr_url is not null or to_jsonb(g)->>'mpd_url' is not null);
  if not found then raise exception 'BB_RESTORE_SOURCE_CHANGED'; end if;

  -- assign_generation_version already holds the model's advisory lock.
  if not exists (
    select 1 from public.generations g where g.generation_id = new.generation_id
      and g.user_id = new.user_id and g.user_type = new.user_type
      and g.deleted_at is null and g.version > source.version
      and (g.status = 'completed' or (
        g.status = 'failed' and g.model_used_3d in ('pip-agent', 'fable-lean-v2-gpt-6.2-sol')
        and g.error_message = 'Fable could not finish a model that passes its checks. Download the unverified draft and its failed checks.'
      ))
  ) then raise exception 'BB_RESTORE_NOT_OLDER'; end if;

  new.endpoint := source.endpoint;
  new.mode := source.mode;
  new.restored_from_id := coalesce(source.restored_from_id, source.id);
  return new;
end;
$$;
