"""Turn data.gov.my GTFS zips into data/<map>.json (standard library only)."""
import csv, io, json, time, zipfile, urllib.request
from datetime import datetime, timezone

BASE = "https://api.data.gov.my/gtfs-static/"
P = "prasarana?category="
MAPS = {
    "klang-valley": [P+"rapid-bus-kl", P+"rapid-bus-mrtfeeder"],
    "penang": [P+"rapid-bus-penang"],
    **{c: ["mybas-"+c] for c in ["kangar","alor-setar","kota-bharu","kuala-terengganu","ipoh"]},
    "seremban": ["mybas-seremban-a", "mybas-seremban-b"],
    **{c: ["mybas-"+c] for c in ["melaka","johor","kuching"]},
}

def fetch(path):
    for attempt in range(4):
        try:
            req = urllib.request.Request(BASE+path, headers={"User-Agent": "bus-stop-viewer"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return zipfile.ZipFile(io.BytesIO(r.read()))
        except Exception:
            if attempt == 3: raise
            time.sleep(20 * (attempt + 1))

def rows(z, name):
    with z.open(name) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"), skipinitialspace=True):
            yield {k.strip(): (v or "").strip() for k, v in row.items() if k}

def read_feed(z, feed):
    if feed.endswith("rapid-bus-mrtfeeder"):
        column = "route_long_name"
    elif feed.startswith(("mybas-ipoh", "mybas-seremban")):
        column = "route_id"
    else:
        column = "route_short_name"
    routes = {r["route_id"]: (r.get(column) or r["route_id"], r.get("route_long_name", ""))
              for r in rows(z, "routes.txt")}
    trips = {t["trip_id"]: t["route_id"] for t in rows(z, "trips.txt")}
    served = {}
    for s in rows(z, "stop_times.txt"):
        route = routes.get(trips.get(s["trip_id"]))
        if route: served.setdefault(s["stop_id"], set()).add(route)
    out = []
    for s in rows(z, "stops.txt"):
        if s["stop_id"] not in served: continue      # hide stops with no routes
        try: lat, lon = float(s["stop_lat"]), float(s["stop_lon"])
        except (KeyError, ValueError): continue
        if not (lat and lon): continue
        out.append([s.get("stop_code") or s["stop_id"], s.get("stop_name", ""),
                    round(lat, 6), round(lon, 6), sorted(served[s["stop_id"]]), s.get("stop_desc", "")])
    return out

ok = 0
for key, feeds in MAPS.items():
    try:
        stops = []
        for feed in feeds:
            stops += read_feed(fetch(feed), feed)
            time.sleep(10)                           # respect the API rate limit
        if not stops: raise ValueError("no served stops")
        with open(f"data/{key}.json", "w", encoding="utf-8") as f:
            json.dump({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "stops": stops},
                      f, ensure_ascii=False, separators=(",", ":"))
        ok += 1
        print(key, len(stops), "stops")
    except Exception as e:                           # keep the previous file
        print(f"::warning::{key} failed: {e}")
if not ok: raise SystemExit("Every map failed")
