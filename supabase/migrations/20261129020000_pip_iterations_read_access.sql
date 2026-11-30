-- Match the viewer's cost read access. Existing generation row policies still apply.
grant select (iterations) on public.generations to authenticated;

notify pgrst, 'reload schema';
