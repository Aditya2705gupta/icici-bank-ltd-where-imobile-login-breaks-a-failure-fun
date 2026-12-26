# Tableau dashboard spec: iMobile login failure funnel

Aditya publishes this on Tableau Public. The extracts are the query outputs: run `python helpers.py --snapshot app/data.json`,
or export each named query in `sql/queries.sql` to CSV (one sheet per query below). Data is synthetic except the reviews.

## Data sources

| Source | From query | Grain |
|---|---|---|
| `session_kpis` | `session_kpis` | week × platform ("all" rows included) |
| `funnel_by_step` | `funnel_by_step` | week × platform × step |
| `failures_by_hour` | `failures_by_hour` | week × platform × 3-hour band × error type |
| `bucket_scorecard` | `bucket_scorecard` | week × platform × error type |
| `dip_by_bucket` | `dip_by_bucket` | week × platform × error type × band |
| `review_buckets` | `review_buckets` | app × bucket |

No joins are needed: every source carries `week` and `platform` as text, so one pair of parameters filters them all.

## Parameters and filters
- `Week` (string list: the five Mondays, plus "all"), default the latest Monday.
- `Platform` ("all", "android", "ios"), default "all".
- Each sheet filters `[week] = [Week]` and `[platform] = [Platform]`.
- `Contact rate %` (integer 50 to 200, default 100). Calculated field `Contacts = [gave_up] * [contact_rate_pct] / 100 * [Contact rate %] / 100`,
  `Support hours = [Contacts] * [minutes_per_contact] / 60`.

## Sheets
1. **KPI tiles** (`session_kpis`): four text tiles: `login_success_pct`, `recovery_pct`, `median_recover_min`, and
   `SUM([Contacts]) / SUM([failed_attempts]) * 1000` from `bucket_scorecard`.
2. **Funnel** (`funnel_by_step`): horizontal bars, rows `step_name` sorted by `step`, columns `pct_of_started`, label `dropped_here`.
3. **Why it moved** (`dip_by_bucket`, band = "all"): diverging bars, rows `error_type`, columns `change_pts`, colour red if > 0, green if < 0.
4. **Hour heatmap** (`failures_by_hour`): rows `error_type`, columns `hours`, colour `per_1000_attempts` (sequential red), label the value.
5. **Ranked buckets** (`bucket_scorecard`): table, rows `label`, columns share of failures, `recovered_pct`, `gave_up`, `Contacts`,
   `Support hours`, `owner`, sorted by `Support hours` descending.
6. **Reviews** (`review_buckets`): table, rows `label`, columns `app`, value `share_pct`.

## Dashboard layout (1200 × 900)
- Top row: title "Where iMobile login breaks" and the four KPI tiles. The one number at the top is login success with its week-on-week change.
- Second row: Funnel (left, 40%) and Why it moved (right, 60%).
- Third row: Hour heatmap (full width).
- Bottom row: Ranked buckets (left, 65%) and Reviews (right, 35%).
- Parameter controls (Week, Platform, Contact rate %) in a strip under the title.
- Caption: "Synthetic login data; error and contact rates are assumptions. Reviews: App Store India, fetched 25 Dec 2026."

## Click steps
1. Connect to each CSV (Text file) and rename the sources as above.
2. Create the three parameters, show their controls.
3. Add the `[week] = [Week]` and `[platform] = [Platform]` filters as calculated booleans on each sheet (true only).
4. Build sheets 1 to 6 as listed; colour the heatmap with a sequential red palette.
5. Make the dashboard, place sheets as in the layout, add the caption.
6. Action: select a heatmap cell to highlight the same `error_type` in the ranked bucket table.
7. Publish to Tableau Public and paste the link below.

## Published link
Not published yet. Until then the README shows `report/dip.png` and `report/heat.png`.
