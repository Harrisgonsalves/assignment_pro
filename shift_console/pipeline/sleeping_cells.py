"""Sleeping cells: healthy availability, ~zero traffic on Day 2 during hours where the SAME cell
carried normal traffic on Day 1. Cells that are routinely quiet in those hours are excluded."""
from .config import iso
from .engine import cell_meta


def detect_sleeping_cells(series, refs, cfg):
    d2 = cfg.day2_start
    out = []
    for cid, s in series.items():
        m = cell_meta(refs, cid)
        vol, avail, prb = s["vol"], s["avail"], s["prb"]
        d1 = [v for i, v in vol.items() if i < d2]
        if len(d1) < d2 * 0.5:
            continue
        d1m = sum(d1) / len(d1)
        if d1m <= 0:
            continue
        zthr = cfg.sleep_zero_frac * d1m
        runs, run = [], None
        for i in range(d2, cfg.n_intervals):
            if m["decom"] is not None and cfg.t0 + i * cfg.interval_sec >= m["decom"]:
                break
            if i not in vol:
                continue                                   # missing row: neither healthy nor down
            a = avail.get(i)
            if a is not None and a >= cfg.sleep_avail_min and vol[i] <= zthr:
                if run and i - run["last"] <= cfg.sleep_gap_tol + 1:
                    run["last"] = i
                    run["n"] += 1
                else:
                    if run:
                        runs.append(run)
                    run = {"first": i, "last": i, "n": 1}
            elif run:
                runs.append(run)
                run = None
        if run:
            runs.append(run)
        best = None
        for r in runs:
            if r["n"] < cfg.sleep_min_run:
                continue
            span = range(r["first"], r["last"] + 1)
            base = [vol[j - d2] for j in span if (j - d2) in vol]
            if len(base) < 0.5 * len(span):
                continue
            bm = sum(base) / len(base)
            bz = sum(1 for x in base if x <= zthr) / len(base)
            if bm < cfg.sleep_min_baseline_frac * d1m or bz > cfg.sleep_max_baseline_zero_frac:
                continue                                   # routinely quiet at this time of day
            if best is None or r["n"] > best[0]["n"]:
                best = (r, bm, bz)
        if not best:
            continue
        r, bm, bz = best
        span = range(r["first"], r["last"] + 1)
        cur = [vol[j] for j in span if j in vol]
        av = [avail[j] for j in span if j in avail]
        pr = [prb[j] for j in span if j in prb]
        out.append({
            "cell_id": cid, "site_id": m["site_id"], "vendor": m["vendor"],
            "start": iso(cfg.t0 + r["first"] * cfg.interval_sec), "end": iso(cfg.t0 + r["last"] * cfg.interval_sec),
            "first_idx": r["first"], "last_idx": r["last"], "zero_intervals": r["n"],
            "day2_mean_bytes": sum(cur) / len(cur), "day1_same_hours_mean_bytes": bm,
            "day1_cell_mean_bytes": d1m, "traffic_ratio": (sum(cur) / len(cur)) / bm if bm else 0.0,
            "day1_zero_fraction": bz,
            "avail_mean_sec": sum(av) / len(av) if av else None,
            "prb_mean_pct": sum(pr) / len(pr) if pr else None,
            "score": r["n"] * bm,
            "profile": {"day1": [vol.get(i) for i in range(d2)], "day2": [vol.get(i) for i in range(d2, cfg.n_intervals)]},
        })
    out.sort(key=lambda x: -x["score"])
    return out
