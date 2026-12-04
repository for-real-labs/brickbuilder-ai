-- An operator registers only the verified replacement for each old subscription.
CREATE TABLE public.stripe_atlas_renewal_handoffs (
  legacy_subscription text PRIMARY KEY,
  atlas_schedule text NOT NULL UNIQUE,
  atlas_subscription text UNIQUE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  stripe_customer text NOT NULL,
  renewal_at timestamptz NOT NULL,
  completed_at timestamptz
);

ALTER TABLE public.stripe_atlas_renewal_handoffs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.stripe_atlas_renewal_handoffs FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.stripe_atlas_renewal_handoffs TO service_role;

-- Ownership and the existing invoice credit grant commit in one transaction.
CREATE FUNCTION public.billing_finish_atlas_renewal(
  p_user_id uuid, p_customer text, p_legacy_subscription text, p_atlas_schedule text, p_atlas_subscription text,
  p_version bigint, p_plan text, p_start timestamptz, p_end timestamptz, p_invoice text,
  p_allowance integer, p_cancel boolean
) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE
  wallet public.billing_accounts;
  transfer public.stripe_atlas_renewal_handoffs;
BEGIN
  SELECT * INTO wallet FROM public.billing_accounts
    WHERE user_id=p_user_id AND livemode FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;

  SELECT * INTO transfer FROM public.stripe_atlas_renewal_handoffs
    WHERE legacy_subscription=p_legacy_subscription AND atlas_schedule=p_atlas_schedule
      AND (atlas_subscription IS NULL OR atlas_subscription=p_atlas_subscription)
      AND user_id=p_user_id AND stripe_customer=p_customer AND renewal_at=p_start FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;

  IF transfer.completed_at IS NOT NULL THEN
    RETURN wallet.stripe_account='atlas' AND wallet.stripe_subscription_id=p_atlas_subscription;
  END IF;
  IF wallet.stripe_account<>'legacy' OR wallet.stripe_customer_id IS DISTINCT FROM p_customer
     OR wallet.stripe_subscription_id IS DISTINCT FROM p_legacy_subscription
     OR p_version<wallet.sync_version OR p_start>now() OR p_end<=now() OR p_end<=p_start
     OR p_invoice IS NULL OR p_plan NOT IN ('builder','creator') THEN
    RETURN false;
  END IF;

  UPDATE public.billing_accounts SET stripe_account='atlas', stripe_subscription_id=p_atlas_subscription
    WHERE user_id=p_user_id AND livemode;
  PERFORM public.billing_sync_subscription(
    p_user_id,true,p_customer,p_atlas_subscription,'active',p_cancel,p_version,
    p_plan,p_start,p_end,p_invoice,p_allowance
  );
  UPDATE public.stripe_atlas_renewal_handoffs SET atlas_subscription=p_atlas_subscription, completed_at=now()
    WHERE legacy_subscription=p_legacy_subscription;
  RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION public.billing_finish_atlas_renewal(
  uuid,text,text,text,text,bigint,text,timestamptz,timestamptz,text,integer,boolean
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.billing_finish_atlas_renewal(
  uuid,text,text,text,text,bigint,text,timestamptz,timestamptz,text,integer,boolean
) TO service_role;
