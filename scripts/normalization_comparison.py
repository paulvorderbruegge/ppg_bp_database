"""Figure for step 10 of harmonization_description.md: z-score vs min-max scaling of a clean PPG window and a window
of the same record with a short dropout (figures/zscore_vs_minmax.png).

    uv run python scripts/normalization_comparison.py

The harmonized PPG is already z-scored. Both scalings are affine, so min-max of the z-scored window equals min-max of
the band-passed window. Pulse size = median prominence of the systolic peaks (peaks as in step 11, `peak_count`).
"""
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import find_peaks

from ppg_bp_database.access import load_window_waves, load_windows
from ppg_bp_database.utils import PROJECT_DIR

FS = 125.0
MIN_BEATS = 5  # as in peak_count: 0.5 beats/s x 10 s
CLEAN, DROPOUT = "pulsedb_vital_p000853_c01_w0135", "pulsedb_vital_p000853_c01_w0137"


def pulse_size(x: np.ndarray) -> float:
    _, props = find_peaks(x, distance=int(0.25 * FS), prominence=0)
    prom = np.sort(props["prominences"])[::-1]
    return float(np.median(prom[prom >= 0.5 * prom[min(MIN_BEATS, len(prom)) - 1]]))


def main() -> None:
    windows = load_windows().set_index("window_id").loc[[CLEAN, DROPOUT]].reset_index()
    ppg = load_window_waves(windows)["ppg"]
    scaled = {"z-score": ppg, "min-max": (ppg - ppg.min(1, keepdims=True)) / np.ptp(ppg, 1, keepdims=True)}

    t = np.arange(ppg.shape[1]) / FS
    fig, axes = plt.subplots(2, 2, sharex=True, sharey="row", figsize=(10, 4.8))
    for i, (name, xs) in enumerate(scaled.items()):
        ratio = pulse_size(xs[1]) / pulse_size(xs[0])
        print(f"{name}: pulse size in the dropout window = {ratio:.2f}x the clean window")
        for j, (x, start) in enumerate(zip(xs, windows["t_start_s"])):
            ax = axes[i, j]
            ax.plot(t, x, lw=0.8, color=f"C{3 * i}")
            label = name + (f": pulse size {ratio:.2f}x the clean window" if j else "")
            head = f"{'window with dropout' if j else 'clean window'}, from {start:.0f} s\n" if i == 0 else ""
            ax.set_title(head + label, fontsize=9, loc="left")
        axes[i, 0].set_ylabel("z-score (SD)" if i == 0 else "min-max (0-1)")
    for ax in axes[1]:
        ax.set_xlabel("time (s)")
    fig.suptitle(f"{windows['record_id'][0]}, harmonized PPG (0.5-15 Hz, 125 Hz)", fontsize=10)
    fig.tight_layout()
    path = PROJECT_DIR / "figures" / "zscore_vs_minmax.png"
    fig.savefig(path, dpi=150)
    print(path)


if __name__ == "__main__":
    main()
