-- The viewer labels each version using its own billing tier.
-- Existing row policies still control access to generations.
grant select (pip_premium) on public.generations to authenticated;

notify pgrst, 'reload schema';
