"""Reference tables: cells.csv (site, vendor, status, decommissioned_at) and maintenance.csv (IST windows)."""
import csv, os
from .config import parse_ts


def _col(header, *needles, exact=()):
    low = [h.strip().lower() for h in header]
    for e in exact:
        if e in low:
            return low.index(e)
    for n in needles:
        for i, h in enumerate(low):
            if n in h:
                return i
    return None


def load_reference(cells_path, maint_path, cfg):
    cells, maint, notes = {}, [], []
    if cells_path and os.path.exists(cells_path):
        with open(cells_path, newline="", encoding="utf-8-sig") as f:
            rd = csv.reader(f)
            h = next(rd)
            ci = _col(h, exact=("cell_id", "cell"))
            si = _col(h, "site")
            vi = _col(h, "vendor")
            ti = _col(h, "status")
            di = _col(h, "decom")
            for r in rd:
                if not r or ci is None:
                    continue
                cid = r[ci].strip()
                site = r[si].strip() if si is not None else cid.split("-")[0]
                status = r[ti].strip().lower() if ti is not None else ""
                dec = parse_ts(r[di], cfg.decom_naive_offset_min) if di is not None and di < len(r) else None
                if dec is None and "decom" in status:
                    dec = float("-inf")
                    notes.append(f"cell {cid}: status '{status}' but no decommissioned_at; treated as silent for the whole feed")
                cells[cid] = {"site_id": site, "vendor": (r[vi].strip().upper() if vi is not None else "UNKNOWN"),
                              "status": status, "decom": dec}
    else:
        notes.append("cells.csv not found: site derived from cell_id.split('-')[0], vendor UNKNOWN")
    if maint_path and os.path.exists(maint_path):
        with open(maint_path, newline="", encoding="utf-8-sig") as f:
            rd = csv.reader(f)
            h = next(rd)
            si = _col(h, "site")
            a = _col(h, "start", "from", "begin")
            b = _col(h, "end", "to", "until")
            for r in rd:
                if not r:
                    continue
                s = parse_ts(r[a], cfg.maint_naive_offset_min)
                e = parse_ts(r[b], cfg.maint_naive_offset_min)
                if s is None or e is None:
                    notes.append(f"maintenance row unparsable: {r}")
                    continue
                maint.append({"site_id": r[si].strip() if si is not None else "*", "start": s, "end": e})
    else:
        notes.append("maintenance.csv not found: every incident will be unplanned")
    return {"cells": cells, "maintenance": maint}, notes
