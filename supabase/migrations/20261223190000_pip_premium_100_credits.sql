-- Change only the Premium branch. Historical refunds use the original ledger entry.
DO $$
DECLARE
  definition text := pg_get_functiondef('public.billing_reserve_generation()'::regprocedure);
  prior_price constant text := 'WHEN NEW.pip_premium THEN 200 ';
BEGIN
  IF strpos(definition, prior_price) = 0 THEN
    RAISE EXCEPTION 'Expected Premium reservation price was not found';
  END IF;
  EXECUTE replace(definition, prior_price, 'WHEN NEW.pip_premium THEN 100 ');
END $$;
