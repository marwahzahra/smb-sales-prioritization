-- Restaurant attributes derived only from the real NYC listings.
with r as (
    select * from {{ ref('stg_restaurants') }}
),
chains as (
    select name_key, count(*) as nyc_locations
    from r group by 1
),
zip_stats as (
    select zipcode, count(*) as zip_restaurants
    from r group by 1
),
-- restaurants within ~500 m (equirectangular distance; fine at city scale)
nearby as (
    select a.camis, count(*) - 1 as restaurants_within_500m
    from r a
    join r b
      on b.latitude between a.latitude - 0.0045 and a.latitude + 0.0045
     and b.longitude between a.longitude - 0.006 and a.longitude + 0.006
    where pow((b.latitude - a.latitude) * 111.32, 2)
        + pow((b.longitude - a.longitude) * 111.32 * cos(radians(40.7)), 2) <= 0.25
    group by 1
),
tiers as (
    select * from (values
        -- delivery affinity tiers are an explicit assumption, not a measured fact
        ('Pizza','high'),('Chinese','high'),('Chicken','high'),('Hamburgers','high'),
        ('Sandwiches','high'),('Mexican','high'),('Tex-Mex','high'),('Latin American','high'),
        ('Caribbean','high'),('Thai','high'),('Indian','high'),('Japanese','high'),
        ('Korean','high'),('Asian/Asian Fusion','high'),('Mediterranean','high'),
        ('Middle Eastern','high'),('Salads','high'),('Soul Food','high'),('Halal','high'),
        ('American','medium'),('Italian','medium'),('Bakery Products/Desserts','medium'),
        ('Juice, Smoothies, Fruit Salads','medium'),('Spanish','medium'),('Jewish/Kosher','medium'),
        ('Greek','medium'),('Vietnamese/Cambodian/Malaysia','medium'),('Bagels/Pretzels','medium'),
        ('Frozen Desserts','medium'),('Seafood','medium'),('Vegan','medium'),('Vegetarian','medium')
    ) t(cuisine, delivery_affinity)
)
select
    r.camis,
    r.dba,
    r.borough,
    r.zipcode,
    coalesce(r.cuisine, 'Unknown')                      as cuisine,
    coalesce(t.delivery_affinity, 'low')                as delivery_affinity,
    r.latitude,
    r.longitude,
    r.not_yet_inspected,
    c.nyc_locations,
    (c.nyc_locations >= {{ var('chain_min_locations') }}) as is_chain,
    z.zip_restaurants,
    n.restaurants_within_500m
from r
join chains c using (name_key)
join zip_stats z using (zipcode)
join nearby n using (camis)
left join tiers t on t.cuisine = r.cuisine
