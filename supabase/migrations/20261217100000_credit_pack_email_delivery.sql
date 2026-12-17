-- Keep confirmation records without requiring write access to Stripe payments.
CREATE TABLE public.credit_pack_email_delivery (
    delivery_key text PRIMARY KEY,
    provider_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.credit_pack_email_delivery ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.credit_pack_email_delivery FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.credit_pack_email_delivery TO service_role;
CREATE POLICY service_credit_pack_email_delivery ON public.credit_pack_email_delivery
    FOR ALL TO service_role USING (true) WITH CHECK (true);
