# Summarize a probe JSONL log per step block. Pure Python (run with Blender's python -I).
#   python analyze_probe.py D:/TimelapseSpike/logs/probe_s1.jsonl
import json, sys
from collections import Counter

rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
blocks, cur = [], None
for r in rows:
    if r["k"] == "STEP" and r["name"].endswith(":begin"):
        cur = {"name": r["name"][:-6], "t0": r["t"], "rows": [], "t_done": None, "t_end": None, "snap": None}
        blocks.append(cur)
        continue
    if cur is None:
        continue
    if r["k"] == "STEP" and r["name"].endswith(":actions_done"):
        cur["t_done"] = r["t"]
    elif r["k"] == "STEP" and r["name"].endswith(":end"):
        cur["t_end"] = r["t"]
    elif r["k"] == "undo_stack" and cur["t_end"] is not None and cur["snap"] is None:
        cur["snap"] = r
    else:
        cur["rows"].append(r)

prev_n, prev_active = None, None
print(f"{'step':22} {'dg_post(act/settle)':>19} {'geom':>4} {'undo/redo h':>11} {'msgbus':>6} {'last_dg_after_done':>18} {'watcher saw':30} undo stack")
for b in blocks:
    rs = b["rows"]
    dg = [r for r in rs if r["k"] == "dg_post"]
    dg_act = sum(1 for r in dg if b["t_done"] is None or r["t"] <= b["t_done"])
    dg_set = len(dg) - dg_act
    geom = sum(1 for r in dg if any(u[2] for u in r["ups"]))
    ur = Counter(r["k"] for r in rs if r["k"] in ("undo_pre", "undo_post", "redo_pre", "redo_post"))
    ur_s = f"u{ur['undo_post']}/r{ur['redo_post']}"
    mb = sum(1 for r in rs if r["k"].startswith("msgbus"))
    last = max((r["t"] for r in dg), default=None)
    lad = "-" if last is None or b["t_done"] is None else f"{last - b['t_done']:+.0f} ms"
    ins = [f"{r['ev'][:5]}.{r['val'][0]}" for r in rs if r["k"] == "in"]
    s = b["snap"]
    if s:
        ch = ""
        if prev_n is not None:
            ch = f" (n{s['n'] - prev_n:+d}, act{(s['active'] or 0) - (prev_active or 0):+d})"
        stack = f"n={s['n']} act={s['active']}{ch} top={s['top'][-1][1] if s['top'] else None!r} {s['ms']}ms"
        prev_n, prev_active = s["n"], s["active"]
    else:
        stack = "-"
    print(f"{b['name']:22} {dg_act:>9}/{dg_set:<9} {geom:>4} {ur_s:>11} {mb:>6} {lad:>18} {' '.join(ins)[:30]:30} {stack}")
errs = [r for r in rows if r["k"] in ("driver_err", "watch_err", "watch_cancelled")]
print("errors/cancel:", errs[:5])
