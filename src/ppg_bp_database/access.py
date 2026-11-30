"""Load the converted datasets, e.g. in notebooks.

    from ppg_bp_database import access
    access.available_datasets()                    # ['ppgbp', 'pttppg', ...]
    records = access.load_records(["ppgbp", "pttppg"])   # one or several datasets, concatenated
    bp = access.load_bp("ppgbp")
    waves = access.load_wave(records.iloc[0])      # {signal name: pd.Series indexed by time in s}

    # harmonized data (scripts/harmonize.py)
    windows = access.load_windows()                # one row per window
    bp = access.load_window_bp()                   # BP rows per window (time_s relative to the window start)
    arrays = access.load_window_waves(windows.iloc[:32])   # {"ppg": (32, n), "abp": (32, n)}
    windows = access.with_records(windows)         # add dataset, condition, synthetic, subject_id from records

Every table has the columns described in ppg_bp_database.utils (SUBJECT_COLUMNS, RECORD_COLUMNS, BP_COLUMNS).
Tables are linked by one key path only: bp -> window_id -> windows -> record_id -> records -> (subject_id, dataset)
-> subjects.
"""
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from ppg_bp_database.utils import BP_COLUMNS, HARMONIZED_DIR, STRUCTURED_DIR, read_wave, wave_path

Datasets = str | list[str] | None  # one dataset, several, or None = all available


def available_datasets(structured_dir: Path = STRUCTURED_DIR) -> list[str]:
    """Datasets that have been converted (i.e. have a records.parquet)."""
    return sorted(p.parent.name for p in structured_dir.glob("*/records.parquet"))


def _names(datasets: Datasets, structured_dir: Path) -> list[str]:
    if datasets is None:
        return available_datasets(structured_dir)
    names = [datasets] if isinstance(datasets, str) else list(datasets)
    missing = [n for n in names if not (structured_dir / n / "records.parquet").is_file()]
    if missing:
        raise FileNotFoundError(f"not converted: {missing}. Available: {available_datasets(structured_dir)}. "
                                f"Run: uv run python scripts/structure.py {' '.join(missing)}")
    return names


def _load(table: str, datasets: Datasets, structured_dir: Path) -> pd.DataFrame:
    parts = []
    for name in _names(datasets, structured_dir):
        path = structured_dir / name / f"{table}.parquet"
        if path.is_file():
            parts.append(pd.read_parquet(path))
        elif table == "bp":  # dataset without BP values (yet)
            parts.append(pd.DataFrame({c: pd.Series(dtype=t) for c, t in BP_COLUMNS.items()}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def load_subjects(datasets: Datasets = None, structured_dir: Path = STRUCTURED_DIR) -> pd.DataFrame:
    """Subjects table. Dataset-specific extra columns are NaN for the other datasets.
    Keyed by (subject_id, dataset): a MIMIC-III patient in mimicbp and pulsedb has the same subject_id
    ("mimic3_p..."), one row per dataset. Join on ["subject_id", "dataset"], not on subject_id alone."""
    return _load("subjects", datasets, structured_dir)


def load_records(datasets: Datasets = None, structured_dir: Path = STRUCTURED_DIR) -> pd.DataFrame:
    """Records table. Filter on the `synthetic` column to separate measured from simulated data."""
    return _load("records", datasets, structured_dir)


def load_bp(datasets: Datasets = None, structured_dir: Path = STRUCTURED_DIR) -> pd.DataFrame:
    """BP values; empty for datasets that have none yet."""
    return _load("bp", datasets, structured_dir)


def wave_file(record: pd.Series, structured_dir: Path = STRUCTURED_DIR) -> Path:
    """Absolute path of a record's HDF5 file (record = one row of the records table)."""
    return structured_dir / record["dataset"] / wave_path(record["record_id"])


def load_wave(record: pd.Series, channels: list[str] | None = None, start_s: float | None = None,
              end_s: float | None = None, structured_dir: Path = STRUCTURED_DIR) -> dict[str, pd.Series]:
    """Signals of one record (one row of the records table), optionally only some channels or a time slice."""
    return read_wave(wave_file(record, structured_dir), channels, start_s, end_s)


def _signal_names(path: Path) -> list[str]:
    with h5py.File(path, "r") as f:
        return sorted(f.keys())


def summary(structured_dir: Path = STRUCTURED_DIR) -> pd.DataFrame:
    """One row per converted dataset: synthetic or measured, counts, conditions and signals (of its first record)."""
    rows = []
    for name in available_datasets(structured_dir):
        records, bp = load_records(name, structured_dir), load_bp(name, structured_dir)
        rows.append({
            "dataset": name,
            "synthetic": bool(records["synthetic"].all()),
            "subjects": len(load_subjects(name, structured_dir)),
            "records": len(records),
            "bp_values": len(bp),
            "hours": round(records["duration_s"].sum() / 3600, 2),
            "conditions": ", ".join(sorted(records["condition"].dropna().unique())),
            "signals": ", ".join(_signal_names(wave_file(records.iloc[0], structured_dir))),  # same in every record
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------------------------------------------------
# Harmonized data
# ---------------------------------------------------------------------------------------------------------------------
def _harmonized(config: str, harmonized_dir: Path) -> Path:
    path = harmonized_dir / config
    if not (path / "windows.parquet").is_file():
        raise FileNotFoundError(f"no harmonized data for config {config!r} in {harmonized_dir}. "
                                f"Run: uv run python scripts/harmonize.py --config {config}")
    return path


def load_harmonized_records(config: str = "default", datasets: Datasets = None,
                            harmonized_dir: Path = HARMONIZED_DIR) -> pd.DataFrame:
    """Records that have at least one harmonized window (same columns as the structured records table)."""
    filters = None if datasets is None else [("dataset", "in", [datasets] if isinstance(datasets, str) else datasets)]
    return pd.read_parquet(_harmonized(config, harmonized_dir) / "records.parquet", filters=filters)


def load_windows(config: str = "default", datasets: Datasets = None,
                 harmonized_dir: Path = HARMONIZED_DIR) -> pd.DataFrame:
    """Harmonized windows (one row per window, no BP values). Dataset, condition etc. are in the records table
    (see with_records)."""
    filters = None
    if datasets is not None:
        record_ids = load_harmonized_records(config, datasets, harmonized_dir)["record_id"].tolist()
        filters = [("record_id", "in", record_ids)]
    return pd.read_parquet(_harmonized(config, harmonized_dir) / "windows.parquet", filters=filters)


def with_records(windows: pd.DataFrame, config: str = "default", harmonized_dir: Path = HARMONIZED_DIR,
                 columns: tuple[str, ...] = ("dataset", "subject_id", "condition", "synthetic")) -> pd.DataFrame:
    """windows with the given columns of their record added (row order kept)."""
    records = load_harmonized_records(config, harmonized_dir=harmonized_dir).set_index("record_id")
    return windows.join(records[list(columns)], on="record_id")


def load_window_bp(config: str = "default", datasets: Datasets = None, window_ids: list[str] | None = None,
                   harmonized_dir: Path = HARMONIZED_DIR) -> pd.DataFrame:
    """BP rows of the harmonized windows: per beat where possible, else cuff / whole-record value.
    time_s is relative to the window start (NaN = describes the whole window). Join on window_id.
    Optionally only the windows of some datasets or only the given window IDs."""
    if datasets is not None:
        ids = load_windows(config, datasets, harmonized_dir)["window_id"]
        window_ids = ids.tolist() if window_ids is None else sorted(set(window_ids) & set(ids))
    filters = None if window_ids is None else [("window_id", "in", list(window_ids))]
    return pd.read_parquet(_harmonized(config, harmonized_dir) / "bp.parquet", filters=filters)


def load_harmonized_subjects(config: str = "default", harmonized_dir: Path = HARMONIZED_DIR) -> pd.DataFrame:
    """Subjects that have at least one harmonized window."""
    return pd.read_parquet(_harmonized(config, harmonized_dir) / "subjects.parquet")


def load_window_waves(windows: pd.DataFrame, config: str = "default",
                      harmonized_dir: Path = HARMONIZED_DIR) -> dict[str, np.ndarray]:
    """{"ppg": (n, samples), "abp": (n, samples)} for the given rows of the windows table, in the same order.
    PPG is z-scored, ABP in mmHg; NaN after n_samples (short records) and for the whole abp row if has_abp is False."""
    rows = windows["row"].to_numpy()
    h5_rows, inverse = np.unique(rows, return_inverse=True)  # h5py needs increasing, unique indices
    with h5py.File(_harmonized(config, harmonized_dir) / "waves.h5", "r") as f:
        return {name: f[name][h5_rows][inverse] for name in ("ppg", "abp")}  # type: ignore
