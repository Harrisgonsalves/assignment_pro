# Shift Handoff Pipeline + Console

```
pip install -r requirements.txt
python evaluate_answers.py --data-dir C:\assignment_pro\data --prb-dict "ALPHA=percent,BRAVO=percent,CHARLIE=ratio"   # prints A1-A5, writes artifacts/
python evaluate_answers.py --replay-only --change-request cr.json                           # A6/A7 from checkpoint in 
streamlit run app.py                                                                                 # (reads artifacts/ui_state.json only)
```
`data/` must hold `kpi_5min.csv`, `cells.csv` (cell_id, site_id, vendor, status, decommissioned_at), `maintenance.csv` (site_id, start, end; IST).


## Design
Stream -> site-hash-partitioned workers (R1 dedup + R2 lag audit) -> per-cell sort -R6 -> R7 -> sleeping> R3 -> R4/R5/ cells.
A1-A7 go to stdout only; the UI export contains no A-keys and `app.py` strips any that appear.
Change requests (JSON): `rules`, `maintenance_add/remove`, `decommission/recommission`, `exclude_cells/sites`, `window`, `patch_rows_csv`; the clean readings are checkpointed, so only R3-R7 re-run.

## Assumptions to confirm against the real data
- Maintenance times are IST (naive -> minus 5:30); `decommissioned_at` and KPI `ts` are UTC.
- R6 "fully inside": first and last down-interval timestamps inside one window, inclusive (`planned_use_interval_end` makes it stricter).
- R5 overlap: touching-but-not-overlapping outages stay separate (`merge_adjacent` flips it). A missing row breaks a down streak.
- R2: late rows are kept (spec says they can arrive up to 2 h late); violations are logged only if an arrival column exists.
- R7 scale is inferred per vendor from the data (max <= 1.0 => x100).
- Sleeping cell: Day 2 run of >= 12 intervals (1 h), avail >= 270 s, traffic <= 2% of the cell's Day-1 mean, while the same Day-1 slots were >= 50% of its mean and mostly non-zero. Tunable in `RuleConfig`.

## Data vs dictionary discrepancies these are generate via scripts in function present in pipline/export.py
- extra kpi columns ignored: ['rrc_conn', 'drop_calls', 'call_attempts']
- vendor ALPHA: prb_util observed range 0..99.5 over 131201 readings -> percent 0..100
- vendor BRAVO: prb_util observed range 0..99.5 over 87577 readings -> percent 0..100
- vendor CHARLIE: prb_util observed range 0..0.995 over 52874 readings -> ratio 0..1 (x100 applied)
- 90 counter restarts handled via R3
