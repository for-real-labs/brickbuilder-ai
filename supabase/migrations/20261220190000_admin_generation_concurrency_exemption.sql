-- Exempt the verified admin account from the active generation cap.
CREATE OR REPLACE FUNCTION public.enforce_generation_concurrency_limit()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NEW.status IN ('queued', 'started', 'processing', 'ldr_processing', 'resizing') THEN
        IF NEW.user_type = 'authenticated' AND EXISTS (
            SELECT 1 FROM auth.users
            WHERE id::text = NEW.user_id
              AND lower(email) = 'jakejohnson3700@gmail.com'
              AND email_confirmed_at IS NOT NULL
              AND is_anonymous IS NOT TRUE
        ) THEN
            RETURN NEW;
        END IF;

        PERFORM pg_advisory_xact_lock(hashtextextended(
            'generation-limit:' || NEW.user_type || ':' || NEW.user_id, 0));
        IF (SELECT count(*) FROM public.generations
            WHERE user_id = NEW.user_id AND user_type = NEW.user_type
              AND status IN ('queued', 'started', 'processing', 'ldr_processing', 'resizing')) >= 3 THEN
            RAISE EXCEPTION 'BB_GENERATION_CONCURRENCY_LIMIT' USING ERRCODE = 'P0001';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.enforce_generation_concurrency_limit() FROM PUBLIC, anon, authenticated;
