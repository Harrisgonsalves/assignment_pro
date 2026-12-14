"""Runs R3 -> R7 over the clean (R1-deduplicated) per-cell readings. Re-runnable for change requests."""
from .rules import (apply_r3_traffic, apply_r4_down_flags, cell_outages, apply_r5_site_incidents,
                    apply_r6_planned_filter, apply_r7_mean_prb)


def cell_meta(refs, cid):
    return refs["cells"].get(cid) or {"site_id": cid.split("-")[0], "vendor": "UNKNOWN", "status": "", "decom": None}


def evaluate(state, refs, cfg):
    n = cfg.n_intervals
    net = [0.0] * n
    series, outages, vstats = {}, {}, {}
    resets = n_clean = avail_bad = unknown_cells = 0
    for cid, rows in state.items():
        m = cell_meta(refs, cid)
        if cid not in refs["cells"]:
            unknown_cells += 1
        rows = [r for r in rows if cfg.window_start_idx <= r[0] <= cfg.window_end_idx]
        n_clean += len(rows)
        vol, rs = apply_r3_traffic(rows, cfg)
        resets += rs
        for i, v in vol.items():
            net[i] += v
        down = apply_r4_down_flags(rows, m["decom"], cfg)
        outs = cell_outages(down, cfg.min_down_run)
        if outs:
            outages[cid] = outs
        prb = {}
        for idx, _, a, _, p in rows:
            if a is not None and (a < 0 or a > cfg.interval_sec):
                avail_bad += 1
            if p is not None:
                prb[idx] = p
                st = vstats.setdefault(m["vendor"], [p, p, 0, 0.0])
                st[0], st[1] = min(st[0], p), max(st[1], p)
                st[2] += 1
                st[3] += p
        series[cid] = {"vol": vol, "avail": {r[0]: r[2] for r in rows if r[2] is not None},
                       "prb": prb, "down": set(down), "site": m["site_id"]}
    prb_mean, scales = apply_r7_mean_prb(vstats, cfg)
    for cid, s in series.items():
        sc = scales.get(cell_meta(refs, cid)["vendor"], 1.0)
        s["prb"] = {i: p * sc for i, p in s["prb"].items()}
    incidents = apply_r5_site_incidents(outages, lambda c: series[c]["site"], cfg)
    incidents = apply_r6_planned_filter(incidents, refs["maintenance"], cfg)
    total = sum(net)
    return {
        "net_bytes": net, "total_gb": total / 1e9, "n_clean": n_clean, "resets": resets,
        "incidents": incidents, "unplanned": sum(1 for i in incidents if not i["planned"]),
        "planned": sum(1 for i in incidents if i["planned"]),
        "prb_mean": prb_mean, "prb_vendor_stats": vstats, "prb_scales": scales,
        "series": series, "outages": outages,
        "quality": {"avail_out_of_range": avail_bad, "cells_not_in_reference": unknown_cells},
    }
