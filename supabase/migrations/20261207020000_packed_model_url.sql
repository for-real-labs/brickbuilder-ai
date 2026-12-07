-- Mesh conversions and manual voxel edits persist their self-contained LDraw model here.
ALTER TABLE public.generations ADD COLUMN IF NOT EXISTS mpd_url text;
NOTIFY pgrst, 'reload schema';
