"""Filter the harmonized windows by subject / record / BP and look at their waves.

    from ppg_bp_database import explore
    idx = explore.window_index("default")                  # one row per window, all filterable columns
    sel = explore.select(idx, sex="male", age=(20, 25))    # tuple = range, list = one of, scalar = equal
    explore.summary(sel)
    explore.plot_grid(sel, "default", n=12)                # random example windows, one per subject

    ex = explore.Explorer("default")                       # the same as a widget panel (needs ipywidgets)
    ex                                                     # display it; ex.selection = the current selection
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ppg_bp_database.access import (_harmonized, load_harmonized_records, load_harmonized_subjects, load_window_bp,
                                    load_window_waves, load_windows)
from ppg_bp_database.utils import HARMONIZED_DIR

RECORD_COLUMNS = ["dataset", "subject_id", "condition", "synthetic"]
SUBJECT_COLUMNS = ["age", "sex", "height_cm", "weight_kg"]


@lru_cache(maxsize=4)
def _window_index(config: str, harmonized_dir: Path) -> pd.DataFrame:
    windows = load_windows(config, harmonized_dir=harmonized_dir)
    records = load_harmonized_records(config, harmonized_dir=harmonized_dir).set_index("record_id")
    subjects = load_harmonized_subjects(config, harmonized_dir=harmonized_dir).set_index(["subject_id", "dataset"])
    idx = windows.join(records[RECORD_COLUMNS], on="record_id")
    idx = idx.join(subjects[SUBJECT_COLUMNS], on=["subject_id", "dataset"])

    # BP per window: median of the calculated beats, else median of the values given by the dataset
    bp = load_window_bp(config, harmonized_dir=harmonized_dir)
    calculated = bp["source"] == "calculated"
    agg = dict(sbp=("sbp", "median"), dbp=("dbp", "median"), bp_method=("method", "first"))
    beats = bp[calculated].groupby("window_id", observed=True).agg(n_beats=("sbp", "size"), **agg)
    given = bp[~calculated].groupby("window_id", observed=True).agg(**agg)
    summary = beats.combine_first(given)
    summary["n_beats"] = summary["n_beats"].fillna(0).astype(int)
    idx = idx.join(summary[["sbp", "dbp", "n_beats", "bp_method"]], on="window_id")
    idx["n_beats"] = idx["n_beats"].fillna(0).astype(int)

    first = ["window_id", "dataset", "subject_id", "condition", "synthetic", "age", "sex", "has_abp", "sbp", "dbp",
             "n_beats", "bp_method"]
    return idx[first + [c for c in idx.columns if c not in first]]


def window_index(config: str = "default", harmonized_dir: Path = HARMONIZED_DIR) -> pd.DataFrame:
    """One row per window with its record, subject and BP summary (sbp/dbp = median over the window's beats, or the
    dataset's value if it has no beats; n_beats = calculated beats). Cached per session; returns a copy."""
    return _window_index(config, Path(harmonized_dir)).copy()


def select(idx: pd.DataFrame, id_contains: str | None = None, **filters) -> pd.DataFrame:
    """Rows of idx matching every filter. Per column: (lo, hi) = inclusive range, either end None = open (rows with
    NaN are dropped); list = one of these values; anything else = equal. None as value = no filter.
        select(idx, dataset=["pttppg", "ppgbp"], sex="male", age=(20, 25), sbp=(None, 120), synthetic=False)
    id_contains: part of the window_id, case ignored (e.g. "p040084" = all windows of that subject, "_walk_")."""
    mask = pd.Series(True, index=idx.index)
    if id_contains:
        mask &= idx["window_id"].str.contains(id_contains.strip(), case=False, regex=False).fillna(False)
    for col, value in filters.items():
        if col not in idx.columns:
            raise KeyError(f"no column {col!r}; columns: {list(idx.columns)}")
        if value is None:
            continue
        s = idx[col]
        if isinstance(value, tuple):
            lo, hi = value
            m = s.notna()
            if lo is not None:
                m &= s >= lo
            if hi is not None:
                m &= s <= hi
        elif isinstance(value, (list, set)):
            m = s.isin(list(value))
        else:
            m = s == value
        mask &= m.fillna(False).astype(bool)
    return idx[mask]


def select_code(filters: dict, idx_name: str = "idx") -> str:
    """The select(...) call for these filters, to paste into a cell."""
    args = "".join(f", {k}={v!r}" for k, v in filters.items() if v is not None)
    return f"sel = explore.select({idx_name}{args})"


def summary(sel: pd.DataFrame) -> pd.DataFrame:
    """Windows and subjects per dataset (plus a total row)."""
    by = sel.groupby("dataset", observed=True).agg(windows=("window_id", "size"), subjects=("subject_id", "nunique"))
    by.loc["total"] = [len(sel), sel[["dataset", "subject_id"]].drop_duplicates().shape[0]]
    return by


def sample(sel: pd.DataFrame, n: int = 12, per_subject: bool = True, seed: int | None = 0) -> pd.DataFrame:
    """n random windows; per_subject = at most one per subject, so a dataset with long recordings does not dominate."""
    if per_subject:
        sel = sel.groupby(["dataset", "subject_id"], observed=True).sample(1, random_state=seed)
    return sel.sample(min(n, len(sel)), random_state=seed)


def _fs(config: str, harmonized_dir: Path) -> float:
    return json.loads((_harmonized(config, harmonized_dir) / "config.json").read_text())["fs"]


def _label(r: pd.Series) -> str:
    who = " ".join(x for x in (r["sex"] if pd.notna(r["sex"]) else "",
                               f"{r['age']:.0f} y" if pd.notna(r["age"]) else "") if x)
    bp = f"{r['sbp']:.0f}/{r['dbp']:.0f} mmHg" if pd.notna(r["sbp"]) and pd.notna(r["dbp"]) else "no BP"
    return f"{r['window_id']}\n{r['condition']} | {who or 'n/a'} | {bp}"


def plot_grid(sel: pd.DataFrame, config: str = "default", n: int = 12, cols: int = 3, per_subject: bool = True,
              seed: int | None = 0, harmonized_dir: Path = HARMONIZED_DIR):
    """Small multiples of n random windows of sel: PPG (blue) with the ABP (orange, mmHg) below it.
    Returns the figure (None if sel is empty)."""
    import matplotlib.pyplot as plt

    rows = sample(sel, n, per_subject, seed)
    if rows.empty:
        return None
    fs = _fs(config, harmonized_dir)
    waves = load_window_waves(rows, config, harmonized_dir)
    nrows = -(-len(rows) // cols)
    fig = plt.figure(figsize=(4.2 * cols, 2.5 * nrows), layout="constrained")
    cells = np.atleast_2d(fig.subfigures(nrows, cols, wspace=0.04, hspace=0.06))
    for i, (_, r) in enumerate(rows.iterrows()):
        ax_ppg, ax_abp = cells[i // cols, i % cols].subplots(2, 1, sharex=True, height_ratios=[1, 0.6])
        t = np.arange(int(r["n_samples"])) / fs
        ax_ppg.plot(t, waves["ppg"][i, :len(t)], lw=0.8)
        ax_ppg.set_yticks([])
        ax_ppg.set_title(_label(r), fontsize=7.5)
        ax_ppg.tick_params(labelbottom=False)
        if r["has_abp"]:
            ax_abp.plot(t, waves["abp"][i, :len(t)], lw=0.8, color="C1")
        else:
            ax_abp.text(0.5, 0.5, "no ABP", ha="center", va="center", transform=ax_abp.transAxes, fontsize=7,
                        color="grey")
            ax_abp.set_yticks([])
        for ax in (ax_ppg, ax_abp):
            ax.tick_params(labelsize=7)
    fig.supxlabel("time in window (s)  |  blue: PPG (z-score), orange: ABP (mmHg)", fontsize=8)
    return fig


# ---------------------------------------------------------------------------------------------------------------------
# Widget panel
# ---------------------------------------------------------------------------------------------------------------------
class Explorer:
    """Filter panel for the harmonized windows: filters on the left, live counts, the matching select(...) call and
    tabs with example windows, a window-by-window browser and the table. The current selection is `.selection`,
    its filters `.filters`. Ranges at their full extent mean "no filter" (and keep rows where the value is missing)."""

    def __init__(self, config: str = "default", harmonized_dir: Path = HARMONIZED_DIR):
        import ipywidgets as w

        self.config, self.harmonized_dir = config, Path(harmonized_dir)
        self.idx = window_index(config, harmonized_dir)
        self.selection, self.filters = self.idx, {}
        self._seed = 0
        self._muted = False  # True while several widgets are set at once

        def multi(col, desc):
            options = sorted(self.idx[col].dropna().unique().tolist())
            return w.SelectMultiple(options=options, rows=min(len(options), 6), description=desc,
                                    layout=w.Layout(width="300px"))

        def toggle(options, desc):
            return w.ToggleButtons(options=options, description=desc, style={"button_width": "70px"})

        def span(col, desc):
            lo, hi = int(np.floor(self.idx[col].min())), int(np.ceil(self.idx[col].max()))
            return w.IntRangeSlider(value=(lo, hi), min=lo, max=hi, description=desc, continuous_update=False,
                                    layout=w.Layout(width="420px"))

        self.w_dataset = multi("dataset", "dataset")
        self.w_condition = multi("condition", "condition")
        self.w_sex = toggle(["any", "male", "female"], "sex")
        self.w_synthetic = toggle(["any", "real", "synthetic"], "data")
        self.w_abp = toggle(["any", "with", "without"], "ABP")
        self.w_age = span("age", "age (y)")
        self.w_sbp = span("sbp", "SBP (mmHg)")
        self.w_dbp = span("dbp", "DBP (mmHg)")
        self.w_id = w.Text(placeholder="part of a window_id, e.g. p040084 or pttppg_s1_walk (Enter)",
                           description="window_id", continuous_update=False, layout=w.Layout(width="420px"))
        self.w_reset = w.Button(description="reset filters", icon="undo")
        hint = w.HTML("<small>dataset / condition: nothing selected = all; ctrl/shift-click for several</small>")

        self.w_count = w.HTML()
        self.w_code = w.HTML()

        self.w_n = w.IntSlider(value=12, min=3, max=30, step=3, description="windows")
        self.w_per_subject = w.Checkbox(value=True, description="one per subject")
        self.w_resample = w.Button(description="new sample", icon="random")
        self.out_grid = w.Output()

        self.w_pos = w.BoundedIntText(value=0, min=0, max=0, description="window #", layout=w.Layout(width="200px"))
        self.w_prev, self.w_next = w.Button(icon="arrow-left"), w.Button(icon="arrow-right")
        self.w_info = w.HTML()
        self.out_browse = w.Output()

        self.out_table = w.Output()

        self.tabs = w.Tab([
            w.VBox([w.HBox([self.w_n, self.w_per_subject, self.w_resample]), self.out_grid]),
            w.VBox([w.HBox([self.w_prev, self.w_pos, self.w_next, self.w_info]), self.out_browse]),
            self.out_table,
        ])
        for i, name in enumerate(["examples", "browse", "table"]):
            self.tabs.set_title(i, name)

        filters = w.VBox([w.HBox([self.w_dataset, self.w_condition]), hint, self.w_id, self.w_sex, self.w_synthetic, self.w_abp,
                          self.w_age, self.w_sbp, self.w_dbp, self.w_reset])
        self.widget = w.VBox([filters, self.w_count, self.w_code, self.tabs])

        for c in (self.w_id, self.w_dataset, self.w_condition, self.w_sex, self.w_synthetic, self.w_abp, self.w_age, self.w_sbp,
                  self.w_dbp):
            c.observe(lambda _: self._muted or self._update(), names="value")
        self.w_reset.on_click(lambda _: self.reset())
        self.w_n.observe(lambda _: self._draw_grid(), names="value")
        self.w_per_subject.observe(lambda _: self._draw_grid(), names="value")
        self.w_resample.on_click(lambda _: self._resample())
        self.w_pos.observe(lambda _: self._muted or self._draw_window(), names="value")
        self.w_prev.on_click(lambda _: self._step(-1))
        self.w_next.on_click(lambda _: self._step(1))
        self.tabs.observe(lambda _: self._draw_tab(), names="selected_index")
        self._update()

    def _ipython_display_(self):
        from IPython.display import display
        display(self.widget)

    # --- state ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _range(slider):
        lo, hi = slider.value
        if lo == slider.min and hi == slider.max:
            return None
        return (None if lo == slider.min else lo, None if hi == slider.max else hi)

    def _current_filters(self) -> dict:
        choice = lambda v, mapping: mapping.get(v)  # noqa: E731
        return {
            "id_contains": self.w_id.value.strip() or None,
            "dataset": list(self.w_dataset.value) or None,
            "condition": list(self.w_condition.value) or None,
            "sex": None if self.w_sex.value == "any" else self.w_sex.value,
            "synthetic": choice(self.w_synthetic.value, {"real": False, "synthetic": True}),
            "has_abp": choice(self.w_abp.value, {"with": True, "without": False}),
            "age": self._range(self.w_age),
            "sbp": self._range(self.w_sbp),
            "dbp": self._range(self.w_dbp),
        }

    def reset(self):
        self._muted = True
        try:
            self.w_id.value = ""
            self.w_dataset.value, self.w_condition.value = (), ()
            self.w_sex.value = self.w_synthetic.value = self.w_abp.value = "any"
            for s in (self.w_age, self.w_sbp, self.w_dbp):
                s.value = (s.min, s.max)
        finally:
            self._muted = False
        self._update()

    def _update(self):
        self.filters = {k: v for k, v in self._current_filters().items() if v is not None}
        self.selection = select(self.idx, **self.filters)
        sel = self.selection
        n_subj = sel[["dataset", "subject_id"]].drop_duplicates().shape[0]
        per = summary(sel).drop(index="total")
        parts = ", ".join(f"{d} {r.windows}/{r.subjects}" for d, r in per.iterrows())
        self.w_count.value = (f"<b>{len(sel):,} windows · {n_subj:,} subjects</b>"
                              + (f" &nbsp;<small>(windows/subjects: {parts})</small>" if parts else ""))
        self.w_code.value = f"<code>{select_code(self.filters)}</code>"
        self._muted = True
        self.w_pos.max = max(len(sel) - 1, 0)
        self.w_pos.value = 0
        self._muted = False
        self._draw_tab(all_tabs=True)

    # --- drawing -------------------------------------------------------------------------------------------------
    def _draw_tab(self, all_tabs: bool = False):
        self._dirty = {0, 1, 2} if all_tabs else getattr(self, "_dirty", set())
        tab = self.tabs.selected_index or 0
        if tab in self._dirty:
            self._dirty.discard(tab)
            (self._draw_grid, self._draw_window, self._draw_table)[tab]()

    @staticmethod
    def _show(out, fig):
        import matplotlib.pyplot as plt
        from IPython.display import display

        with out:
            out.clear_output(wait=True)
            if fig is None:
                print("no windows match the filters")
            else:
                display(fig)
                plt.close(fig)

    def _draw_grid(self):
        fig = plot_grid(self.selection, self.config, n=self.w_n.value, per_subject=self.w_per_subject.value,
                        seed=self._seed, harmonized_dir=self.harmonized_dir)
        self._show(self.out_grid, fig)

    def _resample(self):
        self._seed += 1
        self._draw_grid()

    def _step(self, d):
        self.w_pos.value = int(np.clip(self.w_pos.value + d, 0, self.w_pos.max))

    def _draw_window(self):
        from ppg_bp_database.view import plot_window

        sel = self.selection
        if sel.empty:
            self.w_info.value = ""
            self._show(self.out_browse, None)
            return
        r = sel.iloc[self.w_pos.value]
        self.w_info.value = (f"&nbsp; of {len(sel):,} &nbsp;|&nbsp; {r['dataset']}, subject {r['subject_id']}, "
                             f"{r['sex'] if pd.notna(r['sex']) else 'sex n/a'}, "
                             f"{f'{r.age:.0f} y' if pd.notna(r['age']) else 'age n/a'}")
        fig = plot_window(r, self.config, harmonized_dir=self.harmonized_dir)
        self._show(self.out_browse, fig)

    def _draw_table(self):
        from ppg_bp_database.view import show

        with self.out_table:
            self.out_table.clear_output(wait=True)
            show(self.selection, n=30)
