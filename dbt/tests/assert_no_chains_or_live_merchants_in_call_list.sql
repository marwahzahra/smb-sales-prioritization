-- The call list must contain only independent restaurants that are not already on the platform
-- and were not contacted before. Returns offending rows.
select c.camis
from {{ ref('mart_call_list') }} c
join {{ ref('int_merchant_features') }} f using (camis)
join {{ ref('stg_platform_status') }} p using (camis)
left join {{ ref('stg_outreach_history') }} h using (camis)
where f.is_chain or p.on_platform or h.camis is not null
