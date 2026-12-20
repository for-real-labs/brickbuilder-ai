alter table public.generation_email_outbox add column validation_review boolean not null default false;

-- Only the operator who completed the validation can contact the source customer.
-- Follow that operator's retries back to the first draft owned by someone else.
create function public.validation_review_email(p_id uuid, p_admin_id uuid, p_origin text, p_queue boolean)
returns text language plpgsql security definer set search_path = '' as $$
declare
  validated public.generations%rowtype;
  recipient text;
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
    and deleted_at is null and admin_validation and validation_source_id is not null;
  if not found then return null; end if;

  select state into delivery_state from public.generation_email_outbox
    where generation_id = p_id and validation_review;
  if found then return case when delivery_state = 'sending' then 'pending' else delivery_state end; end if;

  with recursive sources as (
    select g.id, g.user_id, g.user_type, g.notification_email, g.admin_validation, g.validation_source_id,
      array[g.id] as visited
    from public.generations g where g.id = validated.validation_source_id and g.deleted_at is null
    union all
    select g.id, g.user_id, g.user_type, g.notification_email, g.admin_validation, g.validation_source_id,
      s.visited || g.id
    from sources s join public.generations g on g.id = s.validation_source_id
    where s.user_id = p_admin_id::text and s.admin_validation
      and g.deleted_at is null and not (g.id = any(s.visited))
  )
  select case s.user_type
    when 'authenticated' then (select u.email from auth.users u where u.id = s.user_id::uuid
      and u.email_confirmed_at is not null and u.is_anonymous is not true)
    when 'anonymous' then s.notification_email
  end into recipient
  from sources s where s.user_id <> p_admin_id::text;

  if nullif(btrim(recipient), '') is null then return null; end if;
  if not p_queue then return 'ready'; end if;
  if validated.preview_image_url is null or validated.preview_image_url !~ '^https://[^/]+/' then
    return 'preview_missing';
  end if;

  insert into public.generation_email_outbox
    (generation_id, email, origin, title, preview_image_url, validation_review)
  values (p_id, recipient, p_origin, coalesce(nullif(btrim(validated.name), ''), 'Your brick model'),
    validated.preview_image_url, true)
  on conflict (generation_id) do nothing;

  select state into delivery_state from public.generation_email_outbox
    where generation_id = p_id and validation_review;
  return case when delivery_state = 'sending' then 'pending' else delivery_state end;
end;
$$;
revoke all on function public.validation_review_email(uuid, uuid, text, boolean) from public, anon, authenticated;
grant execute on function public.validation_review_email(uuid, uuid, text, boolean) to service_role;

create function public.claim_generation_email_for_delivery(p_origin text, p_include_reviews boolean)
returns setof public.generation_email_outbox
language plpgsql security definer set search_path = '' as $$
begin
  update public.generation_email_outbox set state = 'failed'
    where origin = p_origin and (p_include_reviews or not validation_review)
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
      and pending.state in ('pending', 'sending') and pending.available_at <= now()
      and pending.attempts < 6 and (pending.first_attempt_at is null or pending.first_attempt_at > now() - interval '20 hours')
    order by pending.available_at for update skip locked limit 1
  )
  returning queued.*;
end;
$$;
revoke all on function public.claim_generation_email_for_delivery(text, boolean) from public, anon, authenticated;
grant execute on function public.claim_generation_email_for_delivery(text, boolean) to service_role;

-- Older workers can continue delivering regular ready emails during the rollout.
create or replace function public.claim_generation_email(p_origin text) returns setof public.generation_email_outbox
language sql security definer set search_path = '' as $$
  select * from public.claim_generation_email_for_delivery(p_origin, false);
$$;

notify pgrst, 'reload schema';
