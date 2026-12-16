-- SIMULATED platform status (see simulate.py).
select cast(camis as varchar) as camis, cast(on_platform as boolean) as on_platform
from {{ source('raw', 'platform_status') }}
