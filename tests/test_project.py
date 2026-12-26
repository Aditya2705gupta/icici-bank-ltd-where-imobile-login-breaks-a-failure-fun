import os
import sys
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from generate_dataset import generate, simulate  # noqa: E402
from helpers import SCHEMA, engine, load, queries, run  # noqa: E402

neon = pytest.mark.skipif(not os.environ.get("DATABASE_URL") and not (ROOT / ".env").exists(),
                          reason="needs DATABASE_URL (Neon)")


def test_data_reproduces():
    assert generate().read_text() == generate().read_text()


def test_queries_are_named():
    assert queries(), "sql/queries.sql has no '-- name:' queries"


def test_sessions_stop_at_first_success():
    rows = pd.DataFrame(simulate(days=3, sessions_per_day=200))
    last = rows.groupby("session_id").attempt_no.transform("max")
    assert (rows[rows.success == 1].attempt_no == last[rows.success == 1]).all()
    assert ((rows.success == 1) == (rows.last_step == 4)).all()


@neon
def test_every_query_runs_on_neon():
    generate()
    load()
    for name in queries():
        assert len(run(name)), f"{name} returned no rows"


@neon
def test_dip_is_explained_by_evening_verification():
    k = run("session_kpis").query("platform == 'all' and week != 'all'").sort_values("week")
    assert k.login_success_pct.iloc[-1] < k.login_success_pct.iloc[-2] - 1
    d = run("dip_by_bucket").query("platform == 'all' and band == 'all'")
    top = d[d.week == d.week.max()].sort_values("change_pts").iloc[-1]
    assert top.error_type == "verify_failed"
    # the split is exact: the buckets' changes add up to the change in login success
    drop = k.login_success_pct.iloc[-2] - k.login_success_pct.iloc[-1]
    assert abs(d[d.week == d.week.max()].change_pts.sum() - drop) < 0.05


def scenario(rows: list[dict], names: list[str]) -> dict[str, pd.DataFrame]:
    """Load scenario rows into a scratch schema on Neon and run the named queries there."""
    schema, out = SCHEMA[:50] + "_scenario", {}   # Postgres names stop at 63 characters
    with engine().begin() as con:
        con.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        con.execute(text(f'CREATE SCHEMA "{schema}"'))
        pd.DataFrame(rows).replace({"error_type": {"": None}}).to_sql("login_attempts", con, schema=schema, index=False)
        pd.read_csv(ROOT / "data" / "error_buckets.csv").to_sql("error_buckets", con, schema=schema, index=False)
        con.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        for n in names:
            out[n] = pd.read_sql(text(queries()[n]), con)
        con.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    return out


@neon
def test_scenario_quiet_week_has_no_dip():
    r = scenario(simulate(sessions_per_day=800, incident=False), ["session_kpis", "dip_by_bucket"])
    k = r["session_kpis"].query("platform == 'all' and week != 'all'").sort_values("week")
    assert abs(k.login_success_pct.iloc[-1] - k.login_success_pct.iloc[-2]) < 1
    d = r["dip_by_bucket"].query("platform == 'all' and band == 'all'")
    assert d[d.week == d.week.max()].change_pts.max() < 0.6


@neon
def test_scenario_one_bad_hour_tops_the_scorecard():
    r = scenario(simulate(days=7, sessions_per_day=300, forced=(20, "something_wrong")), ["bucket_scorecard", "failures_by_hour"])
    b = r["bucket_scorecard"].query("week == 'all' and platform == 'all'")
    assert b.sort_values("cost_rank").iloc[0].error_type == "something_wrong"
    h = r["failures_by_hour"].query("week == 'all' and platform == 'all'")
    worst = h.sort_values("per_1000_attempts").iloc[-1]
    assert (worst.band, worst.error_type) == (6, "something_wrong")


@neon
def test_scenario_everyone_recovers_costs_no_contacts():
    r = scenario(simulate(days=7, sessions_per_day=300, always_recover=True), ["session_kpis", "bucket_scorecard", "bank_scale"])
    k = r["session_kpis"].query("week == 'all' and platform == 'all'").iloc[0]
    assert k.recovery_pct == 100 and k.login_success_pct == 100
    assert r["bucket_scorecard"].est_contacts.sum() == 0
    assert r["bank_scale"].bank_contacts_per_day.sum() == 0
