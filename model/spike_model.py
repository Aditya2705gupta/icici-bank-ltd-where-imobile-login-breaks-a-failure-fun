"""Which hour band and error type will spike tomorrow? A small model so support and engineering can staff ahead.

Cell = one day, one 3-hour band (IST), one error type, counting customers who hit that error. A cell "spikes"
when it reaches at least 8 and at least its mean over the 7 days before plus 2 times that mean's square root
(a 2-sigma rule for counts). Baseline: flag a cell tomorrow if it spiked today.
Model: logistic regression on the last day's count, the 3-day and 7-day means, whether the same cell spiked a
week before tomorrow, the band and the error type. The flag threshold is picked on the training weeks.
Train on tomorrows in weeks 2 to 4, test on week 5 (14 to 20 Dec), then score 21 Dec.
Writes data/spike_flags.csv (tomorrow's watchlist) and data/model_check.csv (held-out week, both methods).
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

DATA = Path(__file__).resolve().parent.parent / "data"
MIN_SPIKE, SIGMAS = 8, 2


def cells(attempts: pd.DataFrame) -> pd.DataFrame:
    """Customers (sessions) with a failure, per day, band and error type; empty cells are 0. Sessions, not
    attempts, so one customer retrying three times counts once."""
    f = attempts[attempts.success == 0].copy()
    t = pd.to_datetime(f.started_at)
    f["day"], f["band"] = t.dt.normalize(), t.dt.hour // 3
    first = pd.to_datetime(attempts[attempts.attempt_no == 1].started_at).dt.normalize()
    f = f[f.day <= first.max()]                                # retries after midnight on the last day are left out
    days = pd.date_range(first.min(), first.max())
    idx = pd.MultiIndex.from_product([days, range(8), sorted(f.error_type.unique())], names=["day", "band", "error_type"])
    c = f.groupby(["day", "band", "error_type"]).session_id.nunique().reindex(idx, fill_value=0).rename("failures").reset_index()
    g = c.groupby(["band", "error_type"]).failures
    c["mean7_before"] = g.transform(lambda s: s.shift(1).rolling(7).mean())
    c["spike"] = (c.failures >= MIN_SPIKE) & (c.failures >= c.mean7_before + SIGMAS * np.sqrt(c.mean7_before))
    c["mean3"] = g.transform(lambda s: s.rolling(3).mean())
    c["mean7"] = g.transform(lambda s: s.rolling(7).mean())
    c["spike_tomorrow"] = c.groupby(["band", "error_type"]).spike.shift(-1).fillna(False).astype(bool)   # unknown on the last day
    c["spiked_week_before_tomorrow"] = c.groupby(["band", "error_type"]).spike.shift(6).fillna(False).astype(int)
    c["tomorrow"] = c.day + pd.Timedelta(days=1)
    return c


def features(c: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame({"log_today": np.log1p(c.failures), "log_mean3": np.log1p(c.mean3), "log_mean7": np.log1p(c.mean7),
                      "ratio": (c.failures + 1) / (c.mean7 + 1), "spike_today": c.spike.astype(int),
                      "spiked_week_before_tomorrow": c.spiked_week_before_tomorrow})
    return x.join(pd.get_dummies(c.band, prefix="band", dtype=int)).join(pd.get_dummies(c.error_type, dtype=int))


def score(flag: pd.Series, truth: pd.Series) -> dict:
    tp = int((flag & truth).sum())
    return {"flagged": int(flag.sum()), "spikes": int(truth.sum()), "caught": tp,
            "precision_pct": round(100 * tp / flag.sum(), 1) if flag.sum() else None,
            "recall_pct": round(100 * tp / truth.sum(), 1) if truth.sum() else None}


def run(attempts: pd.DataFrame, test_from: str = "2026-12-14") -> tuple[pd.DataFrame, pd.DataFrame]:
    c = cells(attempts)
    c = c[c.mean7.notna() & c.mean7_before.notna()]
    x = features(c)
    last = c.day.max()
    known = c.day < last                                       # tomorrow's outcome is known
    train = known & (c.tomorrow < pd.Timestamp(test_from))
    test = known & (c.tomorrow >= pd.Timestamp(test_from))
    model = LogisticRegression(max_iter=2000)
    model.fit(x[train], c.spike_tomorrow[train].astype(int))
    p = pd.Series(model.predict_proba(x)[:, 1], index=c.index)
    # the flag threshold is picked on the training weeks only (best F1), never on the test week
    yt = c.spike_tomorrow[train].astype(bool)
    f1 = {t: 2 * (q & yt).sum() / (q.sum() + yt.sum()) for t in np.arange(0.05, 0.96, 0.05) for q in [p[train] >= t]}
    cut = round(float(max(f1, key=f1.get)), 2)
    truth = c.spike_tomorrow[test].astype(bool)
    check = pd.DataFrame([
        {"method": "baseline", "label": "Spiked today, so flag tomorrow", **score(c.spike[test], truth)},
        {"method": "model", "label": "Logistic regression on recent counts", **score(p[test] >= cut, truth)},
    ])
    check["test_from"], check["test_to"] = test_from, c.tomorrow[test].max().date().isoformat()
    check["train_cells"], check["test_cells"], check["threshold_pct"] = int(train.sum()), int(test.sum()), round(100 * cut)
    nxt = c[c.day == last].assign(probability_pct=(100 * p[c.day == last]).round(1))
    nxt = nxt[nxt.probability_pct >= 100 * cut].sort_values("probability_pct", ascending=False)
    flags = pd.DataFrame({"for_date": nxt.tomorrow.dt.date.astype(str), "band": nxt.band, "error_type": nxt.error_type,
                          "probability_pct": nxt.probability_pct, "failures_today": nxt.failures,
                          "mean7": nxt.mean7.round(1)})
    return flags, check


def main() -> None:
    flags, check = run(pd.read_csv(DATA / "login_attempts.csv"))
    flags.to_csv(DATA / "spike_flags.csv", index=False)
    check.to_csv(DATA / "model_check.csv", index=False)
    print(check[["method", "flagged", "spikes", "caught", "precision_pct", "recall_pct"]].to_string(index=False))
    print(f"{len(flags)} cells flagged for {flags.for_date.iloc[0] if len(flags) else 'tomorrow'}")


if __name__ == "__main__":
    main()
