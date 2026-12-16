-- Ranked call list for prospects not contacted before. Scores come from score.py.
select
    row_number() over (order by s.expected_weekly_orders desc, p.camis) as call_rank,
    p.camis,
    p.dba,
    p.borough,
    p.zipcode,
    p.cuisine,
    p.not_yet_inspected,
    s.p_sign,
    s.orders_if_signed,
    s.expected_weekly_orders
from {{ ref('fct_prospects') }} p
join {{ source('raw', 'prospect_scores') }} s using (camis)
where not p.contacted_before
