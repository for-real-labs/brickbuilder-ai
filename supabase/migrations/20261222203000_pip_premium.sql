-- The generation insert reserves the entire price atomically. The existing
-- failure/cancellation trigger refunds the amount recorded in credit history.
ALTER TABLE public.generations ADD COLUMN pip_premium boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION public.billing_reserve_generation()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE a public.billing_accounts; chosen_bucket text; cost integer; apple_cost integer:=0; monthly_cost integer;
BEGIN
 IF NEW.pip_premium AND (
     NEW.endpoint IS DISTINCT FROM 'pipModelCall' OR NEW.user_type IS DISTINCT FROM 'authenticated'
     OR NEW.personal_billing OR NEW.saved_from_id IS NOT NULL OR NOT EXISTS (
       SELECT 1 FROM auth.users u WHERE u.id::text=NEW.user_id AND lower(u.email)='jakejohnson3700@gmail.com'
       AND u.email_confirmed_at IS NOT NULL AND u.is_anonymous IS NOT TRUE
     )) THEN
   RAISE EXCEPTION 'BB_PREMIUM_UNAVAILABLE';
 END IF;
 IF NEW.saved_from_id IS NOT NULL THEN RETURN NEW; END IF;
 IF NEW.endpoint='generateInstructions' AND (NEW.personal_billing OR NEW.user_type IS DISTINCT FROM 'authenticated'
     OR NEW.user_id='developer' OR NOT (SELECT enabled FROM public.billing_settings WHERE id)) THEN
   RAISE EXCEPTION 'BB_SUBSCRIPTION_REQUIRED';
 END IF;
 IF NEW.personal_billing THEN RETURN NEW; END IF;
 IF NOT (SELECT enabled FROM public.billing_settings WHERE id) THEN RETURN NEW; END IF;
 IF NEW.billing_policy_version<>2 THEN RAISE EXCEPTION 'BB_BILLING_VERSION'; END IF;
 IF public.guest_generation_cost(NEW.endpoint)=0 THEN RETURN NEW; END IF;
 IF NEW.endpoint NOT IN ('llmToBricks','novaToBricks','pipModelCall','generateInstructions','textToBricks','imageToBricks','promptEditModel') THEN
   RAISE EXCEPTION 'BB_BILLING_VERSION';
 END IF;
 cost:=CASE WHEN NEW.pip_premium THEN 200 WHEN NEW.endpoint='llmToBricks' THEN 2 ELSE 20 END;
 IF NEW.user_type<>'anonymous' AND NEW.user_id<>'developer' THEN
   a:=public.billing_account(NEW.user_id::uuid,NEW.billing_livemode);
   monthly_cost:=least(cost,CASE WHEN a.period_end>now() THEN a.monthly_remaining ELSE 0 END);
   apple_cost:=cost-monthly_cost;
   IF greatest(0,a.apple_remaining)>=apple_cost THEN
     chosen_bucket:=CASE WHEN monthly_cost=0 THEN 'apple' ELSE 'monthly' END;
     UPDATE public.billing_accounts SET monthly_remaining=monthly_remaining-monthly_cost,
       apple_remaining=apple_remaining-apple_cost WHERE user_id=a.user_id AND livemode=a.livemode;
   ELSIF cost=2 AND a.bonus_remaining>=cost AND a.bonus_used+cost<=5 THEN
     chosen_bucket:='bonus'; apple_cost:=0;
     UPDATE public.billing_accounts SET bonus_remaining=bonus_remaining-cost,bonus_used=bonus_used+cost WHERE user_id=a.user_id AND livemode=a.livemode;
   ELSE RAISE EXCEPTION 'BB_CREDITS_EXHAUSTED';
   END IF;
   INSERT INTO public.billing_credit_history(user_id,livemode,reference,kind,amount,bucket,period_start,apple_amount)
   VALUES(a.user_id,a.livemode,NEW.id::text,'generation',-cost,chosen_bucket,
     CASE chosen_bucket WHEN 'bonus' THEN a.bonus_period_start ELSE a.period_start END,apple_cost);
 END IF;
 -- Preserve the independent service-wide capacity reservation.
 PERFORM public.billing_reserve_ai(NEW.id::text,NEW.billing_livemode,'generation',21);
 RETURN NEW;
END $$;

NOTIFY pgrst, 'reload schema';
