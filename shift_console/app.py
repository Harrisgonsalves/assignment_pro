"""Dark-theme shift handoff console. Reads artifacts/ui_state.json only; A1-A7 are never loaded."""
import json, os, re
import numpy as np, pandas as pd, plotly.graph_objects as go, streamlit as st

st.set_page_config(page_title="Shift Handoff Console", page_icon="📡", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.2rem}
.kpi{background:#161b22;border:1px solid #2a313c;border-radius:10px;padding:14px 16px}
.kpi .l{color:#8b949e;font-size:.78rem;text-transform:uppercase;letter-spacing:.06em}
.kpi .v{font-size:1.9rem;font-weight:650;color:#e6edf3}
.card{background:#161b22;border-left:4px solid #f5a623;border-radius:8px;padding:12px 16px;margin-bottom:10px}
</style>""", unsafe_allow_html=True)

COLORS = {0: "#2a2f3a", 1: "#1f6f43", 2: "#e5484d", 3: "#3b82f6", 4: "#f5a623", 5: "#6b7280", 6: "#a855f7"}


@st.cache_data
def load_ui_artifacts(path, mtime):
    d = json.load(open(path))
    return {k: v for k, v in d.items() if not re.fullmatch(r"A[1-7]", k, re.I)}   # grading keys never reach the UI


art = st.sidebar.text_input("Artifacts folder", os.environ.get("ARTIFACTS_DIR", "artifacts"))
p = os.path.join(art, "ui_state.json")
if not os.path.exists(p):
    st.error(f"{p} not found. Run `python evaluate_answers.py` first.")
    st.stop()
ui = load_ui_artifacts(p, os.path.getmtime(p))
meta, cells, matrix = ui["meta"], pd.DataFrame(ui["cells"]), ui["matrix"]
inc = pd.DataFrame(ui["incidents"])
n, isec = meta["n_intervals"], meta["interval_sec"]
times = pd.date_range(meta["t0"], periods=n, freq=f"{isec}s")

st.title("📡 Shift Handoff Console")
st.caption(f"Feed {times[0]:%Y-%m-%d %H:%M} → {times[-1] + pd.Timedelta(seconds=isec):%Y-%m-%d %H:%M} UTC · {len(cells)} cells · {cells.site_id.nunique()} sites")
unpl = int((inc.classification == "Unplanned").sum()) if len(inc) else 0
plan = int((inc.classification == "Planned").sum()) if len(inc) else 0
down_now = sum(1 for r in matrix if r[-1] in "236")
k = st.columns(5)
for col, (l, v) in zip(k, [("Total traffic", f"{ui['traffic']['total_gb']:.2f} GB"), ("Unplanned incidents", unpl),
                           ("Planned incidents", plan), ("Cells down at end", down_now), ("Sleeping suspects", len(ui["sleeping"]))]):
    col.markdown(f"<div class='kpi'><div class='l'>{l}</div><div class='v'>{v}</div></div>", unsafe_allow_html=True)

t1, t2, t3, t4, t5 = st.tabs(["Handoff notes", "Incidents", "Cell × time map", "Traffic", "Sleeping cells"])

with t1:
    for line in ui["handoff_notes"]:
        st.markdown(f"- {line}")

with t2:
    if inc.empty:
        st.success("No incidents.")
    else:
        c1, c2 = st.columns(2)
        cls = c1.multiselect("Classification", ["Unplanned", "Planned"], ["Unplanned", "Planned"])
        site = c2.text_input("Site contains")
        v = inc[inc.classification.isin(cls)]
        if site:
            v = v[v.site_id.str.contains(site, case=False)]
        v = v.assign(cells=v.cells.apply(", ".join), maintenance_window=v.maintenance_window.apply(lambda x: " → ".join(x) if x else ""))
        st.dataframe(v.drop(columns=["start_idx", "end_idx"]), use_container_width=True, hide_index=True)

with t3:
    c1, c2, c3 = st.columns(3)
    vend = c1.multiselect("Vendor", sorted(cells.vendor.unique()), sorted(cells.vendor.unique()))
    sf = c2.text_input("Site / cell contains")
    only = c3.checkbox("Only cells with any non-normal state", True)
    keep = cells.vendor.isin(vend)
    if sf:
        keep &= cells.cell_id.str.contains(sf, case=False) | cells.site_id.str.contains(sf, case=False)
    idx = [i for i in np.flatnonzero(keep.values) if not only or any(ch not in "1" for ch in matrix[i])]
    if not idx:
        st.info("Nothing matches.")
    else:
        z = np.array([[int(ch) for ch in matrix[i]] for i in idx], dtype=np.int8)
        cs = []
        for c in range(7):
            cs += [[c / 7, COLORS[c]], [(c + 1) / 7, COLORS[c]]]
        fig = go.Figure(go.Heatmap(z=z, x=times, y=cells.cell_id.values[idx], zmin=-0.5, zmax=6.5, colorscale=cs,
                                   showscale=False, hovertemplate="%{y}<br>%{x|%m-%d %H:%M}<br>state %{z}<extra></extra>"))
        fig.update_layout(height=min(900, 140 + 14 * len(idx)), template="plotly_dark", margin=dict(l=0, r=0, t=10, b=0),
                          paper_bgcolor="#0e1117", plot_bgcolor="#0e1117", yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig, use_container_width=True)
        st.markdown(" ".join(f"<span style='color:{COLORS[int(c)]}'>■</span> {t}" for c, t in meta["legend"].items()), unsafe_allow_html=True)

with t4:
    gb = pd.Series(ui["traffic"]["per_interval_gb"], index=times, name="GB per 5 min")
    st.line_chart(gb)
    hourly = gb.resample("1h").sum().rename("GB per hour")
    st.bar_chart(hourly)
    d2 = meta["day2_start"]
    st.write(f"Day 1: **{gb.iloc[:d2].sum():.2f} GB** · Day 2: **{gb.iloc[d2:].sum():.2f} GB**")

with t5:
    if not ui["sleeping"]:
        st.success("No sleeping-cell suspects.")
    for s in ui["sleeping"]:
        prb = "" if s["prb_mean_pct"] is None else f" and PRB {s['prb_mean_pct']:.1f}%"
        st.markdown(f"<div class='card'><b>{s['cell_id']}</b> · site {s['site_id']} · {s['vendor']}<br>"
                    f"Zero-traffic run {s['start']} → {s['end']} ({s['zero_intervals']} intervals) while avail ≈ {s['avail_mean_sec']:.0f}s/300s{prb}.<br>"
                    f"Same hours on Day 1 averaged {s['day1_same_hours_mean_bytes']/1e6:.2f} MB/5min; Day 2 run averaged {s['day2_mean_bytes']/1e6:.3f} MB/5min "
                    f"({s['traffic_ratio']*100:.1f}% of baseline).</div>", unsafe_allow_html=True)
        slots = times[:meta["day2_start"]].strftime("%H:%M")
        df = pd.DataFrame({"Day 1": s["profile"]["day1"], "Day 2": s["profile"]["day2"]}, index=slots).astype(float) / 1e6
        st.line_chart(df, height=200)
