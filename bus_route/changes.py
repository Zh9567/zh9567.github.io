"""Compare the previous and new map data, and log what changed."""
import json, math, os

LOG, TITLE = "data/changes.md", "# Bus data changes\n\n"

def index(data):
    stops, routes = data["stops"], {}
    used = {(s[5], s[0]): s for s in stops}
    for r in data["routes"]:
        ways = {}
        for d in r["dirs"]:
            ways.setdefault(d["name"], []).append(d)
        routes[r["id"]] = (r, ways)
    return used, routes

def part(ways, get):
    return sorted(json.dumps(get(d), sort_keys=True) for d in ways)

def compare(old, new):
    (s0, r0), (s1, r1), out = index(old), index(new), []
    stop = lambda k, s: f"{s[1]} ({k[1]}, {k[0]})"
    out += [f"New stop: {stop(k, s1[k])}" for k in sorted(s1.keys() - s0.keys())]
    out += [f"Removed stop: {stop(k, s0[k])}" for k in sorted(s0.keys() - s1.keys())]
    for k in sorted(s0.keys() & s1.keys()):
        a, b = s0[k], s1[k]
        if a[1] != b[1]: out.append(f"Renamed stop {k[1]} ({k[0]}): {a[1]} → {b[1]}")
        m = math.hypot((b[2]-a[2]) * 110540, (b[3]-a[3]) * 111320 * math.cos(math.radians(a[2])))
        if m > 20: out.append(f"Moved stop: {stop(k, b)} by {m:.0f} m")
    name = lambda r: f"{r['label']} ({r['id']})"
    out += [f"New route: {name(r1[k][0])}" for k in sorted(r1.keys() - r0.keys())]
    out += [f"Removed route: {name(r0[k][0])}" for k in sorted(r0.keys() - r1.keys())]
    for k in sorted(r0.keys() & r1.keys()):
        (a, wa), (b, wb) = r0[k], r1[k]
        if (a["label"], a["long"]) != (b["label"], b["long"]):
            out.append(f"Renamed route: {a['label']} {a['long']} → {b['label']} {b['long']}")
        out += [f"Route {name(b)}: new direction {w}" for w in sorted(wb.keys() - wa.keys())]
        out += [f"Route {name(b)}: removed direction {w}" for w in sorted(wa.keys() - wb.keys())]
        for w in sorted(wa.keys() & wb.keys()):
            checks = {
                "stop sequence": lambda data, stops: [stops[i][0] for i in data["stops"]],
                "timetable": lambda data, stops: sorted({json.dumps([t["times"], t["every"]]) for t in data.get("table", [])}),
                "travel time": lambda data, stops: data.get("mins"),
                "route path": lambda data, stops: data.get("line"),
            }
            found = [label for label, get in checks.items()
                     if part(wa[w], lambda d: get(d, old["stops"])) != part(wb[w], lambda d: get(d, new["stops"]))]
            if found: out.append(f"Route {name(b)}, {w}: {', '.join(found)} changed")
    return out

def record(key, new):
    """Call before data/<key>.json is overwritten."""
    path = f"data/{key}.json"
    if not os.path.exists(path): return
    with open(path, encoding="utf-8") as f:
        old = json.load(f)
    if any("table" not in d for r in old["routes"] for d in r["dirs"]): return
    if any(len(s) < 6 for s in old["stops"]): return
    lines = compare(old, new)
    if not lines: return
    past = ""
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8") as f:
            past = f.read().removeprefix(TITLE)
    entry = f"## {new['updated']}: {key}\n\n" + "".join(f"- {x}\n" for x in lines)
    with open(LOG, "w", encoding="utf-8") as f:
        f.write(TITLE + entry + "\n" + past)
