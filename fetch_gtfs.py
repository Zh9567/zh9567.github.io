"""Download GTFS feeds from data.gov.my and save one small JSON file per service."""
import csv, io, json, sys, time, urllib.request, zipfile
from pathlib import Path

BASE = "https://api.data.gov.my/gtfs-static/"
MYBAS = ["johor", "kangar", "alor-setar", "kuala-terengganu", "kota-bharu", "kuching",
         "melaka", "ipoh", "seremban-a", "seremban-b"]
RAPID = ["kl", "mrtfeeder", "penang"]
FEEDS = {f"mybas-{n}": f"{BASE}mybas-{n}" for n in MYBAS}
FEEDS |= {f"rapid-bus-{n}": f"{BASE}prasarana?category=rapid-bus-{n}" for n in RAPID}
OUT = Path("bus_stop/data")

def download(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "zh9567-mapping"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:
            print(f"  attempt {attempt + 1} failed: {e}")
            time.sleep(65)
    raise RuntimeError("download failed")

def convert(blob):
    z = zipfile.ZipFile(io.BytesIO(blob))
    def rows(name):
        return csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig"))
    routes, route_index = [], {}
    for r in rows("routes.txt"):
        route_index[r["route_id"]] = len(routes)
        routes.append([r.get("route_short_name") or r["route_id"], r.get("route_long_name") or ""])
    trips = {t["trip_id"]: t["route_id"] for t in rows("trips.txt")}
    served = {}
    for s in rows("stop_times.txt"):
        route = route_index.get(trips.get(s["trip_id"]))
        if route is not None:
            served.setdefault(s["stop_id"], set()).add(route)
    stops = []
    for s in rows("stops.txt"):
        if s.get("stop_lat") and s.get("stop_lon"):
            stops.append([round(float(s["stop_lat"]), 6), round(float(s["stop_lon"]), 6),
                          s.get("stop_name") or "", s.get("stop_desc") or "",
                          sorted(served.get(s["stop_id"], []))])
    if not stops:
        raise ValueError("feed has no stops")
    return {"routes": routes, "stops": stops}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for i, (key, url) in enumerate(FEEDS.items()):
        if i:
            time.sleep(20)  # the API allows 4 requests per minute
        print(key)
        try:
            data = convert(download(url))
            (OUT / f"{key}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
        except Exception as e:
            print(f"  kept old file: {e}")
            failed.append(key)
    if failed:
        print("::warning::Not updated: " + ", ".join(failed))
    sys.exit(1 if len(failed) == len(FEEDS) else 0)
