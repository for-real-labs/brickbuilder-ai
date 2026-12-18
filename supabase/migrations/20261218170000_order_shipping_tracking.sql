ALTER TABLE public.orders
  ADD COLUMN shipping_status text CHECK (shipping_status IN ('tracking_available', 'shipped', 'out_for_delivery', 'delivered')),
  ADD COLUMN tracking_url text CHECK (tracking_url ~ '^https://t[.]17track[.]net/en#nums=[A-Z0-9]{8,40}$'),
  ADD COLUMN shipping_observed_at timestamptz,
  ADD COLUMN shipping_supplier_order_id text;

CREATE FUNCTION public.record_brickwith_shipping(
  p_order_id bigint,
  p_supplier_order_id text,
  p_status text,
  p_tracking_url text,
  p_observed_at timestamptz
) RETURNS text
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  order_row public.orders%ROWTYPE;
  stages text[] := ARRAY['tracking_available', 'shipped', 'out_for_delivery', 'delivered'];
BEGIN
  IF p_supplier_order_id IS NULL OR p_supplier_order_id !~ '^[0-9]{18}$'
     OR array_position(stages, p_status) IS NULL
     OR p_observed_at IS NULL OR NOT isfinite(p_observed_at)
     OR (p_tracking_url IS NOT NULL AND p_tracking_url !~ '^https://t[.]17track[.]net/en#nums=[A-Z0-9]{8,40}$') THEN
    RAISE EXCEPTION 'Invalid Brickwith shipping update' USING ERRCODE = '22023';
  END IF;

  SELECT * INTO order_row FROM public.orders WHERE id = p_order_id AND NOT cancelled FOR UPDATE;
  IF NOT FOUND THEN
    RETURN 'order_not_found';
  END IF;
  IF (nullif(trim(order_row.supplier_used), '') IS NOT NULL AND lower(trim(order_row.supplier_used)) <> 'brickwith')
     OR coalesce(nullif(trim(order_row.supplier_order_id), ''), p_supplier_order_id) <> p_supplier_order_id
     OR coalesce(order_row.shipping_supplier_order_id, p_supplier_order_id) <> p_supplier_order_id THEN
    RETURN 'supplier_mismatch';
  END IF;
  IF order_row.tracking_url IS NOT NULL AND p_tracking_url IS NOT NULL AND order_row.tracking_url <> p_tracking_url THEN
    RETURN 'tracking_conflict';
  END IF;
  IF array_position(stages, p_status) < array_position(stages, order_row.shipping_status)
     OR p_observed_at < order_row.shipping_observed_at THEN
    -- An older event can fill a missing link on the same verified parcel.
    IF order_row.tracking_url IS NULL AND p_tracking_url IS NOT NULL THEN
      UPDATE public.orders SET tracking_url = p_tracking_url WHERE id = p_order_id;
      RETURN 'updated';
    END IF;
    RETURN 'stale';
  END IF;
  IF order_row.shipping_status = p_status AND
     order_row.tracking_url IS NOT DISTINCT FROM coalesce(p_tracking_url, order_row.tracking_url) THEN
    RETURN 'unchanged';
  END IF;

  UPDATE public.orders
     SET shipping_status = p_status,
         tracking_url = coalesce(p_tracking_url, order_row.tracking_url),
         shipping_observed_at = p_observed_at,
         shipping_supplier_order_id = p_supplier_order_id
   WHERE id = p_order_id;
  RETURN 'updated';
END;
$$;

REVOKE EXECUTE ON FUNCTION public.record_brickwith_shipping(bigint, text, text, text, timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_brickwith_shipping(bigint, text, text, text, timestamptz) TO service_role;

NOTIFY pgrst, 'reload schema';
