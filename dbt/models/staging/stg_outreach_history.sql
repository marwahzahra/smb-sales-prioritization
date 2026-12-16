-- SIMULATED prior outreach: who was contacted, who signed, weekly orders after signing.
select
    cast(camis as varchar)              as camis,
    cast(signed as boolean)             as signed,
    try_cast(weekly_orders as double)   as weekly_orders
from {{ source('raw', 'outreach_history') }}
