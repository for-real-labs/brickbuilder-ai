alter table public.generation_email_outbox add column review_revision_id uuid;
create unique index generation_review_revision_idx on public.generation_email_outbox (review_revision_id)
  where review_revision_id is not null;

create or replace function public.guard_saved_generation() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' then
    if new.saved_from_id is distinct from old.saved_from_id then
      raise exception 'BB_SAVED_SOURCE_FORBIDDEN';
    end if;
  elsif new.saved_from_id is not null then
    if current_user not in ('service_role', 'postgres')
      or new.status <> 'completed' or new.user_type <> 'authenticated'
      or not exists (select 1 from public.generations where id = new.saved_from_id and status = 'completed') then
      raise exception 'BB_SAVED_SOURCE_FORBIDDEN';
    end if;
    if new.id <> new.generation_id then
      if new.endpoint <> 'updateModel' or not exists (
        select 1 from public.generation_email_outbox where generation_id = new.saved_from_id
          and review_revision_id = new.id and validation_review
      ) then
        raise exception 'BB_SAVED_SOURCE_FORBIDDEN';
      end if;
      new.endpoint := 'pipModelCall';
      new.mode := 'all_parts';
    end if;
  end if;
  return new;
end;
$$;

-- Allocate the version and apply manual-edit admission before setting the endpoint.
drop trigger generations_00_saved_source on public.generations;
create trigger zz_generations_saved_source before insert or update of saved_from_id on public.generations
for each row execute function public.guard_saved_generation();

create or replace function public.validation_review_email(p_id uuid, p_admin_id uuid, p_origin text, p_queue boolean)
returns text language plpgsql security definer set search_path = '' as $$
declare
  validated public.generations%rowtype;
  draft public.generations%rowtype;
  recipient text;
  revision_id uuid;
  delivery_state text;
begin
  if not exists (
    select 1 from auth.users where id = p_admin_id
      and lower(email) = 'jakejohnson3700@gmail.com'
      and email_confirmed_at is not null and is_anonymous is not true
  ) then
    return null;
  end if;

  select * into validated from public.generations where id = p_id and user_id = p_admin_id::text
    and user_type = 'authenticated' and endpoint = 'pipModelCall' and status = 'completed'
    and deleted_at is null and admin_validation and validation_source_id is not null
    and (ldr_url is not null or mpd_url is not null);
  if not found then return null; end if;

  select state into delivery_state from public.generation_email_outbox
    where generation_id = p_id and validation_review;
  if found then return case when delivery_state = 'sending' then 'pending' else delivery_state end; end if;

  with recursive sources as (
    select g.id, g.user_id, g.admin_validation, g.validation_source_id,
      array[g.id] as visited
    from public.generations g where g.id = validated.validation_source_id and g.deleted_at is null
    union all
    select g.id, g.user_id, g.admin_validation, g.validation_source_id,
      s.visited || g.id
    from sources s join public.generations g on g.id = s.validation_source_id
    where s.user_id = p_admin_id::text and s.admin_validation
      and g.deleted_at is null and not (g.id = any(s.visited))
  )
  select g.* into draft from sources s join public.generations g on g.id = s.id
    where s.user_id <> p_admin_id::text;
  if not found then return null; end if;

  if p_queue and draft.user_type = 'authenticated' then
    perform pg_advisory_xact_lock(hashtextextended(draft.generation_id::text, 0));
    select * into draft from public.generations where id = draft.id and deleted_at is null for share;
    if not found or draft.user_id = p_admin_id::text then return null; end if;
  end if;

  select case draft.user_type
    when 'authenticated' then (select u.email from auth.users u where u.id::text = draft.user_id
      and u.email_confirmed_at is not null and u.is_anonymous is not true)
    when 'anonymous' then draft.notification_email
  end into recipient;

  if nullif(btrim(recipient), '') is null then return null; end if;
  if not p_queue then return 'ready'; end if;
  if validated.preview_image_url is null or validated.preview_image_url !~ '^https://[^/]+/' then
    return 'preview_missing';
  end if;

  -- Guest builds have no profile yet. Keep the exact reviewed link for those emails.
  revision_id := case when draft.user_type = 'authenticated' then gen_random_uuid() else p_id end;
  insert into public.generation_email_outbox
    (generation_id, email, origin, title, preview_image_url, validation_review, review_revision_id)
  values (p_id, recipient, p_origin,
    coalesce(nullif(btrim(draft.name), ''), nullif(btrim(validated.name), ''), 'Your brick model'),
    validated.preview_image_url, true, revision_id)
  on conflict (generation_id) do nothing;

  if found and revision_id <> p_id then
    -- Run the normal manual edit admission and version allocation. The saved
    -- revision trigger restores the Pip endpoint for instructions and future edits.
    insert into public.generations
      (id, generation_id, saved_from_id, user_id, user_type, endpoint, status, notification_seen,
       billing_policy_version, billing_livemode, prompt, name, detail_level, mode, max_parts,
       max_parts_configured, model_used_3d, input_type, input_format, entry_page,
       ldr_url, mpd_url, parts_list_csv_url, preview_image_url, brick_count)
    values
      (revision_id, draft.generation_id, p_id, draft.user_id, draft.user_type, 'updateModel', 'completed', true,
       2, validated.billing_livemode, draft.prompt, coalesce(nullif(btrim(draft.name), ''), validated.name),
       draft.detail_level, validated.mode, validated.max_parts, validated.max_parts_configured,
       validated.model_used_3d, draft.input_type, draft.input_format, draft.entry_page,
       validated.ldr_url, validated.mpd_url, validated.parts_list_csv_url, validated.preview_image_url,
       validated.brick_count);
  end if;

  select state into delivery_state from public.generation_email_outbox
    where generation_id = p_id and validation_review;
  return case when delivery_state = 'sending' then 'pending' else delivery_state end;
end;
$$;
create function public.claim_generation_email_for_delivery(p_origin text, p_include_reviews boolean, p_include_profile_reviews boolean)
returns setof public.generation_email_outbox
language plpgsql security definer set search_path = '' as $$
begin
  update public.generation_email_outbox set state = 'failed'
    where origin = p_origin and (p_include_reviews or not validation_review)
      and (p_include_profile_reviews or review_revision_id is null)
      and state in ('pending', 'sending') and available_at <= now()
      and (attempts >= 6 or first_attempt_at <= now() - interval '20 hours');

  return query update public.generation_email_outbox as queued set state = 'sending', attempts = queued.attempts + 1,
    preview_image_url = case when queued.first_attempt_at is null and not queued.validation_review then
      (select g.preview_image_url from public.generations g where g.id = queued.generation_id)
      else queued.preview_image_url end,
    first_attempt_at = coalesce(queued.first_attempt_at, now()), lease_id = gen_random_uuid(), available_at = now() + interval '2 minutes'
  where queued.generation_id = (
    select pending.generation_id from public.generation_email_outbox pending
    where pending.origin = p_origin and (p_include_reviews or not pending.validation_review)
      and (p_include_profile_reviews or pending.review_revision_id is null)
      and pending.state in ('pending', 'sending') and pending.available_at <= now()
      and pending.attempts < 6 and (pending.first_attempt_at is null or pending.first_attempt_at > now() - interval '20 hours')
    order by pending.available_at for update skip locked limit 1
  )
  returning queued.*;
end;
$$;
revoke all on function public.claim_generation_email_for_delivery(text, boolean, boolean) from public, anon, authenticated;
grant execute on function public.claim_generation_email_for_delivery(text, boolean, boolean) to service_role;

-- A worker from before this rollout must not send the old link or BCC on new reviews.
create or replace function public.claim_generation_email_for_delivery(p_origin text, p_include_reviews boolean)
returns setof public.generation_email_outbox
language sql security definer set search_path = '' as $$
  select * from public.claim_generation_email_for_delivery(p_origin, p_include_reviews, false);
$$;

notify pgrst, 'reload schema';
