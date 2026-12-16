-- Adds each ZIP's share of restaurants already on the platform. This one feature uses the
-- SIMULATED platform status; every other column comes from the real listings.
with b as (
    select * from {{ ref('int_restaurant_base') }}
),
zip_share as (
    select b.zipcode, avg(case when p.on_platform then 1.0 else 0 end) as zip_platform_share
    from b join {{ ref('stg_platform_status') }} p using (camis)
    group by 1
)
select b.*, z.zip_platform_share
from b join zip_share z using (zipcode)
