"""UI-safe artifacts (no A1-A7 keys) + discrepancy log."""
import json, os, time
from .config import iso
from .engine import cell_meta

LEGEND = {"0": "no row", "1": "up", "2": "down - unplanned", "3": "down - planned",
          "4": "sleeping suspect", "5": "decommissioned (expected silence)", "6": "single down blip (<2 intervals)"}


def build_ui_state(res, sleepers, refs, cfg, state):
    n = cfg.n_intervals
    order = sorted(res["series"], key=lambda c: (cell_meta(refs, c)["site_id"], c))
    code = {}
    for inc in res["incidents"]:
        for c, s, e in inc["outages"]:
            for i in range(s, e + 1):
                code[(c, i)] = 3 if inc["planned"] else 2
    sl = {}
    for s in sleepers:
        for i in range(s["first_idx"], s["last_idx"] + 1):
            sl[(s["cell_id"], i)] = 4
    matrix = []
    for c in order:
        m = cell_meta(refs, c)
        present = {r[0] for r in state[c]}
        row = []
        for i in range(n):
            if i in present and (c, i) in code:
                v = code[(c, i)]
            elif i in present and i in res["series"][c]["down"]:
                v = 6
            elif (c, i) in sl and i in present:
                v = 4
            elif i in present:
                v = 1
            elif m["decom"] is not None and cfg.t0 + i * cfg.interval_sec >= m["decom"]:
                v = 5
            else:
                v = 0
            row.append(str(v))
        matrix.append("".join(row))
    incs = []
    for k, inc in enumerate(res["incidents"], 1):
        incs.append({"id": f"INC-{k:03d}", "site_id": inc["site_id"], "cells": inc["cells"],
                     "start": iso(cfg.t0 + inc["start"] * cfg.interval_sec),
                     "end": iso(cfg.t0 + (inc["end"] + 1) * cfg.interval_sec),
                     "down_intervals": inc["end"] - inc["start"] + 1,
                     "duration_min": (inc["end"] - inc["start"] + 1) * cfg.interval_sec // 60,
                     "classification": "Planned" if inc["planned"] else "Unplanned",
                     "maintenance_window": [iso(inc["window"][0]), iso(inc["window"][1])] if inc["window"] else None,
                     "start_idx": inc["start"], "end_idx": inc["end"]})
    gb = [b / 1e9 for b in res["net_bytes"]]
    d2 = cfg.day2_start
    unpl = sorted([i for i in incs if i["classification"] == "Unplanned"], key=lambda x: -x["duration_min"])
    down_end = sum(1 for r in matrix if r[-1] in "236")
    notes = [f"{len(unpl)} unplanned and {len(incs) - len(unpl)} planned site incidents in the feed."]
    for i in unpl[:5]:
        notes.append(f"Unplanned: {i['site_id']} {i['start']} -> {i['end']} ({i['duration_min']} min, cells {', '.join(i['cells'])}).")
    notes.append(f"Network carried {sum(gb):.2f} GB (Day 1 {sum(gb[:d2]):.2f} GB, Day 2 {sum(gb[d2:]):.2f} GB).")
    notes.append(f"{down_end} cell(s) were still down in the last interval." if down_end else "No cell was down in the last interval.")
    if sleepers:
        notes.append("Sleeping-cell suspects: " + ", ".join(s["cell_id"] for s in sleepers) + ".")
    return {
        "meta": {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "t0": iso(cfg.t0),
                 "interval_sec": cfg.interval_sec, "n_intervals": n, "day2_start": d2, "legend": LEGEND},
        "cells": [{"cell_id": c, **{k: cell_meta(refs, c)[k] for k in ("site_id", "vendor", "status")}} for c in order],
        "matrix": matrix, "incidents": incs,
        "traffic": {"per_interval_gb": gb, "total_gb": sum(gb)},
        "sleeping": sleepers, "handoff_notes": notes,
    }


def write_ui_state(ui, art_dir):
    os.makedirs(art_dir, exist_ok=True)
    with open(os.path.join(art_dir, "ui_state.json"), "w") as f:
        json.dump(ui, f)


def write_discrepancies(path, lines):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write("## Data vs. data-dictionary discrepancies (paste into README)\n\n")
        f.writelines(f"- {l}\n" for l in lines)
