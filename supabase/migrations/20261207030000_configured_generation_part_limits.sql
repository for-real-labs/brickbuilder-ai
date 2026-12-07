ALTER TABLE public.generations
    ADD COLUMN IF NOT EXISTS max_parts_configured boolean;

COMMENT ON COLUMN public.generations.max_parts_configured IS
    'True identifies a requested limit when it equals the former 1000-piece default.';

NOTIFY pgrst, 'reload schema';
