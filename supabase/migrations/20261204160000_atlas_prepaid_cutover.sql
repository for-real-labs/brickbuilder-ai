CREATE TABLE public.stripe_atlas_prepaid_cutovers (
  legacy_subscription text PRIMARY KEY,
  atlas_subscription text UNIQUE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  stripe_customer text NOT NULL,
  legacy_invoice text NOT NULL,
  legacy_payment_method text NOT NULL,
  atlas_payment_method text NOT NULL,
  plan_key text NOT NULL CHECK (plan_key IN ('builder', 'creator')),
  renewal_at timestamptz NOT NULL,
  completed_at timestamptz
);
ALTER TABLE public.stripe_atlas_prepaid_cutovers ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.stripe_atlas_prepaid_cutovers FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.stripe_atlas_prepaid_cutovers TO service_role;

-- Switch the billing portal and invoice ownership without resetting paid time or credits.
CREATE FUNCTION public.billing_bind_atlas_prepaid_cutover(p_legacy_subscription text, p_atlas_subscription text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE migration public.stripe_atlas_prepaid_cutovers; wallet public.billing_accounts;
BEGIN
  SELECT * INTO migration FROM public.stripe_atlas_prepaid_cutovers
    WHERE legacy_subscription=p_legacy_subscription AND atlas_subscription=p_atlas_subscription FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  SELECT * INTO wallet FROM public.billing_accounts WHERE user_id=migration.user_id AND livemode FOR UPDATE;
  IF NOT FOUND OR wallet.stripe_customer_id IS DISTINCT FROM migration.stripe_customer THEN RETURN false; END IF;
  IF wallet.stripe_account='atlas' THEN RETURN wallet.stripe_subscription_id=p_atlas_subscription; END IF;
  IF wallet.stripe_account<>'legacy' OR wallet.stripe_subscription_id IS DISTINCT FROM p_legacy_subscription
     OR wallet.subscription_status<>'active' OR wallet.cancel_at_period_end
     OR wallet.period_end IS DISTINCT FROM migration.renewal_at OR wallet.plan_key<>migration.plan_key
     OR migration.renewal_at<=now() THEN RETURN false; END IF;
  UPDATE public.billing_accounts SET stripe_account='atlas', stripe_subscription_id=p_atlas_subscription
    WHERE user_id=wallet.user_id AND livemode;
  RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION public.billing_bind_atlas_prepaid_cutover(text,text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.billing_bind_atlas_prepaid_cutover(text,text) TO service_role;
