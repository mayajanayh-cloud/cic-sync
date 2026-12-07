"""Daily Google Search Console sync for the CIC Command Center.

Reads the top search queries that led people to the blog (last 28 days) from the
Search Console API and writes them to data/searches.json.
The service account key comes from the GSC_KEY secret and is never printed.
"""
import datetime as dt
import json
import os
import urllib.parse

SITE = os.environ.get("GSC_SITE", "https://corporateincolorblog.com/")
OUT = "data/searches.json"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def parse_rows(rows):
    """Turn API rows into the shape the dashboard reads, best first."""
    out = []
    for r in rows or []:
        keys = r.get("keys") or []
        if not keys:
            continue
        out.append({
            "query": str(keys[0]),
            "clicks": int(r.get("clicks", 0)),
            "impressions": int(r.get("impressions", 0)),
            "position": round(float(r.get("position", 0)), 1),
        })
    out.sort(key=lambda x: (-x["clicks"], -x["impressions"]))
    return out[:25]


def main():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    info = json.loads(os.environ["GSC_KEY"])
    creds = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
    session = AuthorizedSession(creds)

    end = dt.date.today() - dt.timedelta(days=3)  # Search Console data runs a couple of days behind
    start = end - dt.timedelta(days=27)
    url = "https://www.googleapis.com/webmasters/v3/sites/" + urllib.parse.quote(SITE, safe="") + "/searchAnalytics/query"
    res = session.post(url, json={
        "startDate": start.isoformat(), "endDate": end.isoformat(),
        "dimensions": ["query"], "type": "web", "rowLimit": 100,
    }, timeout=60)
    if res.status_code != 200:
        raise SystemExit(f"Search Console answered {res.status_code}: {res.text[:300]}")
    queries = parse_rows(res.json().get("rows"))

    os.makedirs("data", exist_ok=True)
    json.dump({"asOf": end.isoformat(), "site": SITE, "days": 28, "queries": queries},
              open(OUT, "w"), indent=1)
    print(f"Saved {len(queries)} search queries for {start} to {end}.")


if __name__ == "__main__":
    main()
