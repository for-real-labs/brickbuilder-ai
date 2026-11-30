-- NULL keeps existing and manually handled postcards outside the worker.
alter table public.orders
  add column postcard_status text check (postcard_status in
    ('pending', 'submitting', 'sent', 'review')),
  add column postcard_attempts integer not null default 0,
  add column postcard_available_at timestamptz not null default now(),
  add column postcard_job_id bigint unique,
  add column if not exists cost_of_goods_sold numeric;

create index orders_pending_postcards on public.orders (postcard_available_at)
  where postcard_status = 'pending' and not cancelled and not coalesce(fulfilled, false);

-- Record confirmation and the fixed accounting allowance in one update.
create function public.record_postcard_cost() returns trigger language plpgsql
set search_path = '' as $$
begin
  if old.postcard_job_id is null and new.postcard_job_id is not null then
    new.cost_of_goods_sold := coalesce(new.cost_of_goods_sold, 0) + 4.00;
  end if;
  return new;
end;
$$;
create trigger orders_record_postcard_cost before update of postcard_job_id on public.orders
for each row execute function public.record_postcard_cost();
