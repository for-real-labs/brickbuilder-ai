CREATE TABLE public.shipping_notices (
    order_id bigint NOT NULL REFERENCES public.orders(id),
    supplier_order_id text NOT NULL,
    stage text NOT NULL CHECK (stage IN ('shipped','delivered')),
    started_at timestamptz NOT NULL DEFAULT now(),
    provider_id text,
    PRIMARY KEY (order_id, supplier_order_id, stage)
);
ALTER TABLE public.shipping_notices ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.shipping_notices FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.shipping_notices TO service_role;
NOTIFY pgrst, 'reload schema';

-- Enqueue only an actual stage transition. A prior manual sync or a replay
-- may have already notified the buyer, even when no provider ID is available.
CREATE FUNCTION public.apply_shipping_notice(
    supplier_id text, new_stage text, observed timestamptz
) RETURNS bigint LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    purchase public.orders%ROWTYPE;
    outcome text;
BEGIN
    IF new_stage NOT IN ('shipped', 'delivered') THEN RETURN NULL; END IF;
    BEGIN
        SELECT * INTO STRICT purchase FROM public.orders
        WHERE supplier_order_id = supplier_id FOR UPDATE;
    EXCEPTION WHEN no_data_found OR too_many_rows THEN RETURN NULL;
    END;
    IF purchase.cancelled IS NOT FALSE OR purchase.fulfilled IS NOT TRUE
       OR lower(trim(purchase.supplier_used)) IS DISTINCT FROM 'brickwith' THEN
        RETURN NULL;
    END IF;
    outcome := public.record_brickwith_shipping(purchase.id, supplier_id, new_stage, NULL, observed);
    IF outcome = 'updated' THEN
        INSERT INTO public.shipping_notices(order_id, supplier_order_id, stage)
        VALUES (purchase.id, supplier_id, new_stage) ON CONFLICT DO NOTHING;
    ELSIF purchase.shipping_status IS DISTINCT FROM new_stage OR outcome NOT IN ('unchanged','stale') THEN
        RETURN NULL;
    END IF;
    RETURN purchase.id;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.apply_shipping_notice(text,text,timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.apply_shipping_notice(text,text,timestamptz) TO service_role;
