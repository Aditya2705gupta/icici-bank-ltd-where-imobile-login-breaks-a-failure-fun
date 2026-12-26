-- Every query starts with "-- name: <query_name>". helpers.py runs them by name.
-- Postgres (Neon). helpers.py sets the search_path to this project's schema, so use bare table names.
-- login_attempts is SYNTHETIC (generate_dataset.py). reviews and apps are live App Store data (scraper/scrape.py).
-- A session is one customer trying to get in; its week is the Monday of its first attempt. "all" rows come from
-- GROUPING SETS so medians stay exact for every filter the dashboard offers.

-- name: session_kpis
WITH s AS (
  SELECT session_id, MIN(platform) AS platform,
         date_trunc('week', MIN(started_at::timestamp))::date AS week,
         COUNT(*) AS attempts,
         COUNT(*) FILTER (WHERE success = 0) AS failed_attempts,
         MIN(started_at::timestamp) FILTER (WHERE success = 0) AS first_fail_at,
         MIN(started_at::timestamp) FILTER (WHERE success = 1) AS got_in_at
  FROM login_attempts
  GROUP BY session_id
)
SELECT COALESCE(to_char(week, 'YYYY-MM-DD'), 'all') AS week, COALESCE(platform, 'all') AS platform,
       COUNT(*) AS sessions,
       SUM(attempts) AS attempts,
       SUM(failed_attempts) AS failed_attempts,
       ROUND(100.0 * COUNT(got_in_at) / COUNT(*), 2) AS login_success_pct,
       ROUND(100.0 * (SUM(attempts) - SUM(failed_attempts)) / SUM(attempts), 2) AS attempt_success_pct,
       COUNT(first_fail_at) AS failed_sessions,
       ROUND(100.0 * COUNT(*) FILTER (WHERE first_fail_at IS NOT NULL AND got_in_at IS NOT NULL)
             / NULLIF(COUNT(first_fail_at), 0), 1) AS recovery_pct,
       ROUND((percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(epoch FROM got_in_at - first_fail_at) / 60)
             FILTER (WHERE first_fail_at IS NOT NULL AND got_in_at IS NOT NULL))::numeric, 1) AS median_recover_min
FROM s
GROUP BY GROUPING SETS ((week, platform), (week), (platform), ())
ORDER BY week, platform;

-- name: funnel_by_step
WITH sess AS (
  SELECT session_id, date_trunc('week', MIN(started_at::timestamp))::date AS week
  FROM login_attempts GROUP BY session_id
), g AS (
  SELECT COALESCE(to_char(s.week, 'YYYY-MM-DD'), 'all') AS week, COALESCE(a.platform, 'all') AS platform,
         COUNT(*) AS n1,
         COUNT(*) FILTER (WHERE a.last_step >= 2) AS n2,
         COUNT(*) FILTER (WHERE a.last_step >= 3) AS n3,
         COUNT(*) FILTER (WHERE a.last_step >= 4) AS n4
  FROM login_attempts a JOIN sess s USING (session_id)
  GROUP BY GROUPING SETS ((s.week, a.platform), (s.week), (a.platform), ())
)
SELECT g.week, g.platform, v.step, v.step_name, v.reached,
       ROUND(100.0 * v.reached / FIRST_VALUE(v.reached) OVER w, 2) AS pct_of_started,
       LAG(v.reached) OVER w - v.reached AS dropped_here,
       ROUND(100.0 * v.reached / LAG(v.reached) OVER w, 2) AS step_conversion_pct
FROM g
CROSS JOIN LATERAL (VALUES (1, 'Login started', g.n1), (2, 'SMS or OTP sent', g.n2),
                           (3, 'Verified', g.n3), (4, 'Session started', g.n4)) AS v(step, step_name, reached)
WINDOW w AS (PARTITION BY g.week, g.platform ORDER BY v.step)
ORDER BY g.week, g.platform, v.step;

-- name: failures_by_hour
WITH sess AS (
  SELECT session_id, date_trunc('week', MIN(started_at::timestamp))::date AS week
  FROM login_attempts GROUP BY session_id
), a AS (
  SELECT s.week, l.platform, EXTRACT(hour FROM l.started_at::timestamp)::int / 3 AS band, l.error_type
  FROM login_attempts l JOIN sess s USING (session_id)
), vol AS (
  SELECT COALESCE(to_char(week, 'YYYY-MM-DD'), 'all') AS week, COALESCE(platform, 'all') AS platform, band,
         COUNT(*) AS attempts
  FROM a GROUP BY GROUPING SETS ((week, platform, band), (week, band), (platform, band), (band))
), fail AS (
  SELECT COALESCE(to_char(week, 'YYYY-MM-DD'), 'all') AS week, COALESCE(platform, 'all') AS platform, band,
         error_type, COUNT(*) AS failures
  FROM a WHERE error_type IS NOT NULL
  GROUP BY GROUPING SETS ((week, platform, band, error_type), (week, band, error_type),
                          (platform, band, error_type), (band, error_type))
)
SELECT v.week, v.platform, v.band,
       lpad((v.band * 3)::text, 2, '0') || '–' || lpad((v.band * 3 + 3)::text, 2, '0') AS hours,
       e.error_type, v.attempts, COALESCE(f.failures, 0) AS failures,
       ROUND(1000.0 * COALESCE(f.failures, 0) / v.attempts, 1) AS per_1000_attempts
FROM vol v
CROSS JOIN error_buckets e
LEFT JOIN fail f ON f.week = v.week AND f.platform = v.platform AND f.band = v.band AND f.error_type = e.error_type
ORDER BY v.week, v.platform, e.error_type, v.band;

-- name: bucket_scorecard
WITH ordered AS (
  SELECT l.*, ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY attempt_no DESC) AS from_last,
         date_trunc('week', MIN(started_at::timestamp) OVER (PARTITION BY session_id))::date AS week
  FROM login_attempts l
), per_session AS (   -- one row per session and error type it hit
  SELECT session_id, week, platform, error_type,
         COUNT(*) AS failed_attempts,
         BOOL_OR(from_last = 1) AS gave_up_on_it    -- the session's last attempt failed with this error
  FROM ordered WHERE error_type IS NOT NULL
  GROUP BY session_id, week, platform, error_type
), g AS (
  SELECT COALESCE(to_char(week, 'YYYY-MM-DD'), 'all') AS week, COALESCE(platform, 'all') AS platform, error_type,
         SUM(failed_attempts) AS failed_attempts, COUNT(*) AS sessions_hit,
         COUNT(*) FILTER (WHERE gave_up_on_it) AS gave_up
  FROM per_session
  GROUP BY GROUPING SETS ((week, platform, error_type), (week, error_type), (platform, error_type), (error_type))
)
SELECT g.week, g.platform, g.error_type, e.label, e.step, e.step_name, e.owner, e.fix_path, e.customer_sees_today,
       g.failed_attempts,
       ROUND(100.0 * g.failed_attempts / SUM(g.failed_attempts) OVER p, 1) AS share_of_failures_pct,
       g.sessions_hit,
       ROUND(100.0 * (g.sessions_hit - g.gave_up) / g.sessions_hit, 1) AS recovered_pct,
       g.gave_up,
       e.contact_rate_pct, e.minutes_per_contact,
       ROUND(g.gave_up * e.contact_rate_pct / 100.0, 1) AS est_contacts,
       ROUND(1000.0 * g.gave_up * e.contact_rate_pct / 100.0 / SUM(g.failed_attempts) OVER p, 1) AS contacts_per_1000_failed,
       ROUND(g.gave_up * e.contact_rate_pct / 100.0 * e.minutes_per_contact / 60.0, 1) AS support_hours,
       RANK() OVER (PARTITION BY g.week, g.platform ORDER BY g.gave_up * e.contact_rate_pct * e.minutes_per_contact DESC) AS cost_rank
FROM g JOIN error_buckets e USING (error_type)
WINDOW p AS (PARTITION BY g.week, g.platform)
ORDER BY g.week, g.platform, cost_rank;

-- name: dip_by_bucket
-- Login success = 1 - sessions that gave up / sessions, so the week-on-week drop splits exactly into the error
-- that ended each failed session (band = the 3-hour band the session started in; "all" = every band).
WITH s AS (
  SELECT session_id, date_trunc('week', MIN(started_at::timestamp))::date AS week, MIN(platform) AS platform,
         EXTRACT(hour FROM MIN(started_at::timestamp))::int / 3 AS band,
         (array_agg(error_type ORDER BY attempt_no DESC))[1] AS ended_on   -- NULL when the customer got in
  FROM login_attempts GROUP BY session_id
), base AS (
  SELECT week, platform, COUNT(*) AS sessions FROM s GROUP BY GROUPING SETS ((week, platform), (week))
), lost AS (
  SELECT week, platform, ended_on AS error_type, COALESCE(band::text, 'all') AS band, COUNT(*) AS gave_up
  FROM s WHERE ended_on IS NOT NULL
  GROUP BY GROUPING SETS ((week, platform, ended_on, band), (week, platform, ended_on),
                          (week, ended_on, band), (week, ended_on))
), grid AS (
  SELECT b.week, b.platform, b.sessions, e.error_type, x.band
  FROM base b CROSS JOIN error_buckets e
  CROSS JOIN (SELECT 'all' AS band UNION ALL SELECT generate_series(0, 7)::text) x
), r AS (
  SELECT to_char(g.week, 'YYYY-MM-DD') AS week, COALESCE(g.platform, 'all') AS platform, g.error_type, g.band,
         g.sessions, COALESCE(l.gave_up, 0) AS gave_up,
         100.0 * COALESCE(l.gave_up, 0) / g.sessions AS lost_pts
  FROM grid g LEFT JOIN lost l ON l.week = g.week AND l.platform IS NOT DISTINCT FROM g.platform
                               AND l.error_type = g.error_type AND l.band = g.band
)
SELECT week, platform, error_type, band, sessions, gave_up, ROUND(lost_pts, 2) AS lost_pts,
       ROUND(lost_pts - LAG(lost_pts) OVER (PARTITION BY platform, error_type, band ORDER BY week), 2) AS change_pts
FROM r
ORDER BY week, platform, error_type, band;

-- name: review_buckets
-- Public reviews as a reality check: 1 and 2 star reviews coded by data/review_rules.csv (a review can match
-- several buckets; "login_other" only when no specific bucket matched).
WITH neg AS (
  SELECT app, review_id, title || ' ' || text AS body FROM reviews WHERE rating <= 2
), hit AS (
  SELECT DISTINCT n.app, n.review_id, r.bucket
  FROM neg n JOIN review_rules r ON r.bucket <> 'login_other' AND n.body ~* r.pattern
), other AS (
  SELECT DISTINCT n.app, n.review_id, 'login_other' AS bucket
  FROM neg n JOIN review_rules r ON r.bucket = 'login_other' AND n.body ~* r.pattern
  WHERE NOT EXISTS (SELECT 1 FROM hit h WHERE h.app = n.app AND h.review_id = n.review_id)
), coded AS (
  SELECT * FROM hit UNION ALL SELECT * FROM other
), tot AS (
  SELECT app, COUNT(*) AS neg_reviews FROM neg GROUP BY app
), per AS (
  SELECT t.app, b.bucket, COUNT(c.review_id) AS reviews, t.neg_reviews
  FROM tot t
  CROSS JOIN (SELECT DISTINCT bucket FROM review_rules) b
  LEFT JOIN coded c ON c.app = t.app AND c.bucket = b.bucket
  GROUP BY t.app, b.bucket, t.neg_reviews
  UNION ALL
  SELECT t.app, 'any_login', COUNT(DISTINCT c.review_id), t.neg_reviews
  FROM tot t LEFT JOIN coded c ON c.app = t.app
  GROUP BY t.app, t.neg_reviews
)
SELECT p.app, ap.name AS app_name, ap.avg_rating AS store_rating, ap.rating_count AS store_ratings,
       p.bucket, COALESCE(e.label, CASE p.bucket WHEN 'any_login' THEN 'Any login problem' ELSE 'Other login problem' END) AS label,
       p.reviews, p.neg_reviews, ROUND(100.0 * p.reviews / p.neg_reviews, 1) AS share_pct,
       RANK() OVER (PARTITION BY p.app, p.bucket = 'any_login' ORDER BY p.reviews DESC) AS rnk
FROM per p
JOIN apps ap ON ap.app = p.app
LEFT JOIN error_buckets e ON e.error_type = p.bucket
ORDER BY p.app, p.bucket = 'any_login' DESC, p.reviews DESC;

-- name: review_quotes
WITH coded AS (
  SELECT v.review_id, v.rating, v.title, v.text, v.app_version, v.reviewed_at, r.bucket,
         ROW_NUMBER() OVER (PARTITION BY r.bucket ORDER BY v.reviewed_at DESC) AS n
  FROM reviews v JOIN review_rules r ON r.bucket <> 'login_other' AND (v.title || ' ' || v.text) ~* r.pattern
  WHERE v.app = 'icici_imobile' AND v.rating <= 2
)
SELECT bucket, rating, title, LEFT(text, 260) AS text, app_version, LEFT(reviewed_at, 10) AS reviewed_on
FROM coded WHERE n <= 4
ORDER BY bucket, reviewed_on DESC;

-- name: coder_accuracy
-- 40 iMobile 1 and 2 star reviews read and labelled before the rules were written (data/hand_labels.csv).
WITH labels AS (
  SELECT h.review_id, unnest(string_to_array(h.buckets, ';')) AS bucket FROM hand_labels h
), coded AS (
  SELECT h.review_id, r.bucket
  FROM hand_labels h JOIN reviews v ON v.review_id = h.review_id AND v.app = 'icici_imobile'
  JOIN review_rules r ON r.bucket <> 'login_other' AND (v.title || ' ' || v.text) ~* r.pattern
), coded_any AS (   -- login-related at all, by any rule including login_other
  SELECT DISTINCT h.review_id
  FROM hand_labels h JOIN reviews v ON v.review_id = h.review_id AND v.app = 'icici_imobile'
  JOIN review_rules r ON (v.title || ' ' || v.text) ~* r.pattern
), per_bucket AS (
  SELECT e.error_type AS bucket, e.label,
         (SELECT COUNT(*) FROM labels l WHERE l.bucket = e.error_type) AS labelled,
         (SELECT COUNT(*) FROM coded c WHERE c.bucket = e.error_type) AS coded,
         (SELECT COUNT(*) FROM coded c JOIN labels l USING (review_id, bucket) WHERE c.bucket = e.error_type) AS agree
  FROM error_buckets e
  UNION ALL
  SELECT 'any_login', 'Any login problem',
         (SELECT COUNT(DISTINCT review_id) FROM labels WHERE bucket <> 'none'),
         (SELECT COUNT(*) FROM coded_any),
         (SELECT COUNT(*) FROM coded_any c WHERE EXISTS (SELECT 1 FROM labels l WHERE l.review_id = c.review_id AND l.bucket <> 'none'))
)
SELECT bucket, label, labelled, coded, agree,
       ROUND(100.0 * agree / NULLIF(coded, 0), 0) AS precision_pct,
       ROUND(100.0 * agree / NULLIF(labelled, 0), 0) AS recall_pct,
       (SELECT COUNT(*) FROM hand_labels) AS reviews_checked
FROM per_bucket
ORDER BY bucket = 'any_login' DESC, labelled DESC;

-- name: spike_watchlist
SELECT f.for_date, f.band, lpad((f.band * 3)::text, 2, '0') || '–' || lpad((f.band * 3 + 3)::text, 2, '0') AS hours,
       f.error_type, e.label, e.owner, f.probability_pct, f.failures_today, f.mean7,
       RANK() OVER (ORDER BY f.probability_pct DESC) AS rnk
FROM spike_flags f JOIN error_buckets e USING (error_type)
ORDER BY rnk
LIMIT 8;

-- name: model_vs_rule
SELECT method, label, flagged, spikes, caught, precision_pct, recall_pct, flagged - caught AS false_flags,
       test_from, test_to, train_cells, test_cells, threshold_pct
FROM model_check
ORDER BY method;

-- name: bank_scale
-- What the sample's rates would mean at iMobile's scale. Public fact: 558 million iMobile transactions in FY25
-- (ICICI Bank Annual Report 2025), about 1.53 million a day. Assumption: one login session per transaction.
WITH s AS (
  SELECT session_id, date_trunc('week', MIN(started_at::timestamp))::date AS week,
         (array_agg(error_type ORDER BY attempt_no DESC))[1] AS ended_on
  FROM login_attempts GROUP BY session_id
), w AS (
  SELECT COALESCE(to_char(s.week, 'YYYY-MM-DD'), 'all') AS week, COUNT(*) AS sessions, COUNT(s.ended_on) AS gave_up,
         SUM(e.contact_rate_pct / 100.0) AS contacts, SUM(e.contact_rate_pct / 100.0 * e.minutes_per_contact) AS minutes
  FROM s LEFT JOIN error_buckets e ON e.error_type = s.ended_on
  GROUP BY GROUPING SETS ((s.week), ())
)
SELECT week, sessions, gave_up, ROUND(contacts, 1) AS est_contacts,
       ROUND(558000000 / 365.0) AS bank_logins_per_day,
       ROUND(558000000 / 365.0 * gave_up / sessions) AS bank_locked_out_per_day,
       ROUND(558000000 / 365.0 * contacts / sessions) AS bank_contacts_per_day,
       ROUND(558000000 / 365.0 * minutes / sessions / 60) AS bank_support_hours_per_day
FROM w
ORDER BY week;
