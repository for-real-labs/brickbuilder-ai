create table public.minifig_order_designs (
  session_id text primary key,
  sheet text not null,
  items jsonb not null,
  created_at timestamptz not null default now(),
  customer_emailed boolean not null default false,
  owner_emailed boolean not null default false
);
alter table public.minifig_order_designs enable row level security;
revoke all on public.minifig_order_designs from public, anon, authenticated, service_role;
grant select, insert, delete on public.minifig_order_designs to service_role;
grant update (customer_emailed, owner_emailed) on public.minifig_order_designs to service_role;
notify pgrst, 'reload schema';
