# Name the one iMobile login error behind a weekly dip, by step, hour and owner

An independent project on **ICICI Bank Ltd**, built with public information by Aditya Gupta, B.Tech, NSUT.
It is not affiliated with or endorsed by ICICI Bank Ltd.

**Live prototype:** https://icici-bank-ltd-where-imobile-login.vercel.app  ·  **Report:** [report/report.pdf](report/report.pdf)

> Synthetic login data, generated to match public facts and the failures public reviews describe. Findings are
> illustrative, not the company's real numbers. The 1,500 App Store reviews are real.

![Points of login success lost by each error, this week against last week](report/dip.png)

## Problem

When iMobile login success dips, the team sees a lower number, not which step, hour or error caused it. Customers see
even less. A third-party snapshot of Google Play reviews on 23 Oct 2026 found login and OTP failures the most reported
bug theme for iMobile among Indian banking apps, on a small sample of up to 18 reviews per app
([99tests](https://99tests.com/research/app-quality/banking-apps)). November reviews repeat it, with vague errors and
repeated login re-activation ([AppBrain mirror of Google Play](https://Www.Appbrain.com/app/imobile-loan-cards-banking/com.csam.icici.bank.imobile)).
In the 1,500 most recent App Store (India) reviews I fetched, 19.8% of iMobile's 1 and 2 star reviews describe a login
problem (HDFC Bank 21.1%, Axis Mobile 17.2%).

## The customer

Two people feel this. The customer who has to verify the phone again after an app update or a new SIM, and the Retail
Banking product manager and Data Science and Analytics analyst who must explain on Monday why login success dipped.

The customer's journey, from the reviews:

1. Opens iMobile after an update or on a new phone. The app asks to verify the mobile number.
2. The app sends an SMS from the phone's SIM. Sometimes it says "No SIM Present", or the SMS leaves but the app says
   verification failed.
3. Gets "Something went wrong" or "Please reactivate the app", with no reason.
4. Tries again, gets the same message, gives up and tries to reach customer care.

> "Frequent message of 'Something went wrong'..while nothing was wrong" (26 Nov 2026,
> [AppBrain mirror of Google Play](https://Www.Appbrain.com/app/imobile-loan-cards-banking/com.csam.icici.bank.imobile))

> "The SMS for verifying phone SIM is sent successfully but App says it’s failed and asks to retry." (App Store India,
> `data/live/reviews.csv`)

It hurts at step 3: the message gives the customer nothing to do and gives the team nothing to count.

## Product thinking

- **Why this first:** you cannot fix login failures until you know whether SMS delivery, verification, session start or
  reactivation is the biggest leak, and at what hours. Measurement comes before any fix.
- **Success metric:** login success rate and same-session recovery (38.8% of customers who hit an error, in the sample
  week). **Guardrail:** repeat verification attempts per session, so a friendlier error screen doesn't just create more retries.
- **Smallest version worth shipping:** a weekly funnel by step, hour and error type, the week-on-week split, and the
  buckets ranked by support cost. That is this prototype.
- **Trade-off:** honest error buckets can expose backend problems teams would rather keep vague. So every bucket is
  paired with a suggested owner and a fix path, and the scorecard ranks by customer cost, not by team.
- **What to test next:** an A/B on the verification error screen (named error plus one next step against "Something went
  wrong"), two weeks, ship if same-session recovery rises 3 points or more with the guardrail flat.

## Business questions

- Which step loses the most login attempts, and did that change this week?
- Which error explains this week's change in login success, and in which hours?
- Which bucket costs the most support time, and who owns it?
- Do public reviews describe the same failure types?
- Which hours and errors should support watch tomorrow?

## Findings

1. **Login success fell 1.66 points in one week, 89.54% to 87.88%** (week of 14 Dec against 7 Dec, synthetic sample).
2. **One error explains 1.49 of those points: "SMS sent but verification failed".** Its worst hours were 18:00 to 21:00
   (+0.95 points) and 21:00 to 24:00 (+0.70). Attempts reaching "verified" fell from 87.37% to 84.11% of those started.
3. **Over five weeks the costliest bucket is "Asked to reactivate"**: 18.6% of customers who hit it got in during the same
   session, the lowest recovery of any bucket, and it adds up to 94.8 estimated support hours, the most of any bucket.
4. **"Something went wrong" peaks at midnight**: 137 failed attempts per 1,000 between 00:00 and 03:00 this week, a nightly
   pattern rather than this week's change.
5. **Headline metrics, sample week:** same-session recovery 38.8%, median 4.3 minutes from first failure to logged in,
   about 128 support contacts per 1,000 failed attempts (130 over five weeks, assumed contact rates).
6. **At bank scale**, if each of the 558 million FY25 transactions started with one login, this mix would mean about 53,000
   support contacts and 6,400 support hours a day. That rests on assumptions; it ranks buckets in customer time.
7. **Reviews agree on the themes, not the order.** iMobile's coded login reviews lead with crashes after login (11) and
   reactivation (10). The review rules found login problems with 83% precision and 100% recall on 40 hand-labelled reviews.
8. **The spike model is a staffing tool.** On the held-out week it caught 15 of 27 spikes against the simple rule's 8, with
   85 false flags against 23.

![Failed attempts per 1,000 attempts by error and hour band](report/heat.png)

## Recommendations

1. **Run the funnel weekly, with the split, before the Monday review.** Owner: Data Science and Analytics with the Retail
   Banking PM. Impact: the dip gets a one-line cause and an owner. Test: shadow mode on four past weeks; each known incident
   should come out as the top bucket.
2. **Alert on SMS verification failures by hour.** Owner: SMS gateway and device binding. Impact in the sample: 1.49 points of
   login success in one week. Test: alert when a band passes twice its 7-day mean; measure how much earlier incidents are seen.
3. **Replace "Something went wrong" with the bucket and one next step.** Owner: Retail Banking product and the app teams.
   Test: the A/B above, success metric same-session recovery, guardrail repeat attempts.
4. **Fix reactivation after app updates.** Owner: Authentication backend. Impact: the costliest long-running bucket. Test:
   reactivation prompts per 1,000 logins in the week after each release against the week before.
5. **Staff support from the watchlist, page engineers from the rule.** Owner: customer care planning. Test: four weeks of
   queue times in staffed-ahead bands.

## SQL queries

| Query | Purpose | Rows |
|---|---|---|
| `session_kpis` | Login success, attempt success, same-session recovery and median minutes to recover (`percentile_cont`), by week and platform (`GROUPING SETS`) | 18 |
| `funnel_by_step` | Attempts reaching each step, share of started, drop at each step (`FIRST_VALUE`, `LAG`) | 72 |
| `failures_by_hour` | Failed attempts per 1,000 attempts by 3-hour band and error type | 1,008 |
| `bucket_scorecard` | Each error with share, recovery, customers who gave up, estimated contacts and support hours, owner and fix path, ranked (`RANK`) | 126 |
| `dip_by_bucket` | Exact split of the week-on-week change in login success by the error that ended each session, by band (`LAG`) | 945 |
| `review_buckets` | Share of 1 and 2 star reviews per login bucket for iMobile, HDFC Bank and Axis Mobile (regex rules, `RANK`) | 27 |
| `review_quotes` | The latest iMobile review wording per bucket (`ROW_NUMBER`) | 25 |
| `coder_accuracy` | Precision and recall of the review rules on 40 hand labels | 8 |
| `spike_watchlist` | Tomorrow's cells most likely to spike, from the model | 8 |
| `model_vs_rule` | Held-out week: spikes caught and false flags, model against rule | 2 |
| `bank_scale` | The sample's rates at 558 million transactions a year, one login each (assumption) | 6 |

## Walkthrough

1. The page opens on the customer view. Tap **Verify mobile number** in the phone: with named errors, the app says the SMS
   reached the bank late and what to do. Tap **Verify again**: logged in.
2. Tap **Today's app**, then **Verify mobile number** and **Try again**: "Something went wrong" twice, and the customer gives up.
3. Flip the switch to the **ICICI Bank team view**. The KPIs, funnel, "Why it moved" bars, hour heatmap and ranked buckets
   are for the sample week.
4. Change **Week** to an earlier week: every number recomputes and no single error stands out. Change **Platform** to iOS.
5. Tap a heatmap cell: its owner, fix path and what iMobile reviews say. Change **Rank by** or drag **Contact rate**.
6. **Watch tomorrow** shows the model's watchlist for 21 Dec; **Check the numbers** links every number to its SQL lines and CSVs.

## Tested with

`tests/test_project.py`, on Neon, with three scenarios that differ from the main data (each loaded into a scratch schema):

| Scenario | Expected | Result |
|---|---|---|
| A quiet week: the evening incident switched off | No dip, and verification failures no longer the top change | Login success 89.33% to 89.67%; no error cost more than 0.29 points (verification failed: 0.13) |
| One bad hour: every attempt at 20:00 fails "Something went wrong" | That bucket ranks first and its band is the worst cell | Ranked first with 41.7% of failures; worst cell 18 to 21 at 428 per 1,000 attempts |
| Everyone recovers on the second try | 100% recovery, no support contacts | 437 of 2,010 sessions failed once, all recovered (median 4.1 minutes); 0 contacts |

Also tested: the data reproduces from the seed, sessions stop at their first success, every query returns rows, and the
dip split adds up to the change in login success.

## How I used AI

Claude wrote the generator, the SQL, the spike model, the prototype, the report and this README from the plan in
`PLAN.md`, and labelled the 40 reviews in `data/hand_labels.csv` by reading them before writing the review rules. What was
checked: every number in the README, report and prototype against the query output, the three scenarios on Neon, and the
prototype in a browser at desktop and phone width. The 40 labels have not had a second human read yet. One correction: the
first spike rule (twice the 7-day mean) flagged mostly noise from small counts and from one customer retrying three times;
it now counts customers, not attempts, and uses a square-root threshold, and the honest result is that the model trades
precision for recall.

## Decisions

- **The funnel covers verification logins only** (new phone, reinstall, reactivation): the reviews show that path breaking,
  while routine MPIN or biometric logins have no SMS step.
- **Seven error types, taken from review wording**, each tied to the step it stops. Owners are suggested roles, not ICICI's
  team names, which the research doesn't give.
- **A synthetic incident and patterns** (evening SMS verification from 14 Dec, a midnight batch window, Monday-morning
  reactivation, iOS crashes on 1 to 4 Dec) so the method has something to find. All labelled synthetic.
- **3-hour bands, not single hours**, so cells have enough attempts to compare and the heatmap fits a phone.
- **Spike rule:** at least 8 customers and at least the 7-day mean plus 2 times its square root. The model's threshold is
  picked on training weeks only.
- **Bank scale** uses one public fact (558 million FY25 transactions) and the stated assumption of one login per
  transaction, shown only next to that assumption.
- **No logo** was supplied (`app/logo.png` absent), so the phone bar shows "ICICI Bank" in text. **Font:** Figtree, the design
  master's default; the build had no web access to read ICICI's site CSS.
- **HDFC Bank and Axis Mobile reviews** are included so the same rules can be compared across the cluster; the funnel itself
  is bank-neutral and can be reused by swapping `data/error_buckets.csv` and the review rules.

## Limitations

- Synthetic login data: the patterns are planted, so finding them shows the method works, not how iMobile behaves.
- Contact rates and minutes per contact are assumptions; the bank-scale figures also assume one login per transaction.
- Reviews are the 500 most recent per app on the App Store India feed, covering different date ranges per app, and the
  rules only catch the words they were written for.
- No phone walk-through: the journey comes from reviews and `RESEARCH.md`.
- The spike model learned from three weeks of cells; real use needs months of history.

## Reproduce

Needs a Postgres connection string in `.env` as `DATABASE_URL` (a free Neon database works).

```bash
pip install -r requirements.txt
python generate_dataset.py      # writes data/login_attempts.csv (fixed seed) and runs model/spike_model.py
python helpers.py               # loads the CSVs into Postgres and runs every query in sql/queries.sql
python -m pytest -q
python report/charts.py         # the two report charts
```

The reviews in `data/live/` come from `python scraper/scrape.py` (public App Store RSS feed, through `scraper/polite.py`).
