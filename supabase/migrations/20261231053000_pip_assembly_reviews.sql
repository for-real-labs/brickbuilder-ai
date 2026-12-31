-- No direct browser reads, including previews of unapproved geometry.
create table public.pip_assembly_sources (
  generation_id uuid primary key references public.generations(id) on delete cascade,
  drawing jsonb not null
);
create table public.pip_assembly_reviews (
  id uuid primary key default gen_random_uuid(),
  generation_id uuid references public.pip_assembly_sources(generation_id) on delete set null,
  fingerprint text not null unique check (fingerprint ~ '^[0-9a-f]{64}$'),
  title text not null,
  recipe jsonb not null,
  indices jsonb not null,
  status text not null default 'pending' check (status in ('pending','approved','needs_work','rejected','disabled')),
  revision integer not null default 0,
  note text not null default '',
  created_at timestamptz not null default now(),
  reviewed_at timestamptz,
  reviewed_by uuid,
  notified_at timestamptz
);
create index pip_review_queue on public.pip_assembly_reviews(status,created_at desc,id);
alter table public.pip_assembly_reviews enable row level security;
alter table public.pip_assembly_sources enable row level security;
revoke all on public.pip_assembly_reviews, public.pip_assembly_sources from public, anon, authenticated, service_role;
grant select,insert on public.pip_assembly_reviews, public.pip_assembly_sources to service_role;
grant update(status,revision,note,reviewed_at,reviewed_by) on public.pip_assembly_reviews to service_role;

-- One durable digest per UTC day. New arrivals after a digest wait for the next one.
create function public.queue_pip_assembly_digest() returns void
language plpgsql security definer set search_path = '' as $$
declare
  today date := (now() at time zone 'UTC')::date;
  incident_key text := 'pip-assemblies/' || today::text;
  pending uuid[];
begin
  if extract(hour from now() at time zone 'UTC') < 15 then return; end if;
  if exists(select 1 from public.owner_failure_alerts where incident=incident_key) then return; end if;
  select array_agg(id order by created_at desc,id) into pending from public.pip_assembly_reviews
    where status='pending' and notified_at is null;
  if pending is null then return; end if;
  insert into public.owner_failure_alerts(incident,subject,detail) values
   (incident_key,'Pip assembly review',
    cardinality(pending)::text || ' new assemblies are waiting for review.' || E'\n\n' ||
    'https://brickbuilder.ai/admin/assembly-reviews?candidate=' || pending[1]::text ||
    E'\n\nSign in with your BrickBuilder admin account. Opening this link makes no changes.')
    on conflict do nothing;
  if found then
    update public.pip_assembly_reviews set notified_at=now() where id=any(pending);
  end if;
end $$;
revoke all on function public.queue_pip_assembly_digest() from public,anon,authenticated;
grant execute on function public.queue_pip_assembly_digest() to service_role;
