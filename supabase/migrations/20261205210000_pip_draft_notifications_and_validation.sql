-- Keep historical attempts, including cancelled and soft-deleted attempts.
create index if not exists generations_validation_source_idx
  on public.generations (validation_source_id, created_at, id)
  where validation_source_id is not null;

create function public.enforce_single_draft_validation() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.validation_source_id is null then return new; end if;

  perform 1 from public.generations where id = new.validation_source_id
    and validation_source_id is null for no key update;
  if not found or exists (
    select 1 from public.generations where validation_source_id = new.validation_source_id
  ) then
    raise unique_violation using message = 'This draft already has a validation attempt';
  end if;
  return new;
end;
$$;
revoke all on function public.enforce_single_draft_validation() from public, anon, authenticated;

-- Run before billing admission and serialize requests for the same draft.
create trigger a_enforce_single_draft_validation before insert on public.generations
for each row when (new.validation_source_id is not null)
execute function public.enforce_single_draft_validation();

alter table public.generation_email_outbox add column unverified_draft boolean not null default false;

create or replace function public.queue_generation_completion_email() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  draft_ready boolean := new.status = 'failed' and new.endpoint = 'pipModelCall'
    and new.error_message = 'Fable could not finish a model that passes its checks. Download the unverified draft and its failed checks.';
begin
  if new.notification_email is not null and new.validation_source_id is null
    and public.generation_can_send_ready_email(new.endpoint)
    and (new.status = 'completed' or draft_ready is true) then
    insert into public.generation_email_outbox(generation_id, email, origin, title, unverified_draft)
    values (new.id, new.notification_email, new.notification_origin,
      left(coalesce(nullif(new.name,''),'Your brick model'),120), coalesce(draft_ready, false))
    on conflict (generation_id) do nothing;
  end if;
  return new;
end;
$$;

-- Refund validation even when its original monthly allowance has expired.
create or replace function public.billing_refund_generation() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  charge public.billing_credit_history;
  a public.billing_accounts;
  refunded bigint;
  monthly_expired boolean;
  refund_bucket text;
begin
  if new.status not in ('failed','cancelled') or old.status in ('failed','cancelled') then return new; end if;
  select * into charge from public.billing_credit_history where reference = new.id::text and kind = 'generation';
  if not found then return new; end if;
  a := public.billing_account(charge.user_id, charge.livemode);
  monthly_expired := charge.bucket = 'monthly'
    and (charge.period_start is distinct from a.period_start or a.period_end <= now());
  if monthly_expired and charge.apple_amount = 0 and new.validation_source_id is null then return new; end if;
  refund_bucket := case when monthly_expired and new.validation_source_id is not null then 'bonus' else charge.bucket end;

  insert into public.billing_credit_history(user_id, livemode, reference, kind, amount, bucket, period_start, apple_amount)
  values (a.user_id, a.livemode, charge.reference, 'refund', -charge.amount,
    refund_bucket, charge.period_start, charge.apple_amount)
  on conflict do nothing returning id into refunded;
  if refunded is not null then
    update public.billing_accounts
    set monthly_remaining = monthly_remaining
          + case when charge.bucket = 'monthly' and not monthly_expired then -charge.amount - charge.apple_amount else 0 end,
        apple_remaining = apple_remaining + charge.apple_amount,
        bonus_remaining = bonus_remaining
          + case when refund_bucket = 'bonus' then -charge.amount - charge.apple_amount else 0 end,
        bonus_used = greatest(0, bonus_used
          - case when charge.bucket = 'bonus' and charge.period_start = a.bonus_period_start then -charge.amount else 0 end)
    where user_id = a.user_id and livemode = a.livemode;
  end if;
  return new;
end;
$$;

notify pgrst, 'reload schema';
