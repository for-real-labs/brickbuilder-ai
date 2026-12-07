-- Manual voxel conversion uses the same free conversion policy as mesh uploads.
CREATE OR REPLACE FUNCTION public.guest_generation_cost(endpoint text) RETURNS integer
LANGUAGE sql IMMUTABLE SET search_path=public AS $$
 SELECT CASE WHEN endpoint='llmToBricks' THEN 2
   WHEN endpoint IN ('updateModel','resizeModel','uploadLdraw','glbToBricks','objToBricks','voxelsToBricks') THEN 0 ELSE 20 END;
$$;

CREATE OR REPLACE FUNCTION public.billing_reserve_generation()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE a public.billing_accounts; chosen_bucket text; cost integer; apple_cost integer:=0; monthly_cost integer;
BEGIN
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
 cost:=CASE WHEN NEW.endpoint='llmToBricks' THEN 2 ELSE 20 END;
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
 -- $20 per-job provider limit plus $1 for title/auxiliary work. No refund erases spend.
 PERFORM public.billing_reserve_ai(NEW.id::text,NEW.billing_livemode,'generation',21);
 RETURN NEW;
END $$;
