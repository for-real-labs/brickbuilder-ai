-- Older installations already had a text cost column when postcards were added.
-- Keep the original column type and any historical accounting notes intact.
create or replace function public.record_postcard_cost() returns trigger
language plpgsql set search_path = '' as $$
declare
  prior_cost numeric;
begin
  if old.postcard_job_id is null and new.postcard_job_id is not null then
    begin
      prior_cost := nullif(btrim(new.cost_of_goods_sold::text), '')::numeric;
    exception when invalid_text_representation or numeric_value_out_of_range then
      -- A receipt must still be saved if the cost needs manual accounting.
      raise warning 'Order % has a nonnumeric cost. Check the postcard allowance.', new.id;
      return new;
    end;
    new.cost_of_goods_sold := coalesce(prior_cost, 0) + 4.00;
  end if;
  return new;
end;
$$;
