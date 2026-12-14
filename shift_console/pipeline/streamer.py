"""Streaming reader + site-partitioned worker pool. R1 (dedup) and R2 (lag audit) happen in the workers.
The CSV is read row by row; bounded queues give back-pressure, so memory depends on the number of
(cell, interval) keys (<= 480*576), never on file size."""
import csv, multiprocessing as mp, zlib
from .config import parse_ts

ALIASES = {
    "cell_id": ["cell_id", "cell", "cellid"],
    "ts": ["ts", "timestamp", "time", "interval_ts"],
    "ingest_seq": ["ingest_seq", "seq", "ingest_sequence"],
    "avail_sec": ["avail_sec", "availability_sec", "avail_seconds"],
    "dl_bytes_total": ["dl_bytes_total", "dl_bytes", "dl_bytes_counter"],
    "prb_util": ["prb_util", "prb", "prb_utilization", "prb_util_dl"],
    "arrival_ts": ["arrival_ts", "ingest_ts", "received_ts", "arrived_at", "ingest_time"],
}
REQUIRED = ["cell_id", "ts", "avail_sec", "dl_bytes_total", "prb_util"]


def resolve_columns(header):
    low = [h.strip().lower().lstrip("\ufeff") for h in header]
    cm, notes = {}, []
    for canon, al in ALIASES.items():
        cm[canon] = next((low.index(a) for a in al if a in low), None)
        if cm[canon] is None:
            (notes.append(f"column '{canon}' missing from kpi header {header}") if canon in REQUIRED + ["ingest_seq"]
             else None)
        elif low[cm[canon]] != canon:
            notes.append(f"column '{header[cm[canon]]}' mapped to '{canon}'")
    known = {i for i in cm.values() if i is not None}
    extra = [header[i] for i in range(len(header)) if i not in known]
    if extra:
        notes.append(f"extra kpi columns ignored: {extra}")
    missing = [c for c in ("cell_id", "ts") if cm[c] is None]
    if missing:
        raise SystemExit(f"kpi file lacks required columns {missing}; header={header}")
    return cm, notes


def _num(s):
    if s is None:
        return None
    s = s.strip()
    if not s or s.lower() in ("nan", "null", "none", "na", "n/a"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def new_stats():
    return {k: 0 for k in ("raw", "malformed", "bad_key", "off_grid", "out_of_range", "dups_dropped",
                           "late_over_limit", "negative_lag", "max_lag_sec")}


def ingest_row(cells, stats, row, rownum, cm, p):
    t0, isec, nint, max_late = p
    stats["raw"] += 1
    try:
        cid = row[cm["cell_id"]].strip()
        epoch = parse_ts(row[cm["ts"]])
    except IndexError:
        stats["malformed"] += 1
        return
    if not cid or epoch is None:
        stats["bad_key"] += 1
        return
    idx = int(round((epoch - t0) / isec))
    if abs((epoch - t0) - idx * isec) > 1:
        stats["off_grid"] += 1
    if idx < 0 or idx >= nint:
        stats["out_of_range"] += 1
        return

    def g(name):
        i = cm.get(name)
        return row[i] if i is not None and i < len(row) else None

    seq = _num(g("ingest_seq"))
    if seq is None:
        seq = float(rownum)
    arr = parse_ts(g("arrival_ts")) if g("arrival_ts") else None
    if arr is not None:                                   # R2 audit: rows are kept, violations are logged
        lag = arr - epoch
        if lag > max_late + 1:
            stats["late_over_limit"] += 1
        if lag < 0:
            stats["negative_lag"] += 1
        stats["max_lag_sec"] = max(stats["max_lag_sec"], lag)
    d = cells.setdefault(cid, {})
    cur = d.get(idx)
    if cur is not None:
        stats["dups_dropped"] += 1                        # R1
        if cur[0] > seq:
            return
    d[idx] = (seq, _num(g("avail_sec")), _num(g("dl_bytes_total")), _num(g("prb_util")))


def _worker(wid, in_q, out_q, cm, p):
    cells, stats = {}, new_stats()
    while True:
        batch = in_q.get()
        if batch is None:
            break
        for rownum, row in batch:
            ingest_row(cells, stats, row, rownum, cm, p)
    out_q.put((wid, cells, stats))


def to_sorted_state(cells):
    return {cid: [(idx,) + v for idx, v in sorted(d.items())] for cid, d in cells.items()}


def stream_clean_readings(path, cfg, site_map=None, workers=4, batch_rows=4000):
    site_map = site_map or {}
    p = (cfg.t0, cfg.interval_sec, cfg.n_intervals, cfg.max_late_sec)
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.reader(f)
        header = next(rd)
        cm, notes = resolve_columns(header)
        ci = cm["cell_id"]
        merged, tot = {}, new_stats()
        if workers <= 1:
            for n, row in enumerate(rd, 1):
                ingest_row(merged, tot, row, n, cm, p)
        else:
            ctx = mp.get_context()
            in_qs = [ctx.Queue(maxsize=4) for _ in range(workers)]
            out_q = ctx.Queue()
            procs = [ctx.Process(target=_worker, args=(w, in_qs[w], out_q, cm, p), daemon=True) for w in range(workers)]
            for pr in procs:
                pr.start()
            bufs = [[] for _ in range(workers)]
            for n, row in enumerate(rd, 1):
                try:
                    cid = row[ci].strip()
                except IndexError:
                    cid = ""
                site = site_map.get(cid) or cid.split("-")[0]
                w = zlib.crc32(site.encode()) % workers          # all cells of a site -> same worker
                bufs[w].append((n, row))
                if len(bufs[w]) >= batch_rows:
                    in_qs[w].put(bufs[w])
                    bufs[w] = []
            for w in range(workers):
                if bufs[w]:
                    in_qs[w].put(bufs[w])
                in_qs[w].put(None)
            for _ in range(workers):
                _, cells, st = out_q.get()
                merged.update(cells)                              # disjoint cell sets
                for k, v in st.items():
                    tot[k] = max(tot[k], v) if k == "max_lag_sec" else tot[k] + v
            for pr in procs:
                pr.join()
    return to_sorted_state(merged), tot, cm, notes
