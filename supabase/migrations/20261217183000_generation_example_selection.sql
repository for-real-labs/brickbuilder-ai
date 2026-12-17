ALTER TABLE public.generations ADD COLUMN IF NOT EXISTS example_selection jsonb;

GRANT SELECT (example_selection) ON public.generations TO authenticated;
GRANT SELECT (example_selection), UPDATE (example_selection) ON public.generations TO service_role;

COMMENT ON COLUMN public.generations.example_selection IS
  'Pip example references presented to the model, its explicit choice, and the starting model used. NULL means unrecorded.';
