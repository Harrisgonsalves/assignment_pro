#!/usr/bin/env python3
"""Sequential R1 -> R7 evaluation. Prints A1..A7 to stdout ONLY (never into the Streamlit artifacts).

  python evaluate_answers.py --data-dir data                       # A1-A5 (+ UI artifacts, discrepancy log)
  python evaluate_answers.py --data-dir data --change-request cr.json   # also A6, A7
  python evaluate_answers.py --replay-only --change-request cr.json     # A6, A7 from the checkpoint (seconds)
"""
import argparse, json, os, pickle, sys, time
from pipeline.config import RuleConfig
from pipeline.reference import load_reference
from pipeline.streamer import stream_clean_readings
from pipeline.engine import evaluate
from pipeline.sleeping_cells import detect_sleeping_cells
from pipeline.change_request import apply_change_request
from pipeline.export import build_ui_state, write_ui_state, write_discrepancies


def log(msg, t0):
    print(f"[{time.time() - t0:6.1f}s] {msg}", file=sys.stderr, flush=True)


def load_cr(arg):
    return json.load(open(arg)) if os.path.exists(arg) else json.loads(arg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--kpi")
    ap.add_argument("--cells")
    ap.add_argument("--maintenance")
    ap.add_argument("--artifacts", default="artifacts")
    ap.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 2) - 1))
    ap.add_argument("--change-request")
    ap.add_argument("--replay-only", action="store_true")
    ap.add_argument("--prb-dict", default="", help="what the data dictionary claims, e.g. ALPHA=percent,BRAVO=percent,CHARLIE=ratio")
    ap.add_argument("--ui-after-change", action="store_true", help="overwrite ui_state.json with the post-change result")
    a = ap.parse_args()
    T = time.time()
    ckpt = os.path.join(a.artifacts, "checkpoint.pkl")
    disc = []

    if a.replay_only:
        with open(ckpt, "rb") as f:
            state, refs, cfg = pickle.load(f)
    else:
        kpi = a.kpi or os.path.join(a.data_dir, "kpi_5min.csv")
        cells = a.cells or os.path.join(a.data_dir, "cells.csv")
        maint = a.maintenance or os.path.join(a.data_dir, "maintenance.csv")
        cfg = RuleConfig()
        refs, rnotes = load_reference(cells, maint, cfg)
        disc += rnotes
        site_map = {c: m["site_id"] for c, m in refs["cells"].items()}
        state, st, cm, snotes = stream_clean_readings(kpi, cfg, site_map, a.workers)
        disc += snotes
        # R1 -> A1
        print(f"A1: {sum(len(v) for v in state.values())}", flush=True)
        log(f"R1 done ({st['raw']} raw rows, {st['dups_dropped']} duplicates dropped)", T)
        for k in ("malformed", "bad_key", "out_of_range", "off_grid", "late_over_limit", "negative_lag"):
            if st[k]:
                disc.append(f"{st[k]} rows flagged '{k}' while streaming")
        if st["max_lag_sec"]:
            disc.append(f"max observed arrival lag {st['max_lag_sec']/3600:.2f} h (R2 limit 2 h)")
        os.makedirs(a.artifacts, exist_ok=True)
        with open(ckpt, "wb") as f:
            pickle.dump((state, refs, cfg), f)

    def baseline_or_replay(state, refs, cfg):
        return evaluate(state, refs, cfg)

    if not a.replay_only:
        res = baseline_or_replay(state, refs, cfg)
        print(f"A2: {res['total_gb']:.2f}")
        print(f"A3: {res['unplanned']}")
        print(f"A4: {res['prb_mean']:.2f}")
        sleepers = detect_sleeping_cells(res["series"], refs, cfg)
        print("A5: " + ",".join(sorted(s["cell_id"] for s in sleepers)), flush=True)
        # discrepancy log
        claimed = dict(x.split("=") for x in a.prb_dict.split(",") if "=" in x)
        for v, (mn, mx, cnt, sm) in sorted(res["prb_vendor_stats"].items()):
            kind = "ratio 0..1 (x100 applied)" if res["prb_scales"][v] == 100 else "percent 0..100"
            line = f"vendor {v}: prb_util observed range {mn:.4g}..{mx:.4g} over {cnt} readings -> {kind}"
            if v in claimed:
                inferred = "ratio" if res["prb_scales"][v] == 100 else "percent"
                if claimed[v].strip().lower() != inferred:
                    line += f"  **MISMATCH: dictionary says {claimed[v]}**"
            disc.append(line)
        disc.append(f"{res['resets']} counter restarts handled via R3")
        if res["quality"]["avail_out_of_range"]:
            disc.append(f"{res['quality']['avail_out_of_range']} avail_sec values outside 0..{cfg.interval_sec}")
        if res["quality"]["cells_not_in_reference"]:
            disc.append(f"{res['quality']['cells_not_in_reference']} cells in KPI feed absent from cells.csv")
        write_discrepancies(os.path.join(a.artifacts, "DISCREPANCIES.md"), disc)
        write_ui_state(build_ui_state(res, sleepers, refs, cfg, state), a.artifacts)
        log("baseline complete; UI artifacts written", T)

    if a.change_request:
        cr = load_cr(a.change_request)
        state2, refs2, cfg2, notes = apply_change_request(state, refs, cfg, cr)
        for n in notes:
            log("change request: " + n, T)
        res2 = evaluate(state2, refs2, cfg2)
        print(f"A6: {res2['total_gb']:.2f}")
        print(f"A7: {res2['unplanned']}", flush=True)
        if a.ui_after_change:
            sl2 = detect_sleeping_cells(res2["series"], refs2, cfg2)
            write_ui_state(build_ui_state(res2, sl2, refs2, cfg2, state2), a.artifacts)
        log("change request replay complete", T)


if __name__ == "__main__":
    main()
