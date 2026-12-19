-- A paid retry must return the original ideas, even if another tab spent the last credit.
create table public.pip_idea_sets (
  user_id uuid not null, livemode boolean not null, id uuid not null,
  ideas jsonb not null, created_at timestamptz not null default now(),
  primary key (user_id,livemode,id),
  foreign key (user_id,livemode) references public.billing_accounts(user_id,livemode) on delete cascade
);
create index pip_idea_sets_created on public.pip_idea_sets(created_at);
alter table public.pip_idea_sets enable row level security;
revoke all on public.pip_idea_sets from public,anon,authenticated;

alter table public.billing_credit_history drop constraint billing_credit_history_kind_check;
alter table public.billing_credit_history add constraint billing_credit_history_kind_check
  check (kind in ('welcome','monthly','upgrade','generation','refund','purchase','purchase_refund',
                  'referral','viewer_reply','minifig_edit','pip_ideas'));

-- Passing NULL checks the balance or replays an existing result without spending.
create function public.billing_pip_ideas(p_user uuid, p_live boolean, p_id uuid, p_count integer, p_ideas jsonb)
returns jsonb language plpgsql security definer set search_path=public as $$
declare
  account public.billing_accounts;
  receipt text := 'ideas:' || p_id;
  existing jsonb;
  cost integer := case p_count when 9 then 10 when 3 then 5 end;
  monthly integer;
  purchased integer;
begin
  if not exists(select 1 from public.billing_settings where id and enabled and policy_version=2) then
    raise exception 'BB_BILLING_VERSION';
  end if;
  if cost is null then raise exception 'BB_IDEAS_INCOMPLETE'; end if;
  account := public.billing_account(p_user,p_live);
  select ideas into existing from public.pip_idea_sets where user_id=p_user and livemode=p_live and id=p_id;
  if found then
    if jsonb_array_length(existing) <> p_count then raise exception 'BB_IDEAS_INCOMPLETE'; end if;
    return existing;
  end if;
  if exists(select 1 from public.billing_credit_history where user_id=p_user and livemode=p_live
            and kind='pip_ideas' and reference=receipt) then
    raise exception 'BB_IDEAS_EXPIRED';
  end if;
  monthly := case when account.period_end > now() then least(cost,account.monthly_remaining) else 0 end;
  purchased := cost-monthly;
  if account.apple_remaining < purchased then raise exception 'BB_CREDITS_EXHAUSTED'; end if;
  if p_ideas is null then return '[]'::jsonb; end if;
  if jsonb_typeof(p_ideas) <> 'array' or jsonb_array_length(p_ideas) <> p_count or
    exists(select 1 from jsonb_array_elements(p_ideas) as item
           where nullif(item->>'prompt','') is null or nullif(item->>'ldr','') is null or nullif(item->>'png','') is null)
    then raise exception 'BB_IDEAS_INCOMPLETE';
  end if;
  update public.billing_accounts set monthly_remaining=monthly_remaining-monthly,apple_remaining=apple_remaining-purchased
    where user_id=p_user and livemode=p_live;
  insert into public.billing_credit_history(user_id,livemode,reference,kind,amount,bucket,period_start,apple_amount)
    values(p_user,p_live,receipt,'pip_ideas',-cost,case when monthly>0 then 'monthly' else 'apple' end,account.period_start,purchased);
  insert into public.pip_idea_sets(user_id,livemode,id,ideas) values(p_user,p_live,p_id,p_ideas);
  -- Keep only a short retry cache. The permanent ledger protects against charging expired IDs again.
  delete from public.pip_idea_sets where ctid in
    (select ctid from public.pip_idea_sets where created_at < now()-interval '1 day' limit 25 for update skip locked);
  return p_ideas;
end $$;
revoke all on function public.billing_pip_ideas(uuid,boolean,uuid,integer,jsonb) from public,anon,authenticated;
grant execute on function public.billing_pip_ideas(uuid,boolean,uuid,integer,jsonb) to service_role;
notify pgrst,'reload schema';
