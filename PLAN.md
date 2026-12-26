# Plan: where iMobile login breaks

## Who uses it
The Retail Banking product manager for iMobile and the Data Science and Analytics analyst who has to explain,
on Monday, why login success dipped last week. Support and engineering leads read the same screen to staff
ahead of tomorrow.

## The one question
Which step and which error type lost the most logins this week, at what hours, and what does each one cost in
support contacts?

## Data model
Synthetic (labelled synthetic everywhere), shaped by public facts and public reviews:

- `login_attempts.csv`: one row per login attempt, 16 Nov to 20 Dec 2026 (5 weeks, Monday to Sunday).
  `attempt_id, session_id, attempt_no, started_at, platform, last_step, error_type, success`.
  Steps: 1 login started, 2 SMS or OTP sent, 3 verified, 4 session started (home loaded).
  Seven error types, each tied to one step and taken from what iMobile reviews describe: SIM or SMS not sent,
  connection lost, SMS sent but verification failed, code expired, asked to reactivate, "Something went wrong",
  crash after login.
  A session is one customer trying to get in; a failed attempt may be retried. A session "recovers" when a later
  attempt in it succeeds.
- `error_buckets.csv`: each error type with its step, owner, fix path and two assumptions (share of unrecovered
  sessions that contact support, minutes per contact).
- Live: `data/live/reviews.csv` (1,500 App Store India reviews: iMobile, HDFC Bank, Axis Mobile) and
  `data/live/apps.csv`. `review_rules.csv` maps review wording to the same seven buckets (Postgres regex).
  `hand_labels.csv`: 40 iMobile reviews labelled by reading them, to check the coder.
- Model output: `spike_flags.csv` (tomorrow's watchlist) and `model_check.csv` (held-out week metrics).

Scale: about 1,500 login sessions a day in the sample. The rates are assumptions, not ICICI's numbers. To put
the sample at bank scale I use one public fact: 558 million iMobile transactions in FY25, about 1.53 million a
day, and the stated assumption of one login per transaction.

## Analysis
- SQL (Postgres on Neon, `sql/queries.sql`): funnel by step with drop-off, session KPIs (login success,
  same-session recovery, median minutes to recover with `percentile_cont`), failures by hour band and error
  type, a ranked bucket scorecard with owner and estimated support contacts per 1,000 failed attempts (RANK),
  this week against last week by bucket and hour (LAG), review buckets by app, review quotes, coder accuracy,
  and the spike watchlist. `GROUPING SETS` give the "all weeks" and "all platforms" rows so medians stay exact.
- Python model (`model/spike_model.py`): cells of day by 3-hour band by error type. Target: the cell spikes
  tomorrow (at least 2 times its trailing 7-day mean and at least 8 failures). Baseline: "it spiked today, so
  flag it tomorrow". Model: logistic regression on recent counts and ratios. Train on weeks 2 to 4, test on
  week 5. Report precision and recall in plain words (of the cells it flags, how many spike; of the spikes, how
  many it caught).

## Prototype screen
One page, design master shell, ICICI colours.
- Stage: the headline dip, the one number, a Today / Fix flowchart.
- Customer view: an iMobile-style phone. Today: verification fails and the app says "Something went wrong".
  With the fix: the same failure is named, with the one action that gets the customer in.
- ICICI team view: week and platform filters; KPIs; the funnel; a heatmap of error type by hour band (tap a
  cell); the ranked bucket table with owner, fix path and support cost (two sliders for the assumptions);
  tomorrow's spike watchlist with model against baseline; public review buckets for iMobile, HDFC and Axis;
  "Check the numbers".

## Three test scenarios (differ from the main data)
1. A quiet week: no incident. The generator with the incident switched off must show the dip disappear
   (this week within 1 point of last week) and the top bucket change.
2. A single bad hour: every attempt fails "Something went wrong" in one hour band. The scorecard must rank
   that bucket first and the heatmap's worst cell must be that band.
3. All sessions recover on the second try: recovery must be 100% and estimated support contacts 0.

## Headline number
Login success this week against last week, and the share of the drop from one bucket and hour band
(computed, filled in after the code runs).
