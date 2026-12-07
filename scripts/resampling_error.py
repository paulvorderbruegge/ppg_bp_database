"""Round-trip error (Rekonstruktionsfehler) of resampling to the harmonized rate, to justify that rate.

    uv run python scripts/resampling_error.py           # all converted datasets
    uv run python scripts/resampling_error.py ppgbp
    uv run python scripts/resampling_error.py --rates 25 50 125 250   # compare candidate rates

Each signal the harmonization uses is resampled native -> target rate -> native (same function as the pipeline) and
compared with the original. The error is what the downsampling lost, in % of the signal's standard deviation:
    error        whole signal
    error_band   only in the PPG band (0.5-15 Hz), i.e. what the model sees
The *_fft columns do the same round trip with Fourier resampling (scipy.signal.resample) for comparison.
"""
import argparse

import numpy as np
import pandas as pd
from scipy.signal import resample as fourier_resample

from ppg_bp_database.access import available_datasets, load_records, wave_file
from ppg_bp_database.harmonize import CONFIGS
from ppg_bp_database.harmonize.pipeline import _read_signal
from ppg_bp_database.harmonize.signals import bandpass, resample
from ppg_bp_database.harmonize.sources import sources

CONFIG = CONFIGS["default"]
RECORDS_PER_DATASET = 200
EDGE_S = 0.5  # left out at both ends: resampling edge effects


def nrmse(a: np.ndarray, b: np.ndarray, fs: float) -> float:
    e = int(EDGE_S * fs)
    a, b = a[e:-e], b[e:-e]
    return 100 * float(np.sqrt(np.mean((a - b) ** 2)) / a.std())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("datasets", nargs="*")
    parser.add_argument("--rates", nargs="+", type=float, default=[CONFIG.fs], help="target rates in Hz")
    args = parser.parse_args()
    names = args.datasets or available_datasets()

    rows = []
    for name in names:
        src = sources(CONFIG)[name]
        records = load_records([name])
        records = records.sample(min(len(records), RECORDS_PER_DATASET), random_state=0)
        for _, rec in records.iterrows():
            for signal in [src.ppg, src.abp]:
                if signal is None:
                    continue
                x, fs, _ = _read_signal(wave_file(rec), signal)
                x = x[np.isfinite(x)]  # drop NaN (pwdb's last sample; gaps)
                if src.periodic:
                    x = np.tile(x, 5)  # pwdb: one beat -> continuous signal
                if len(x) < 3 * EDGE_S * fs:
                    continue
                x = x - x.mean()  # only the waveform matters; a large offset would distort the upsampling step
                band = (CONFIG.ppg_band_hz[0], CONFIG.ppg_band_hz[1])
                x_band = bandpass(x, fs, band)
                for rate in args.rates:
                    if rate == fs:
                        continue
                    back = resample(resample(x, fs, rate), rate, fs)[:len(x)]
                    back_fft = fourier_resample(fourier_resample(x, round(len(x) * rate / fs)), len(x))
                    error, error_band = nrmse(x, back, fs), nrmse(x_band, bandpass(back, fs, band), fs)
                    rows.append({"rate_hz": rate, "dataset": name, "signal": signal, "fs_hz": fs,
                                 # what the harmonized data keeps: PPG band-passed, pressure wave as it is
                                 "error_kept": error_band if signal == src.ppg else error,
                                 "error": error, "error_band": error_band,
                                 "error_fft": nrmse(x, back_fft, fs),
                                 "error_band_fft": nrmse(x_band, bandpass(back_fft, fs, band), fs)})

    df = pd.DataFrame(rows)
    cols = ["error", "error_band", "error_fft", "error_band_fft"]
    g = df.groupby(["rate_hz", "dataset", "signal", "fs_hz"])[cols]
    print("native -> rate -> native: error in % of the signal's std, median / 95th percentile over records\n")
    print(g.median().round(2).astype(str).add(" / ").add(g.quantile(0.95).round(2).astype(str)).to_string())

    kept = df.groupby(["dataset", "signal", "fs_hz", "rate_hz"])["error_kept"]
    per_dataset = (kept.median().round(2).astype(str) + " / " + kept.quantile(0.95).round(2).astype(str))
    print("\nper dataset (PPG: pulse band, pressure wave: whole signal), median / 95th percentile, rates as columns:\n")
    print(per_dataset.unstack("rate_hz").fillna("-").to_string())

    resampled = df[df.fs_hz != CONFIG.fs]  # datasets that the pipeline actually resamples
    pooled = resampled.groupby("rate_hz")["error_kept"]
    print("\npooled over all resampled signals (PPG: pulse band, pressure wave: whole signal), median / 95th percentile:\n")
    print(pooled.median().round(2).astype(str).add(" / ").add(pooled.quantile(0.95).round(2).astype(str)).to_string())


if __name__ == "__main__":
    main()
