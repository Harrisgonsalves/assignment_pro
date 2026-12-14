DGP1.eyJ2IjoxLCJyIjoiMjMyMDYwIiwibiI6IkhhcnJpcyBDaGFybGVzIEdvbnNhbHZlcyIsInMiOjE3OTcyMjcwMDQ3MDcsImEiOnsiYTEiOiIyNzI5NjYiLCJhMiI6IjY3NjkwLjM4IiwiYTMiOiIyNSIsImE0IjoiNDIuMDEiLCJhNSI6Ik1IMjMwMi0yLE1IMjYyOS0yLE1IMzM5Mi0zLE1INTEyMy0xLE1INTI0My0xLE1INjk0Ni0yIiwiYTYiOiI2NzY5My40MyIsImE3IjoiMjIifSwidCI6eyJhMSI6WzMyNjA1MDcsMzI2MDUwN10sImEyIjpbMzI3OTI3NiwzMjc5Mjc2XSwiYTMiOlszMzAyMDk3LDMzMDIyNzNdLCJhNCI6WzMzMzQ3OTMsMzMzNDc5M10sImE1IjpbMzM2NTQ5MSwzMzY1NDkxXSwiYTYiOls1MDQ5NzYwLDUwNDk3NjBdLCJhNyI6WzUwNjUyNjcsNTA2NTQxOV19LCJjciI6NDMzNDE1NSwiZyI6NzgwNjc0N30.hy6kg8

# Shift Handoff Pipeline + Console

```
pip install -r requirements.txt
python evaluate_answers.py --data-dir data --prb-dict "ALPHA=percent,BRAVO=percent,CHARLIE=ratio"   # prints A1-A5, writes artifacts/        make sure to change the data dir in the data word mention above
python evaluate_answers.py --replay-only --change-request cr.json                           # A6/A7 from checkpoint in
before running the change-request command change the dir of the csv file that handels the path of the new kpi file in cr.json 
streamlit run app.py                                                                      # (reads artifacts/ui_state.json only)
```
`data/` must hold `kpi_5min.csv`, `cells.csv` (cell_id, site_id, vendor, status, decommissioned_at), `maintenance.csv` (site_id, start, end; IST).


## Design
Stream -> site-hash-partitioned workers (R1 dedup + R2 lag audit) -> per-cell sort -R6 -> R7 -> sleeping> R3 -> R4/R5/ cells.
A1-A7 go to stdout only; the UI export contains no A-keys and `app.py` strips any that appear.
Change requests (JSON): `rules`, `maintenance_add/remove`, `decommission/recommission`, `exclude_cells/sites`, `window`, `patch_rows_csv`; the clean readings are checkpointed, so only R3-R7 re-run.

## LLm used
Used Google Gemini to define an outline for the project and the components that need to be deginsed
used claude ai for the actual develovement of the project based on the outline designed by gemini 
TechStack:
Python for backend
plotly for various plots
streamlit for the frontend



## Data vs dictionary discrepancies these are generate via scripts in function present in pipline/export.py
- extra kpi columns ignored: ['rrc_conn', 'drop_calls', 'call_attempts']
- vendor ALPHA: prb_util observed range 0..99.5 over 131201 readings -> percent 0..100
- vendor BRAVO: prb_util observed range 0..99.5 over 87577 readings -> percent 0..100
- vendor CHARLIE: prb_util observed range 0..0.995 over 52874 readings -> ratio 0..1 (x100 applied)
- 90 counter restarts handled via R3
