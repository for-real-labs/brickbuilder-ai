-- Atlas invoice delivery can be recorded with the Stripe key limited to invoice reads.
CREATE TABLE public.atlas_invoice_email_delivery (
    delivery_key text PRIMARY KEY,
    provider_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.atlas_invoice_email_delivery ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.atlas_invoice_email_delivery FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.atlas_invoice_email_delivery TO service_role;
CREATE POLICY service_atlas_invoice_email_delivery ON public.atlas_invoice_email_delivery
    FOR ALL TO service_role USING (true) WITH CHECK (true);
