-- Leave historical rows unknown. has_parts_inventory cannot establish user intent.
alter table public.generations
  add column selected_design_mode text check (selected_design_mode in ('regular','existing_parts')),
  add column selected_inventory_sources jsonb check (jsonb_typeof(selected_inventory_sources) = 'array'),
  add column pip_design_mode text check (pip_design_mode in ('regular','existing_parts')),
  add column pip_inventory_sources jsonb check (jsonb_typeof(pip_inventory_sources) = 'array');

-- Only catalog names are examined here. Load inventories separately after disambiguation.
create function public.match_lego_set_names(brief text)
returns table(set_num text, name text)
language sql stable security invoker set search_path = '' as $$
  select s.set_num, s.name from public.lego_set_catalog s
  where length(s.name) >= 5 and strpos(lower(left(brief, 4000)), lower(s.name)) > 0
  order by length(s.name) desc, s.set_num limit 50
$$;
revoke execute on function public.match_lego_set_names(text) from public, anon, authenticated;
grant execute on function public.match_lego_set_names(text) to service_role;

-- Existing RLS policies limit reads to the owner and authorized viewer accounts.
grant select (selected_design_mode, selected_inventory_sources, pip_design_mode, pip_inventory_sources)
  on public.generations to authenticated;
