"""Rule parameters + time helpers. Everything a change request may touch lives in RuleConfig."""
import datetime as dt
from dataclasses import dataclass, field, fields

UTC = dt.timezone.utc
T0_EPOCH = dt.datetime(2026, 12, 7, tzinfo=UTC).timestamp()


def parse_ts(s, naive_offset_min=0):
    """ISO string / epoch seconds / epoch ms -> UTC epoch seconds.
    Naive strings are interpreted as local time at UTC+naive_offset_min (0 for KPI ts, 330 for IST)."""
    if s is None:
        return None
    s = s.strip()
    if not s:
        return None
    try:
        v = float(s)
        return v / 1000.0 if v > 1e11 else v
    except ValueError:
        pass
    s2 = s.replace("Z", "+00:00").replace(" UTC", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s2)
    except ValueError:
        return None
    if d.tzinfo is None:
        return d.replace(tzinfo=UTC).timestamp() - naive_offset_min * 60
    return d.timestamp()


def iso(epoch):
    return dt.datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class RuleConfig:
    t0: float = T0_EPOCH
    interval_sec: int = 300
    n_intervals: int = 576
    day2_start: int = 288
    max_late_sec: int = 7200                 # R2
    counter_reset_mode: str = "current"      # R3: 'current' (spec) | 'zero'
    min_down_run: int = 2                    # R5
    merge_adjacent: bool = False             # R5: adjacent (touching) outages merge too?
    planned_use_interval_end: bool = False   # R6: also require last down interval's END inside window
    prb_scale_override: dict = field(default_factory=dict)  # R7: {"VENDOR": factor}
    window_start_idx: int = 0                # input slice (change requests)
    window_end_idx: int = 575
    maint_naive_offset_min: int = 330        # maintenance file is IST
    decom_naive_offset_min: int = 0
    # sleeping-cell detector
    sleep_min_run: int = 12
    sleep_avail_min: float = 270.0
    sleep_zero_frac: float = 0.02
    sleep_gap_tol: int = 1
    sleep_min_baseline_frac: float = 0.5
    sleep_max_baseline_zero_frac: float = 0.2

    def with_overrides(self, d):
        names = {f.name for f in fields(self)}
        bad = [k for k in d if k not in names]
        if bad:
            raise ValueError(f"unknown RuleConfig fields in change request: {bad}")
        new = RuleConfig(**{f.name: getattr(self, f.name) for f in fields(self)})
        for k, v in d.items():
            setattr(new, k, v)
        return new
