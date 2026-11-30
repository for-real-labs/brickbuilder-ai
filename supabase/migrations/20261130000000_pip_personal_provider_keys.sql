alter table public.user_provider_keys drop constraint user_provider_keys_provider_check;
alter table public.user_provider_keys add constraint user_provider_keys_provider_check
  check (provider in ('openai', 'anthropic', 'jev'));

create or replace function public.guard_personal_billing()
returns trigger language plpgsql set search_path = public as $$
begin
  if tg_op = 'UPDATE' and new.personal_billing is distinct from old.personal_billing then
    raise exception 'Personal billing cannot change after admission';
  end if;
  if new.personal_billing and (
    current_user not in ('service_role', 'postgres', 'supabase_admin')
    or new.user_type <> 'authenticated'
    or new.endpoint not in ('llmToBricks', 'novaToBricks', 'pipModelCall')
  ) then
    raise exception 'Invalid personal billing admission';
  end if;
  return new;
end $$;
