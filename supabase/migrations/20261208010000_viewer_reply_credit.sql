alter table public.billing_credit_history drop constraint billing_credit_history_kind_check;
alter table public.billing_credit_history add constraint billing_credit_history_kind_check
  check (kind in ('welcome','monthly','upgrade','generation','refund','purchase','purchase_refund','referral','viewer_reply'));

-- billing_account locks and refreshes this wallet before the receipt or balance is read.
create function public.billing_viewer_reply(p_user_id uuid, p_live boolean, p_generation uuid, p_request uuid)
returns integer language plpgsql security definer set search_path = public as $$
declare
  account public.billing_accounts;
  receipt text := 'viewer:' || p_generation::text || ':' || p_request::text;
  source text;
begin
  if not exists (select 1 from public.billing_settings where id and enabled and policy_version = 2) then
    raise exception 'BB_BILLING_VERSION';
  end if;
  account := public.billing_account(p_user_id, p_live);
  if exists (select 1 from public.billing_credit_history
             where user_id = p_user_id and livemode = p_live and reference = receipt and kind = 'viewer_reply') then
    return 1;
  end if;
  if account.period_end > now() and account.monthly_remaining >= 1 then
    source := 'monthly';
    update public.billing_accounts set monthly_remaining = monthly_remaining - 1
      where user_id = p_user_id and livemode = p_live;
  elsif account.apple_remaining >= 1 then
    source := 'apple';
    update public.billing_accounts set apple_remaining = apple_remaining - 1
      where user_id = p_user_id and livemode = p_live;
  else
    raise exception 'BB_CREDITS_EXHAUSTED';
  end if;
  insert into public.billing_credit_history(user_id, livemode, reference, kind, amount, bucket, period_start, apple_amount)
    values (p_user_id, p_live, receipt, 'viewer_reply', -1, source, account.period_start,
            case when source = 'apple' then 1 else 0 end);
  return 1;
end $$;
revoke all on function public.billing_viewer_reply(uuid, boolean, uuid, uuid) from public, anon, authenticated;
grant execute on function public.billing_viewer_reply(uuid, boolean, uuid, uuid) to service_role;
notify pgrst, 'reload schema';
