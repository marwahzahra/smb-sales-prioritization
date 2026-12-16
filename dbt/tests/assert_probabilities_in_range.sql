select camis
from {{ ref('mart_call_list') }}
where p_sign < 0 or p_sign > 1 or expected_weekly_orders < 0
   or abs(expected_weekly_orders - p_sign * orders_if_signed) > 1e-6
