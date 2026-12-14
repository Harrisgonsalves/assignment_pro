"""R3-R7 as pure functions. `rows` = per-cell list of (idx, ingest_seq, avail_sec, dl_bytes_total, prb_util), sorted by idx."""


def apply_r3_traffic(rows, cfg):
    """Running counter -> per-interval bytes. First reading = 0; reading < previous => restart, volume = reading."""
    vol, prev, resets = {}, None, 0
    for idx, _, _, dl, _ in rows:
        if dl is None:
            continue
        if prev is None:
            v = 0.0
        elif dl >= prev:
            v = dl - prev
        else:
            v = dl if cfg.counter_reset_mode == "current" else 0.0
            resets += 1
        vol[idx] = v
        prev = dl
    return vol, resets


def apply_r4_down_flags(rows, decom_epoch, cfg):
    """Down only when avail_sec == 0. Missing rows are not down; silence after decommissioning is not a fault."""
    out = []
    for idx, _, avail, _, _ in rows:
        if avail is None or avail != 0:
            continue
        if decom_epoch is not None and cfg.t0 + idx * cfg.interval_sec >= decom_epoch:
            continue
        out.append(idx)
    return out


def cell_outages(down, min_run):
    outs, i, n = [], 0, len(down)
    while i < n:
        j = i
        while j + 1 < n and down[j + 1] == down[j] + 1:
            j += 1
        if j - i + 1 >= min_run:
            outs.append((down[i], down[j]))
        i = j + 1
    return outs


def apply_r5_site_incidents(outages_by_cell, site_of, cfg):
    by_site = {}
    for cid, outs in outages_by_cell.items():
        for s, e in outs:
            by_site.setdefault(site_of(cid), []).append((s, e, cid))
    gap = 1 if cfg.merge_adjacent else 0
    incidents = []
    for site, lst in by_site.items():
        lst.sort()
        cur = None
        for s, e, c in lst:
            if cur is not None and s <= cur["end"] + gap:
                cur["end"] = max(cur["end"], e)
                cur["cells"].add(c)
                cur["outages"].append((c, s, e))
            else:
                if cur is not None:
                    incidents.append(cur)
                cur = {"site_id": site, "start": s, "end": e, "cells": {c}, "outages": [(c, s, e)]}
        if cur is not None:
            incidents.append(cur)
    for inc in incidents:
        inc["cells"] = sorted(inc["cells"])
    incidents.sort(key=lambda x: (x["start"], x["site_id"]))
    return incidents


def apply_r6_planned_filter(incidents, maintenance, cfg):
    by_site = {}
    for m in maintenance:
        by_site.setdefault(m["site_id"], []).append((m["start"], m["end"]))
    for inc in incidents:
        ts = cfg.t0 + inc["start"] * cfg.interval_sec
        te = cfg.t0 + inc["end"] * cfg.interval_sec + (cfg.interval_sec if cfg.planned_use_interval_end else 0)
        inc["window"] = None
        for ws, we in by_site.get(inc["site_id"], []) + by_site.get("*", []):
            if ws <= ts and te <= we:          # fully inside ONE window for that site
                inc["window"] = (ws, we)
                break
        inc["planned"] = inc["window"] is not None
    return incidents


def apply_r7_mean_prb(vendor_stats, cfg):
    """vendor_stats: {vendor: [min, max, count, sum]} of RAW values. Scale is inferred from the data
    (max <= 1.0 => 0..1 ratio => x100) unless overridden. Empty values were never counted."""
    scales, tot, n = {}, 0.0, 0
    for v, (mn, mx, cnt, sm) in vendor_stats.items():
        sc = cfg.prb_scale_override.get(v)
        if sc is None:
            sc = 100.0 if mx <= 1.0 else 1.0
        scales[v] = sc
        tot += sm * sc
        n += cnt
    return (tot / n if n else float("nan")), scales
