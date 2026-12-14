"""Change-request hook. Accepts JSON (file path or inline) and returns (state, refs, cfg, notes) ready for evaluate().
Supported keys:
  rules: {RuleConfig field: value}                 e.g. {"min_down_run": 3, "prb_scale_override": {"BRAVO": 100}}
  maintenance_add: [{site_id,start,end[,tz_offset_min]}]   maintenance_remove: [{site_id[,start]}]
  decommission: {cell_id: ts}   recommission: [cell_id]    exclude_cells: [..]   exclude_sites: [..]
  window: {start: ts, end: ts}                      (input slice; counters restart from the slice's first reading)
  patch_rows_csv: path                              (late/corrected rows; go through R1 against existing ingest_seq)"""
import copy, csv, math
from .config import parse_ts, iso
from .streamer import resolve_columns, ingest_row, new_stats, to_sorted_state


def apply_change_request(state, refs, cfg, cr):
    cfg2 = cfg.with_overrides(cr.get("rules", {}))
    refs2 = copy.deepcopy(refs)
    notes = []
    if "window" in cr:
        w = cr["window"]
        if w.get("start"):
            cfg2.window_start_idx = max(0, math.ceil((parse_ts(w["start"]) - cfg2.t0) / cfg2.interval_sec))
        if w.get("end"):
            cfg2.window_end_idx = min(cfg2.n_intervals - 1, math.floor((parse_ts(w["end"]) - cfg2.t0) / cfg2.interval_sec))
        notes.append(f"window -> intervals {cfg2.window_start_idx}..{cfg2.window_end_idx}")
    for m in cr.get("maintenance_add", []):
        off = m.get("tz_offset_min", cfg2.maint_naive_offset_min)
        refs2["maintenance"].append({"site_id": m["site_id"], "start": parse_ts(m["start"], off), "end": parse_ts(m["end"], off)})
        notes.append(f"maintenance added for {m['site_id']}")
    for m in cr.get("maintenance_remove", []):
        off = m.get("tz_offset_min", cfg2.maint_naive_offset_min)
        st = parse_ts(m["start"], off) if m.get("start") else None
        before = len(refs2["maintenance"])
        refs2["maintenance"] = [x for x in refs2["maintenance"]
                                if not (x["site_id"] == m["site_id"] and (st is None or abs(x["start"] - st) < 1))]
        notes.append(f"maintenance removed for {m['site_id']}: {before - len(refs2['maintenance'])} window(s)")
    for cid, ts in cr.get("decommission", {}).items():
        refs2["cells"].setdefault(cid, {"site_id": cid.split("-")[0], "vendor": "UNKNOWN", "status": "", "decom": None})
        refs2["cells"][cid]["decom"] = parse_ts(ts, cfg2.decom_naive_offset_min)
    for cid in cr.get("recommission", []):
        if cid in refs2["cells"]:
            refs2["cells"][cid]["decom"] = None
    state2 = {c: list(r) for c, r in state.items()}
    drop = set(cr.get("exclude_cells", []))
    sites = set(cr.get("exclude_sites", []))
    for cid in list(state2):
        site = (refs2["cells"].get(cid) or {}).get("site_id", cid.split("-")[0])
        if cid in drop or site in sites:
            del state2[cid]
    if cr.get("patch_rows_csv"):
        cells = {c: {r[0]: r[1:] for r in rows} for c, rows in state2.items()}
        p = (cfg2.t0, cfg2.interval_sec, cfg2.n_intervals, cfg2.max_late_sec)
        st = new_stats()
        with open(cr["patch_rows_csv"], newline="", encoding="utf-8-sig") as f:
            rd = csv.reader(f)
            cm, _ = resolve_columns(next(rd))
            # patch rows without ingest_seq get a sequence above everything already seen
            base = max((r[1] for rows in state2.values() for r in rows), default=0) + 1
            for n, row in enumerate(rd, 1):
                ingest_row(cells, st, row, base + n, cm, p)
        state2 = to_sorted_state(cells)
        notes.append(f"patched {st['raw']} rows ({st['dups_dropped']} collided with existing readings)")
    return state2, refs2, cfg2, notes
