"""SYNTHETIC iMobile login attempts, 16 Nov to 20 Dec 2026 (5 weeks). Fixed seed, so it reproduces exactly.

Not ICICI Bank's data. The shape comes from public facts and public reviews (RESEARCH.md):
- The funnel and the seven error types are what iMobile App Store reviews describe: "No SIM Present", SMS sent but
  "verification failed", "please reactivate the app" (FS-1406), "Something went wrong", crashes after login.
- Scale: about 1,500 login sessions a day in this sample. To speak at bank scale the report uses 558 million iMobile
  transactions in FY25 (ICICI Bank Annual Report 2025) and the stated assumption of one login per transaction.
- Every rate below is an assumption, chosen so the patterns the reviews describe can be measured.

data/error_buckets.csv, data/review_rules.csv and data/hand_labels.csv are written by hand, not by this script.
"""
import csv
import math
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 42
DATA = Path(__file__).parent / "data"
START, DAYS = date(2026, 11, 16), 35            # Monday 16 Nov to Sunday 20 Dec 2026
SESSIONS_PER_DAY = 1500
IOS_SHARE = 0.35

# error_type: (step the attempt stopped at, base rate per attempt, chance a retry hits the same error,
#              chance the customer retries, median minutes before the retry)
ERRORS = {
    "sms_not_sent":      (1, 0.024, 0.45, 0.75, 3),
    "connection_lost":   (1, 0.018, 0.30, 0.80, 2),
    "verify_failed":     (2, 0.028, 0.55, 0.70, 4),
    "code_expired":      (2, 0.018, 0.20, 0.85, 2),
    "reactivate_loop":   (3, 0.022, 0.70, 0.60, 9),
    "something_wrong":   (3, 0.026, 0.35, 0.70, 5),
    "crash_after_login": (3, 0.011, 0.75, 0.55, 8),
}
# Login volume by hour (IST): low at night, peaks late morning and evening.
HOUR_WEIGHT = [2, 1, 1, 1, 1, 2, 4, 6, 8, 10, 11, 10, 9, 8, 8, 8, 8, 9, 10, 11, 11, 9, 6, 4]


def hour_factor(err: str, hour: int, day: date, platform: str, incident: bool) -> float:
    f = 1.0
    if err == "something_wrong" and hour < 2:
        f *= 4.0                                   # nightly batch window: generic errors
    if err in ("verify_failed", "code_expired") and 19 <= hour <= 22:
        f *= 1.5                                   # evening SMS traffic
    if platform == "ios" and err in ("reactivate_loop", "crash_after_login"):
        f *= 1.8                                   # most reactivation and crash reviews name an iPhone
    if platform == "ios" and err == "crash_after_login" and day.month == 12 and 1 <= day.day <= 4:
        f *= {1: 2.5, 2: 4.0, 3: 4.0, 4: 2.5}[day.day]   # an earlier episode: iOS crashes after an app update
    if err == "reactivate_loop" and day.weekday() == 0 and 9 <= hour < 12:
        f *= 4.0                                   # Monday morning: apps updated over the weekend ask to reactivate
    if incident and err in ("verify_failed", "code_expired", "sms_not_sent") and 18 <= hour <= 23:
        # the week's incident: SMS verification degrades in the evening from Mon 14 Dec, worst mid-week
        ramp = {14: 1.6, 15: 2.4, 16: 3.2, 17: 3.6, 18: 3.4, 19: 2.8, 20: 2.2}.get(day.day if day.month == 12 else 0, 1)
        f *= ramp if err == "verify_failed" else 1 + (ramp - 1) * 0.5
    return f


def simulate(days: int = DAYS, sessions_per_day: int = SESSIONS_PER_DAY, incident: bool = True,
             forced: tuple[int, str] | None = None, always_recover: bool = False, seed: int = SEED) -> list[dict]:
    """Rows of login attempts. forced=(hour, error_type) makes every attempt in that hour fail with that error;
    always_recover=True makes every failed session retry once and succeed (both for the test scenarios)."""
    rng = random.Random(seed)
    one_off = {(d, rng.randrange(8), rng.choice(list(ERRORS))) for d in range(0, days, 3)}   # a random bad cell every third day
    rows, attempt_id, session_id = [], 0, 0
    for d in range(days):
        day = START + timedelta(days=d)
        n = round(sessions_per_day * (0.85 if day.weekday() >= 5 else 1.0) * rng.uniform(0.95, 1.05))
        for _ in range(n):
            session_id += 1
            hour = rng.choices(range(24), HOUR_WEIGHT)[0]
            t = datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60))
            platform = "ios" if rng.random() < IOS_SHARE else "android"
            last_err = None
            for attempt_no in (1, 2, 3):
                h = t.hour
                rates = {e: ERRORS[e][1] * hour_factor(e, h, t.date(), platform, incident)
                         * (4.0 if (d, h // 3, e) in one_off else 1.0) for e in ERRORS}
                err = None
                if forced and h == forced[0] and not always_recover:
                    err = forced[1]
                elif always_recover:
                    err = rng.choices(list(ERRORS), list(rates.values()))[0] if attempt_no == 1 and rng.random() < 0.2 else None
                elif last_err and rng.random() < ERRORS[last_err][2]:
                    err = last_err                 # the same problem comes back on the retry
                else:
                    x = rng.random()
                    for e, p in rates.items():
                        if x < p:
                            err = e
                            break
                        x -= p
                attempt_id += 1
                rows.append({
                    "attempt_id": attempt_id, "session_id": session_id, "attempt_no": attempt_no,
                    "started_at": t.isoformat(sep=" ", timespec="seconds"), "platform": platform,
                    "last_step": ERRORS[err][0] if err else 4, "error_type": err or "",
                    "success": int(err is None),
                })
                if err is None:
                    break
                retry = 1.0 if always_recover else ERRORS[err][3] * (0.7 if attempt_no == 2 else 1.0)
                if rng.random() > retry:
                    break                          # the customer gives up (and may call support)
                t += timedelta(minutes=max(0.5, rng.lognormvariate(math.log(ERRORS[err][4]), 0.6)))
                last_err = err
    return rows


def write(rows: list[dict], out: Path) -> Path:
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return out


def generate() -> Path:
    return write(simulate(), DATA / "login_attempts.csv")


if __name__ == "__main__":
    print(f"wrote {generate()}")
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from model.spike_model import main as spike_model
    spike_model()
