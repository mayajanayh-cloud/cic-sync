"""Daily Instagram sync for the CIC Command Center.

Reads your account and post numbers from Meta's Graph API and writes them to
data/instagram.json. Uses only the Python standard library.
The access token comes from the IG_TOKEN secret and is never printed.
"""
import datetime as dt
import json
import os
import urllib.error
import urllib.parse
import urllib.request

TOKEN = os.environ["IG_TOKEN"]
USERNAME = os.environ.get("IG_USERNAME", "corporateincolor").lower()
BASE = "https://graph.facebook.com/" + os.environ.get("GRAPH_VERSION", "v23.0")
OUT = "data/instagram.json"
HISTORY = "data/followers_history.json"


def get(path, **params):
    params["access_token"] = TOKEN
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code} on {path}: {e.read().decode()[:400]}")
    except Exception as e:  # network trouble, bad JSON
        print(f"Error on {path}: {e}")
    return None


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def insight_values(media_id):
    """Ask for the full set of metrics, then fall back to fewer if Meta refuses."""
    for metrics in ("views,reach,saved,shares,likes,comments", "views,reach,saved,shares", "views,reach"):
        res = get(f"{media_id}/insights", metric=metrics)
        if res and "data" in res:
            return {m["name"]: (m["values"][0]["value"] if m.get("values") else 0) for m in res["data"]}
    return {}


def main():
    os.makedirs("data", exist_ok=True)
    today = dt.date.today()

    accts = get("me/assigned_instagram_accounts", fields="id,username")
    if not accts or not accts.get("data"):
        raise SystemExit("Could not list Instagram accounts. Check the token and its permissions.")
    acct = next((a for a in accts["data"] if a.get("username", "").lower() == USERNAME), accts["data"][0])
    ig = acct["id"]
    print("Account:", acct.get("username"))

    prof = get(ig, fields="username,followers_count,media_count") or {}
    hist = load(HISTORY, [])
    if prof.get("followers_count") is not None:
        hist = [h for h in hist if h[0] != today.isoformat()] + [[today.isoformat(), prof["followers_count"]]]
        hist = hist[-800:]
        json.dump(hist, open(HISTORY, "w"))

    media = (get(f"{ig}/media", fields="id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,thumbnail_url,media_url", limit=50) or {}).get("data", [])
    kinds = {"REELS": "reel", "CAROUSEL_ALBUM": "carousel", "IMAGE": "image", "VIDEO": "video"}
    posts = []
    for m in media:
        ins = insight_values(m["id"])
        kind = kinds.get(m.get("media_product_type")) or kinds.get(m.get("media_type"), "post")
        if m.get("media_product_type") == "FEED" and m.get("media_type") == "CAROUSEL_ALBUM":
            kind = "carousel"
        posts.append({
            "id": m["id"], "platform": "instagram", "format": kind,
            "date": m["timestamp"][:10], "caption": (m.get("caption") or "").strip().replace("\n", " ")[:200],
            "views": ins.get("views", 0), "likes": ins.get("likes", m.get("like_count", 0)),
            "comments": ins.get("comments", m.get("comments_count", 0)),
            "shares": ins.get("shares", 0), "saves": ins.get("saved", 0),
            "link": m.get("permalink", ""), "image": "",
        })

    # Views per week for the last 8 weeks (7-day windows ending today).
    weeks = []
    for i in range(7, -1, -1):
        end = dt.datetime.combine(today - dt.timedelta(days=7 * i), dt.time(0, 0), tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(days=7)
        res = get(f"{ig}/insights", metric="views", period="day", metric_type="total_value",
                  since=int(start.timestamp()), until=int(end.timestamp()))
        value = None
        try:
            value = res["data"][0]["total_value"]["value"]
        except Exception:
            pass
        weeks.append([end.date().isoformat(), value])

    json.dump({
        "asOf": today.isoformat(), "username": prof.get("username"),
        "followers": hist, "views": weeks, "posts": posts,
    }, open(OUT, "w"), indent=1)
    print(f"Saved {len(posts)} posts, {len(hist)} follower snapshots, "
          f"{sum(1 for w in weeks if w[1] is not None)}/8 weekly view totals.")


if __name__ == "__main__":
    main()
