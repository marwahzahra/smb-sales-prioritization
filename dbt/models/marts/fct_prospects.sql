-- SMB prospects: active, independent restaurants not yet on the platform,
-- with prior outreach outcomes attached where they exist.
select
    f.*,
    (h.camis is not null)  as contacted_before,
    h.signed,
    h.weekly_orders
from {{ ref('int_merchant_features') }} f
join {{ ref('stg_platform_status') }} p using (camis)
left join {{ ref('stg_outreach_history') }} h using (camis)
where not p.on_platform
  and not f.is_chain
