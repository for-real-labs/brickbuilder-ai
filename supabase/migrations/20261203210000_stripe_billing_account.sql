ALTER TABLE public.billing_accounts
  ADD COLUMN stripe_account text NOT NULL DEFAULT 'legacy'
  CHECK (stripe_account = 'legacy' OR (stripe_account = 'atlas' AND livemode));
