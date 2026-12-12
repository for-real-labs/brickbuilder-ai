create table public.minifig_edits (
  id uuid not null, user_id uuid not null references auth.users(id) on delete cascade,
  livemode boolean not null, artwork jsonb not null,
  title text not null, parent uuid, created_at timestamptz not null default now(),
  primary key (user_id, livemode, id)
);
alter table public.minifig_edits enable row level security;
revoke all on public.minifig_edits from anon, authenticated;
grant select, insert on public.minifig_edits to service_role;

alter table public.billing_credit_history drop constraint billing_credit_history_kind_check;
alter table public.billing_credit_history add constraint billing_credit_history_kind_check
  check (kind in ('welcome','monthly','upgrade','generation','refund','purchase','purchase_refund','referral','viewer_reply','minifig_edit'));

create function public.commit_minifig_edit(p_user uuid, p_live boolean, p_id uuid, p_artwork jsonb, p_title text, p_parent uuid)
returns jsonb language plpgsql security definer set search_path=public as $$
declare
  account public.billing_accounts;
  existing jsonb;
  monthly integer;
  apple integer;
begin
  if not exists(select 1 from public.billing_settings where id and enabled and policy_version=2) then
    raise exception 'BB_BILLING_VERSION';
  end if;
  account := public.billing_account(p_user,p_live);
  select artwork into existing from public.minifig_edits where user_id=p_user and livemode=p_live and id=p_id;
  if found then return existing; end if;
  monthly := case when account.period_end > now() then least(10, account.monthly_remaining) else 0 end;
  apple := 10-monthly;
  if account.apple_remaining < apple then raise exception 'BB_CREDITS_EXHAUSTED'; end if;
  update public.billing_accounts set monthly_remaining=monthly_remaining-monthly, apple_remaining=apple_remaining-apple
    where user_id=p_user and livemode=p_live;
  insert into public.billing_credit_history(user_id,livemode,reference,kind,amount,bucket,period_start,apple_amount)
    values(p_user,p_live,'minifig:'||p_id,'minifig_edit',-10,case when monthly>0 then 'monthly' else 'apple' end,account.period_start,apple);
  insert into public.minifig_edits(id,user_id,livemode,artwork,title,parent) values(p_id,p_user,p_live,p_artwork,p_title,p_parent);
  return p_artwork;
end $$;
revoke all on function public.commit_minifig_edit(uuid,boolean,uuid,jsonb,text,uuid) from public,anon,authenticated;
grant execute on function public.commit_minifig_edit(uuid,boolean,uuid,jsonb,text,uuid) to service_role;
notify pgrst,'reload schema';
