-- Track recovery admissions separately so a failed recovery does not extend the ordinary cooldown.
ALTER TABLE public.generation_retry_attempts ADD COLUMN draft_recovery boolean NOT NULL DEFAULT false;
CREATE INDEX generation_retry_draft_recovery
 ON public.generation_retry_attempts(identity,livemode,admitted_at DESC) WHERE draft_recovery;

CREATE OR REPLACE FUNCTION public.enforce_generation_retry_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE
 g public.generations; identities text[]; key text; live boolean;
 admitted timestamptz; finished timestamptz; failed timestamptz; retry_until timestamptz;
 checked_at timestamptz;
 recovery boolean:=false;
BEGIN
 IF TG_OP='DELETE' THEN g:=OLD; ELSE g:=NEW; END IF;
 IF g.personal_billing OR public.guest_generation_cost(g.endpoint)=0 THEN RETURN g; END IF;
 SELECT array_agg(DISTINCT identity ORDER BY identity) INTO identities FROM (
   SELECT identity FROM public.generation_retry_attempts WHERE generation_id=g.id
   UNION SELECT CASE WHEN g.user_type='anonymous' THEN 'session:' ELSE 'account:' END||g.user_id
   UNION SELECT 'network:'||g.guest_ip_hash WHERE TG_OP='INSERT' AND g.user_type='anonymous'
 ) keys WHERE identity IS NOT NULL;
 -- Take these locks before the existing guest/wallet/budget locks on every path.
 FOREACH key IN ARRAY identities LOOP
   PERFORM pg_advisory_xact_lock(hashtextextended('generation-retry:'||key,0));
 END LOOP;
 checked_at:=clock_timestamp();

 IF TG_OP='INSERT' THEN
   SELECT max(retry_at) INTO retry_until FROM unnest(identities) AS keys(identity)
   CROSS JOIN LATERAL (
     SELECT a.failed_at+interval '24 hours' AS retry_at FROM public.generation_retry_attempts a
     WHERE a.identity=keys.identity AND a.livemode=g.billing_livemode AND NOT a.draft_recovery AND a.failed_at>checked_at-interval '24 hours'
     ORDER BY a.failed_at DESC OFFSET 4 LIMIT 1
   ) blocked;
   IF retry_until IS NOT NULL THEN
     -- Preserve one first-time Verify attempt during a build cooldown. The
     -- single-draft trigger still serializes validation of the same draft.
     IF g.endpoint='pipModelCall' AND g.validation_source_id IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM public.generation_retry_attempts
          WHERE identity=ANY(identities) AND livemode=g.billing_livemode AND draft_recovery
            AND admitted_at>checked_at-interval '24 hours') THEN
       recovery:=true;
     ELSE
       RAISE EXCEPTION 'BB_GENERATION_RETRY_LIMIT:%',ceil(extract(epoch FROM retry_until))::bigint;
     END IF;
   END IF;
   -- Reserve the remaining retry slots for in-flight work too, preventing many
   -- browser identities on one network from racing ahead of the failure count.
   IF NOT recovery AND EXISTS(SELECT 1 FROM public.generation_retry_attempts
     WHERE identity=ANY(identities) AND livemode=g.billing_livemode
       AND ((NOT draft_recovery AND failed_at>checked_at-interval '24 hours')
         OR (finished_at IS NULL AND admitted_at>checked_at-interval '24 hours'))
     GROUP BY identity HAVING count(*)>=5) THEN
     RAISE EXCEPTION 'BB_GENERATION_RETRY_PENDING';
   END IF;
 END IF;

 SELECT min(admitted_at),min(finished_at),min(failed_at),bool_or(livemode),coalesce(bool_or(draft_recovery),recovery)
 INTO admitted,finished,failed,live,recovery FROM public.generation_retry_attempts WHERE generation_id=g.id;
 admitted:=coalesce(admitted,checked_at);
 live:=coalesce(live,g.billing_livemode);
 IF g.status IN ('failed','cancelled') OR (TG_OP='DELETE' AND finished IS NULL) THEN
   failed:=coalesce(failed,checked_at);
 END IF;
 IF g.status IN ('completed','failed','cancelled') OR TG_OP='DELETE' THEN
   finished:=coalesce(finished,checked_at);
 END IF;
 INSERT INTO public.generation_retry_attempts (generation_id,identity,livemode,admitted_at,finished_at,failed_at,draft_recovery)
 SELECT g.id,identity,live,admitted,finished,failed,recovery FROM unnest(identities) AS keys(identity)
 ON CONFLICT(generation_id,identity) DO UPDATE
   SET finished_at=coalesce(generation_retry_attempts.finished_at,excluded.finished_at),
       failed_at=coalesce(generation_retry_attempts.failed_at,excluded.failed_at);
 RETURN g;
END $$;
