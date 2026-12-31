"""Turn data.gov.my GTFS zips into data/<map>.json (standard library only)."""
import csv, io, json, math, os, re, time, zipfile, urllib.request
import changes
from datetime import timedelta, datetime, timezone

BASE = "https://api.data.gov.my/gtfs-static/"
P = "prasarana?category="
MAPS = {
    "klang-valley": [P+"rapid-bus-kl", P+"rapid-bus-mrtfeeder"],
    "penang": [P+"rapid-bus-penang"],
    "kangar-alor-setar": ["mybas-kangar", "mybas-alor-setar"],
    **{c: ["mybas-"+c] for c in ["kota-bharu","kuala-terengganu","ipoh"]},
    "seremban": ["mybas-seremban-a", "mybas-seremban-b"],
    **{c: ["mybas-"+c] for c in ["melaka","johor","kuching"]},
}

def fetch(path):
    for attempt in range(4):
        try:
            req = urllib.request.Request(BASE+path, headers={"User-Agent": "bus-route-viewer"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return zipfile.ZipFile(io.BytesIO(r.read()))
        except Exception:
            if attempt == 3: raise
            time.sleep(20 * (attempt + 1))

def rows(z, name):
    with z.open(name) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"), skipinitialspace=True):
            yield {k.strip(): (v or "").strip() for k, v in row.items() if k}

def simplify(pts, tol=5):
    """Douglas-Peucker, tolerance in metres, to keep the files small."""
    if len(pts) < 3: return pts
    k = math.cos(math.radians(pts[0][0]))
    xy = [(lon * 111320 * k, lat * 110540) for lat, lon in pts]
    keep, todo = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while todo:
        a, b = todo.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        far, at = tol, None
        for i in range(a + 1, b):
            px, py = xy[i][0] - ax, xy[i][1] - ay
            t = max(0, min(1, (px*dx + py*dy) / (dx*dx + dy*dy or 1)))
            d = math.hypot(px - t*dx, py - t*dy)
            if d > far: far, at = d, i
        if at is not None:
            keep.add(at); todo += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]

def point(row, a, b):
    try: p = [round(float(row[a]), 5), round(float(row[b]), 5)]
    except (KeyError, ValueError): return None
    return p if all(p) else None

STRAIGHT = ("mybas-kangar", "mybas-alor-setar", "mybas-kota-bharu", "mybas-kuala-terengganu",
            "mybas-ipoh", "mybas-seremban", "mybas-kuching")   # shapes only join the stops
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

def secs(t):
    try: h, m, s = map(int, t.split(":"))
    except ValueError: return None
    return h*3600 + m*60 + s

def clock(t):
    return f"{t//3600%24:02d}:{t//60%60:02d}" + (" (+1)" if t >= 86400 else "")

def day_label(c):
    on = [i for i, d in enumerate(DAYS) if c.get(d) == "1"]
    if not on: return "Special days"
    if len(on) == 7: return "Daily"
    short = [d[:3].title() for d in DAYS]
    if len(on) > 2 and on[-1] - on[0] == len(on) - 1: return f"{short[on[0]]} to {short[on[-1]]}"
    return ", ".join(short[i] for i in on)

def metres(line):
    total = 0
    for (a, b), (c, d) in zip(line, line[1:]):
        total += math.hypot((d-b) * 111320 * math.cos(math.radians(a)), (c-a) * 110540)
    return total

def off_by(p, line):
    """Distance in metres from a stop to a line."""
    k = 111320 * math.cos(math.radians(p[0]))
    xy = [((lon-p[1]) * k, (lat-p[0]) * 110540) for lat, lon in line]
    best = math.inf
    for (ax, ay), (bx, by) in zip(xy, xy[1:]):
        dx, dy = bx-ax, by-ay
        t = max(0, min(1, -(ax*dx + ay*dy) / (dx*dx + dy*dy or 1)))
        best = min(best, math.hypot(ax + t*dx, ay + t*dy))
    return best

def own_lines(key):
    """Hand-drawn route paths from shapes/<map>.geojson, grouped by route."""
    path, out = f"shapes/{key}.geojson", {}
    if not os.path.exists(path): return out
    with open(path, encoding="utf-8") as f:
        for feat in json.load(f)["features"]:
            g, route = feat["geometry"], str(feat["properties"].get("route", "")).strip().lower()
            if route and g["type"] == "LineString":
                out.setdefault(route, []).append([[round(p[1], 5), round(p[0], 5)] for p in g["coordinates"]])
    return out

def services(z):
    """Each service's weekdays and, where the feed has usable ones, its actual dates."""
    weekdays, dates = {}, {}
    day = lambda t: datetime.strptime(t.strip(), "%Y%m%d").date()
    if "calendar.txt" in z.namelist():
        for r in rows(z, "calendar.txt"):
            sid = r["service_id"]
            on = weekdays[sid] = {i for i, d in enumerate(DAYS) if r.get(d) == "1"}
            try: a, b = day(r["start_date"]), day(r["end_date"])
            except (KeyError, ValueError): continue
            if a == b and len(on) > 1: continue      # placeholder dates: label by weekday only
            dates[sid] = {a + timedelta(n) for n in range((b-a).days + 1) if (a + timedelta(n)).weekday() in on}
    if "calendar_dates.txt" in z.namelist():
        for r in rows(z, "calendar_dates.txt"):
            sid, d = r["service_id"], day(r["date"])
            if r["exception_type"] == "1": dates.setdefault(sid, set()).add(d)
            else: dates.get(sid, set()).discard(d)
    return weekdays, dates

def weekday_text(on):
    return day_label({d: "1" if i in on else "0" for i, d in enumerate(DAYS)})

def date_label(dates):
    """For example: Sat, Sun, 2 Jan 2027 to 31 Jan 2027, also Fri 1 Jan 2027."""
    ds = sorted(dates)
    short = lambda d: f"{d.day} {d:%b %Y}"
    full = lambda d: f"{d:%a} {short(d)}"
    if len(ds) <= 4: return ", ".join(map(full, ds))
    span = [ds[0] + timedelta(n) for n in range((ds[-1]-ds[0]).days + 1)]
    usual = {w for w in range(7)
             if sum(d.weekday() == w for d in dates) * 2 > sum(d.weekday() == w for d in span)}
    main = [d for d in ds if d.weekday() in usual]
    if not main: return ", ".join(map(full, ds))
    text = f"{weekday_text(usual)}, {short(main[0])} to {short(main[-1])}"
    skipped = [d for d in span if main[0] <= d <= main[-1] and d.weekday() in usual and d not in dates]
    extra = [d for d in ds if d.weekday() not in usual]
    if skipped: text += ", except " + ", ".join(map(short, skipped))
    if extra: text += ", also " + ", ".join(map(full, extra))
    return text

def timetable(ids, trips, times, freq, calendar):
    """Departures from the first stop. Identical timetables share one entry."""
    weekdays, dates = calendar
    by_service = {}
    for tid in ids:
        first = times[tid][0]
        d = by_service.setdefault(trips[tid].get("service_id"), (set(), set()))
        if tid in freq: d[1].update(freq[tid])
        elif first[3] is not None: d[0].add(first[3])
    same = {}
    for sid, (at, every) in by_service.items():
        if at or every: same.setdefault((tuple(sorted(at)), tuple(sorted(every))), []).append(sid)
    out = []
    for (at, every), sids in same.items():
        ds = set().union(*(dates.get(s, set()) for s in sids))
        parts = [date_label(ds)] if ds else []
        undated = set().union(*(weekdays.get(s, set()) for s in sids if not dates.get(s)))
        if undated or not ds: parts.append(weekday_text(undated) if undated else "Days not stated")
        out.append((min(ds, default=datetime.max.date()), "; ".join(parts),
                    {"times": [clock(t) for t in at], "every": [[clock(a), clock(b), round(h/60)] for a, b, h in every]}))
    return [{"days": label, **body} for _, label, body in sorted(out, key=lambda x: x[:2])]

def read_feed(z, feed, stops, routes, own):
    """Add one feed's stops and routes to the map's two lists."""
    name = feed.split("=")[-1]
    if name == "rapid-bus-mrtfeeder": column = "route_long_name"
    elif name.startswith(("mybas-ipoh", "mybas-seremban")): column = "route_id"
    else: column = "route_short_name"

    shapes = {}
    if "shapes.txt" in z.namelist():
        for r in rows(z, "shapes.txt"):
            p = point(r, "shape_pt_lat", "shape_pt_lon")
            if p: shapes.setdefault(r["shape_id"], []).append((float(r["shape_pt_sequence"]), p))
    shapes = {k: simplify([p for _, p in sorted(v)]) for k, v in shapes.items()}

    info = {s["stop_id"]: s for s in rows(z, "stops.txt")}
    trips = {t["trip_id"]: t for t in rows(z, "trips.txt")}
    times = {}
    for r in rows(z, "stop_times.txt"):
        times.setdefault(r["trip_id"], []).append((int(r["stop_sequence"]), r["stop_id"],
            secs(r.get("arrival_time", "")), secs(r.get("departure_time", ""))))

    for v in times.values(): v.sort(key=lambda x: x[0])
    freq, calendar = {}, services(z)
    if "frequencies.txt" in z.namelist():
        for r in rows(z, "frequencies.txt"):
            a, b, h = secs(r["start_time"]), secs(r["end_time"]), int(r["headway_secs"] or 0)
            if a is not None and b is not None and h: freq.setdefault(r["trip_id"], []).append((a, b, h))

    before = len(routes)
    patterns = {}   # route -> (direction, headsign) -> Counter of (shape, stop ids)
    for tid, seq in times.items():
        t = trips.get(tid)
        if not t: continue
        way = (t.get("direction_id", ""), t.get("trip_headsign", ""))
        pattern = (t.get("shape_id", ""), tuple(x[1] for x in seq))
        patterns.setdefault(t["route_id"], {}).setdefault(way, {}).setdefault(pattern, []).append(tid)

    index = {}
    def stop_index(sid):
        if sid not in index:
            s = info.get(sid)
            p = s and point(s, "stop_lat", "stop_lon")
            if p:
                index[sid] = len(stops)
                stops.append([s.get("stop_code") or sid, s.get("stop_name", ""), *p, s.get("stop_desc", ""), name])
            else: index[sid] = None
        return index[sid]

    for r in rows(z, "routes.txt"):
        dirs, merged = [], {}
        for (direction, headsign), found in sorted(patterns.get(r["route_id"], {}).items()):
            usual = max(found, key=lambda p: len(found[p]))      # the usual trip pattern
            every = [t for ids in found.values() for t in ids if times[t][0][1] == usual[1][0]]
            merged.setdefault(usual, [headsign, [], []])
            merged[usual][1] += every
            merged[usual][2] += found[usual]
        label = r.get(column) or r["route_id"]
        for (shape, ids), (headsign, every, same) in merged.items():
            keep = [(n, i) for n, i in enumerate(map(stop_index, ids)) if i is not None]
            if not keep: continue
            order = [i for _, i in keep]
            line, approx = shapes.get(shape, []), not shapes.get(shape) or name.startswith(STRAIGHT)
            drawn = own.get(label.lower(), []) + own.get(r["route_id"].lower(), [])
            if drawn:       # use the drawing that passes closest to this direction's stops
                miss = lambda l: sum(off_by(stops[i][2:4], l) for i in order) / len(order)
                best = min(drawn, key=miss)
                if miss(best) < 200: line, approx = best, False
            runs = []       # (duration, trip) from first departure to last arrival
            for t in same:
                a, b = times[t][0][3], times[t][-1][2]
                if a is not None and b is not None and b > a: runs.append((b - a, t))
            mins, span, offsets = None, None, []
            if runs:
                dur, t = sorted(runs)[len(runs)//2]              # median trip
                mins = round(dur / 60)
                span = [round(min(runs)[0] / 60), round(max(runs)[0] / 60)]
                start = times[t][0][3]
                offsets = [None if times[t][n][2] is None else round((times[t][n][2]-start)/60) for n, _ in keep]
            dirs.append({"name": "To " + (headsign or stops[order[-1]][1]), "stops": order, "line": line,
                         "approx": approx, "km": round(metres(line or [stops[i][2:4] for i in order]) / 1000, 1),
                         "mins": mins, "range": span, "at": offsets, "table": timetable(every, trips, times, freq, calendar)})
        if not dirs: continue
        long = r.get("route_long_name", "")
        if name in ("rapid-bus-mrtfeeder", "rapid-bus-penang") and long.strip() in ("", label):
            # these feeds only repeat the code, so take the name from the trips' headsign
            signs = [(t.get("direction_id", ""), t.get("trip_headsign", "").strip())
                     for t in trips.values() if t["route_id"] == r["route_id"]]
            signs = [x for x in signs if x[1]]
            if signs:
                first = min(d for d, _ in signs)
                usual = [h for d, h in signs if d == first]
                long = max(sorted(set(usual)), key=usual.count)
        color = r.get("route_color", "").lstrip("#")
        routes.append({"id": name + ":" + r["route_id"], "label": label,
                       "long": long,
                       "color": "#" + color if len(color) == 6 and color.upper() != "FFFFFF" else "",
                       "dirs": dirs})

    for sid in info: stop_index(sid)          # also keep stops with no routes

    if len(routes) == before:       # say where the files stop matching each other
        ids = [r["route_id"] for r in rows(z, "routes.txt")]
        used = [t["route_id"] for t in trips.values()]
        print(f"::warning::{name}: routes={len(ids)} trips={len(trips)} trips-with-stop-times={len(trips.keys() & times.keys())} "
              f"stops={len(info)} | routes.txt {ids[:3]} | trips.txt route_id {used[:3]} trip_id {list(trips)[:3]} "
              f"| stop_times.txt trip_id {list(times)[:3]}")

ok = 0
for key, feeds in MAPS.items():
    try:
        stops, routes = [], []
        own = own_lines(key)
        for feed in feeds:
            read_feed(fetch(feed), feed, stops, routes, own)
            time.sleep(10)                           # respect the API rate limit
        if not stops: raise ValueError("no stops")
        if not routes and os.path.exists(f"data/{key}.json"):
            with open(f"data/{key}.json", encoding="utf-8") as f:
                if json.load(f)["routes"]: raise ValueError("no trips; keeping previous data")
        routes.sort(key=lambda r: re.sub(r"\d+", lambda m: m[0].zfill(6), r["label"].lower()))
        data = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "stops": stops, "routes": routes}
        try: changes.record(key, data)
        except Exception as e: print(f"::warning::{key} change log failed: {e}")
        with open(f"data/{key}.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        ok += 1
        print(key, len(routes), "routes", len(stops), "stops")
    except Exception as e:                           # keep the previous file
        print(f"::warning::{key} failed: {e}")
if not ok: raise SystemExit("Every map failed")
