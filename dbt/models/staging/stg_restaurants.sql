-- One row per restaurant permit, cleaned. Real NYC Open Data.
with src as (
    select
        cast(camis as varchar)                         as camis,
        trim(dba)                                      as dba,
        boro                                           as borough,
        cast(zipcode as varchar)                       as zipcode,
        cuisine_description                            as cuisine,
        try_cast(latitude as double)                   as latitude,
        try_cast(longitude as double)                  as longitude,
        try_cast(last_inspection as date)              as last_inspection,
        try_cast(inspection_rows as integer)           as inspection_rows
    from {{ source('raw', 'nyc_restaurants') }}
)
select
    *,
    -- DOHMH uses 1900-01-01 for permits that have not had an inspection yet: newly opened.
    (last_inspection = date '1900-01-01')              as not_yet_inspected,
    coalesce(nullif(regexp_replace(upper(regexp_replace(dba, '[^A-Za-z0-9 ]', '', 'g')), ' +', ' ', 'g'), ''), 'CAMIS ' || camis) as name_key
from src
where borough in ('Manhattan', 'Brooklyn', 'Queens', 'Bronx', 'Staten Island')
  and latitude is not null and latitude <> 0
  and longitude is not null and longitude <> 0
  and zipcode is not null
  and (
        last_inspection >= cast('{{ var("active_since") }}' as date)
        or last_inspection = date '1900-01-01'
      )
