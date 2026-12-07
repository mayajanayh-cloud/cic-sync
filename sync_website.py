"""Daily website sync for the CIC Command Center.
Reads pageviews, top posts and search terms from the WordPress.com (Jetpack)
Stats API and writes them to data/website.json. Standard library only.
The access token comes from the WPCOM_TOKEN secret and is never printed.
"""
import datetime as dt
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import zoneinfo

TOKEN = os.environ["WPCOM_TOKEN"]
SITE = os.environ.get("WPCOM_SITE", "corporateincolorblog.com")
BASE = f"https://public-api.wordpress.com/rest/v1.1/sites/{SITE}/stats"
OUT = "data/website.json"
CT = zoneinfo.ZoneInfo("America/Chicago")  # the site reports days in your time zone
DAYS = 400  # about 13 months, enough for the monthly view


def get(path, **params):
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code} on {path}: {e.read().decode()[:300]}")
    except Exception as e:
        print(f"Error on {path}: {e}")
    return None


def daily_views(today):
    res = get("visits", unit="day", quantity=DAYS, date=today.isoformat())
    if not res or not res.get("data"):
        return None, []
    fields = res.get("fields", ["period", "views", "visitors"])
    ix = fields.index("views") if "views" in fields else 1
    rows = {r[0][:10]: r[ix] or 0 for r in res["data"]}
    first = dt.date.fromisoformat(min(rows))
    out = []
    d = first
    while d <= today:  # fill any missing days with 0 so the series is continuous
        out.append(rows.get(d.isoformat(), 0))
        d += dt.timedelta(days=1)
    return first.isoformat(), out


def summary_of(res, key):
    """Stats endpoints answer either {'summary': {key: [...]}} or {'days': {date: {key: [...]}}}."""
    if not res:
        return []
    if isinstance(res.get("summary"), dict):
        return res["summary"].get(key, []) or []
    merged = {}
    for day in (res.get("days") or {}).values():
        for it in day.get(key, []) or []:
            k = it.get("id") or it.get("term") or it.get("title")
            merged.setdefault(k, dict(it, views=0))
            merged[k]["views"] += it.get("views", 0)
    return list(merged.values())


def main():
    os.makedirs("data", exist_ok=True)
    # End on yesterday (Central) so the series never includes a day that is still in progress.
    today = dt.datetime.now(CT).date() - dt.timedelta(days=1)

    start, daily = daily_views(today)
    if not daily:
        raise SystemExit("Could not read pageviews. Check the WPCOM_TOKEN secret and that the site is connected to Jetpack.")

    res = get("top-posts", period="day", num=90, date=today.isoformat(), max=30, summarize=1)
    top = []
    for p in summary_of(res, "postviews"):
        if p.get("type", "post") not in ("post", "page") or not p.get("href"):
            continue
        top.append({"title": (p.get("title") or "").strip(), "url": p["href"], "views": p.get("views", 0)})
    top.sort(key=lambda x: -x["views"])

    res = get("search-terms", period="day", num=30, date=today.isoformat(), max=30, summarize=1)
    terms = [{"term": t["term"], "views": t.get("views", 0)} for t in summary_of(res, "search_terms") if t.get("term")]
    terms.sort(key=lambda x: -x["views"])
    hidden = 0
    if res:
        hidden = (res.get("summary") or {}).get("encrypted_search_terms", 0) or 0

    json.dump({
        "asOf": today.isoformat(), "site": SITE, "start": start, "daily": daily,
        "top": top[:20], "searches": terms[:25], "encryptedSearches": hidden,
    }, open(OUT, "w"), indent=1)
    print(f"Saved {len(daily)} days of pageviews, {len(top)} top posts, {len(terms)} search terms.")


if __name__ == "__main__":
    main()
