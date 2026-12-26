"""Scrape recent public App Store reviews (India) for iMobile and two private-bank rivals into data/live/*.csv.

Source: Apple's official public customer-reviews RSS feed and the iTunes lookup API (listed in
workflow/data/live_sources.md). polite.get checks robots.txt and waits between requests.
Reviewer names and profile links are dropped: only rating, title, text, version and date are kept.
Run: .venv/bin/python scraper/scrape.py
"""
import csv
from datetime import datetime, timezone
from pathlib import Path

try:
    from scraper import polite
except ImportError:  # run as a script
    import polite

OUT = Path(__file__).resolve().parent.parent / "data" / "live"

# App Store ids found with https://itunes.apple.com/search?term=<app>&country=in&entity=software
APPS = {
    "icici_imobile": 375276006,
    "hdfc_bank": 6504402552,
    "axis_mobile": 699582556,
}
FEED = "https://itunes.apple.com/in/rss/customerreviews/page={page}/id={id}/sortby=mostrecent/json"
LOOKUP = "https://itunes.apple.com/lookup?id={ids}&country=in"


def save(name: str, rows: list[dict]) -> Path:
    """Write rows to data/live/<name>.csv with a fetched_at column."""
    if not rows:
        raise SystemExit(f"{name}: no rows scraped; the page may have changed")
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = OUT / f"{name}.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[*rows[0].keys(), "fetched_at"])
        w.writeheader()
        w.writerows({**r, "fetched_at": stamp} for r in rows)
    return path


def reviews(app: str, app_id: int) -> list[dict]:
    rows, seen = [], set()
    for page in range(1, 11):  # the feed stops at 10 pages of 50
        entries = polite.get(FEED.format(page=page, id=app_id)).json()["feed"].get("entry", [])
        if isinstance(entries, dict):  # a single entry comes back as an object
            entries = [entries]
        for e in entries:
            if "im:rating" not in e or e["id"]["label"] in seen:
                continue
            seen.add(e["id"]["label"])
            rows.append({
                "app": app,
                "review_id": e["id"]["label"],
                "rating": int(e["im:rating"]["label"]),
                "title": e["title"]["label"].strip(),
                "text": " ".join(e["content"]["label"].split()),
                "app_version": e["im:version"]["label"],
                "reviewed_at": e["updated"]["label"],
            })
        if not entries:
            break
    return rows


def apps() -> list[dict]:
    res = polite.get(LOOKUP.format(ids=",".join(map(str, APPS.values())))).json()["results"]
    by_id = {a["trackId"]: a for a in res}
    return [{
        "app": app,
        "app_id": app_id,
        "name": by_id[app_id]["trackName"],
        "seller": by_id[app_id]["sellerName"],
        "avg_rating": round(by_id[app_id]["averageUserRating"], 2),
        "rating_count": by_id[app_id]["userRatingCount"],
        "current_version": by_id[app_id]["version"],
        "version_released_at": by_id[app_id]["currentVersionReleaseDate"],
    } for app, app_id in APPS.items()]


def main() -> None:
    save("apps", apps())
    rows = [r for app, app_id in APPS.items() for r in reviews(app, app_id)]
    assert all(1 <= r["rating"] <= 5 and r["text"] for r in rows), "bad review row"
    save("reviews", rows)
    for app in APPS:
        print(app, sum(r["app"] == app for r in rows), "reviews")


if __name__ == "__main__":
    main()
