# ppg-bp-database

Converts several PPG / blood-pressure datasets into one shared format, so that notebooks can use them all the same way.

## Layout

```
data/raw/<dataset>/            downloaded data, untouched
data/structured/<dataset>/     structured data (written by scripts/structure.py)
    subjects.parquet           one row per subject
    records.parquet            one row per recording
    bp.parquet                 one row per BP value (missing if the dataset has none yet)
    waves/<record_id>.h5       one HDF5 file per record, one HDF5 dataset per signal
src/ppg_bp_database/
    structure/                 step 1: raw -> data/structured
        <dataset>.py           one converter per dataset, all with the same functions
        beats.py               beat-to-beat SBP / DBP / MAP from a continuous BP wave
    mimic3_clinical.py     age / sex / height / weight from the MIMIC-III clinical database (for mimicbp, pulsedb)
    harmonize/                 step 2: structured -> data/harmonized (config, sources, windows, signals, pipeline)
    utils.py                   shared schema, paths, save_tables, write_wave / read_wave
    access.py                  loading functions for notebooks (structured and harmonized data)
    view.py                    notebook helpers for the harmonized data: load_table / show, plot_window
scripts/
    structure.py               step 1, for one, several or all datasets
    harmonize.py               step 2 (data/harmonized/<config>/)
    download_all.sh            runs the download_<dataset>.sh scripts below (all, or the ones given)
    download_<dataset>.sh      download + checksum check + unpack of one dataset into data/raw/<dataset>
    download_mimic3.sh         MIMIC-III clinical tables for the demographics of mimicbp / pulsedb (credentialed)
    physionet_download.sh      helper for the PhysioNet datasets (pttppg, bpgraphene)
    download_sample.py         a few records of every dataset (~22 MB) to data/raw, for a quick end-to-end test
    download_testset.py        laptop-sized test set (~9 GB) representative of the full datasets
    inspect_pulsedb.py         prints the structure of one PulseDB .mat file (to check the field names)
    resampling_error.py        round-trip error native -> harmonized rate -> native, per dataset
jobs/                          LRZ Linux Cluster: link_data.sh, download_login.sh (login node), Slurm jobs (see below)
notebooks/                     harmonized_viewer.ipynb: tables and window waves of the harmonized data
tests/                         uv run pytest (harmonization on synthetic data)
```

## Datasets

| ID           | Source                                     | Synthetic | Records                       | Signals                    | BP                        | Status |
|--------------|--------------------------------------------|-----------|-------------------------------|----------------------------|---------------------------|--------|
| `ppgbp`      | Liang et al. 2018 (figshare)               | no        | 2.1 s segments, 3 per subject | ppg (1000 Hz)              | 1 cuff reading / subject  | sample only (`download_sample.py`) |
| `pttppg`     | PhysioNet PTT-PPG v1.1.0                   | no        | sit / walk / run per subject  | ecg, ppg_1..6 (500 Hz)     | cuff at start and end     | sample only (`download_sample.py`) |
| `bpgraphene` | PhysioNet graphene bioimpedance v1.0.0     | no        | one per trial                 | ppg (1250 Hz), finapres_ppg (75 Hz), finapres_bp (200 Hz) | per beat, calculated from finapres_bp | sample only (`download_sample.py`) |
| `mimicbp`    | Sanches et al. 2024 (Harvard Dataverse)    | no        | 30 s segments, 30 per subject | ppg, abp (125 Hz)          | median per segment (dataset) + per beat, calculated from abp | sample only (`download_sample.py`) |
| `pulsedb`    | Wang et al. 2023, v2_0                     | no        | one per consecutive clip      | ecg, ppg, abp (125 Hz)     | per beat, calculated from abp | sample only (`download_sample.py`) |
| `pwdb`       | Charlton et al. 2019, PWDB v0.2.0 (Zenodo 3275625) | **yes** | one simulated beat per virtual subject | abp, ppg, flow_velocity, area at 13 sites each (500 Hz) | brachial SBP/DBP of the simulated wave | sample only (`download_sample.py`) |

### Demographics of the MIMIC-based datasets

MIMIC-BP has no demographics at all, PulseDB has age and sex but height / weight only for its VitalDB part. Both
come from the MIMIC-III Waveform Database Matched Subset, so the rest is taken from the **MIMIC-III Clinical
Database v1.4** (credentialed PhysioNet access): `scripts/download_mimic3.sh` -> `data/raw/mimic3`, used automatically
by `structure.py mimicbp pulsedb` (without it the columns stay empty). Details: `structure/mimic3_clinical.py`.

| dataset | from MIMIC-III | admission used |
|---|---|---|
| `mimicbp` | age, sex, height, weight | MIMIC-BP only names the subject: all of the subject's waveform records (`RECORDS-waveforms`) are matched to admissions; several -> earliest, `mimic3_match = "ambiguous"` |
| `pulsedb` (MIMIC part) | height, weight (age, sex from PulseDB) | the admission containing the record start (`CaseID`) |

Extra subject columns: `mimic3_hadm_id`, `mimic3_match` (`unique` / `ambiguous` / `none`), for mimicbp also
`age_capped` (MIMIC-III hides ages > 89; they are set to 90), for pulsedb `case_id`. Height = median in the admission
(else over all admissions), weight = measurement closest to the record start in the admission. The first run
extracts the height / weight rows of CHARTEVENTS (4 GB) once to `data/structured/mimic3_clinical/height_weight.parquet`.

## Shared schema

Defined in `src/ppg_bp_database/utils.py` and checked by `save_tables` on every conversion.

- **subjects**: `subject_id, dataset, synthetic, age, sex ("male"/"female"), height_cm, weight_kg`, plus dataset-specific extra columns
- **records**: `record_id, subject_id, dataset, synthetic, condition, duration_s`. The waves are in `waves/<record_id>.h5`
  (`utils.wave_path`); the signal names and rates are in the HDF5 file.
- **bp**: `record_id, time_s, sbp, dbp, map, method, source`. `time_s` is on the record's time axis; NaN = the value
  describes the whole record. `method` = what measured the pressure (`cuff`, `abp` = arterial line wave, `finapres`).
  `source` = how we got the value: `dataset` (given by the dataset) or `calculated` (calculated by us from a wave).

Calculated values are one row per heartbeat (`ppg_bp_database.structure.beats`), computed during structuring from
the wave at its original sampling rate (before any resampling): `time_s` = beat onset, `sbp` = systolic peak, `dbp` = pressure
at the onset, `map` = mean of the wave over the beat. Only checks that separate beats from non-beats are applied
(beat length 0.25-2 s, pulse pressure >= 5 mmHg, no NaN gap inside the beat); quality filtering belongs to the
harmonization step. To compare, e.g., MIMIC-BP's own segment medians with ours:
`bp.groupby(["record_id", "source"])["sbp"].median().unstack()`.

`synthetic` (bool) is `True` for simulated data / virtual subjects (currently only `pwdb`) and `False` for measured data.
Every dataset module declares it as `SYNTHETIC` and passes it to `save_tables`. To use only real data:
`records[~records["synthetic"]]`.

IDs are globally unique (`<dataset>_...`), so tables of different datasets can simply be concatenated, with one
exception: the MIMIC-III patients of mimicbp and pulsedb (MIMIC part) share the subject ID `mimic3_<MIMIC id>`
(e.g. `mimic3_p093833`), because both datasets come from the same database and partly contain the same people.
Splits by `subject_id` therefore keep a person on one side across both datasets. Such a person has one subjects row
per dataset (the values may differ), so the subjects table is keyed by `(subject_id, dataset)`: join it with
`on=["subject_id", "dataset"]`, never on `subject_id` alone. Record, BP and window IDs stay unique (`mimicbp_...`,
`pulsedb_...`).

Each HDF5 signal has the attributes `fs` (Hz), `unit` and `t0` (s): sample *i* is at time `t0 + i / fs`.
Gaps (e.g. removed segments in PulseDB) are NaN.

`map` is only filled where it is known: calculated beats (exact mean of the wave) and pwdb (`MBP_b` of the
simulated brachial wave). Values given only as SBP / DBP (cuff readings, MIMIC-BP labels) have `map` = NaN; it is
never estimated with `dbp + (sbp - dbp) / 3`.

Tables are linked by one key path only: `bp -> record_id -> records -> (subject_id, dataset) -> subjects` (harmonized:
`bp -> window_id -> windows -> record_id -> records -> ...`). Columns that can be reached through this path are not
repeated.

## Harmonization

`data/structured` keeps every dataset as recorded. `scripts/harmonize.py` turns them into one training-ready
dataset with the same sampling rate, fixed-length windows and the same PPG processing:

```bash
uv run python scripts/harmonize.py                  # all converted datasets, config "default"
uv run python scripts/harmonize.py ppgbp pttppg     # only these (the output then contains only these)
```

```
data/harmonized/<config>/
    config.json          parameters used (harmonize/config.py: CONFIGS)
    subjects.parquet     subjects with at least one window
    records.parquet      records with at least one window (same columns as data/structured)
    windows.parquet      one row per window, no BP values: window_id, record_id, row, t_start_s, n_samples,
                         has_abp, ppg_signal, ppg_dskew
    bp.parquet           BP rows per window: window_id, time_s, sbp, dbp, map, method, source
    waves.h5             "ppg" (z-scored), "abp" (mmHg): float32 (n_windows, window_s * fs); row = windows.row
    report.csv           windows kept / rejected per dataset and reason
```

```python
windows = db.load_windows()                       # filter e.g. windows[windows.has_abp]
windows = db.with_records(windows)                # + dataset, subject_id, condition, synthetic
bp = db.load_window_bp()                          # join on window_id
arrays = db.load_window_waves(windows.iloc[:64])  # {"ppg": (64, 1250), "abp": (64, 1250)}
```

**Rate: 125 Hz.** PPG content, including the dicrotic notch and second-derivative features, lies below ~15 Hz.
125 Hz is the native rate of the two largest datasets (PulseDB, MIMIC-BP), so a higher rate would only
interpolate them. All other datasets are downsampled (`resample_poly`, anti-aliasing filter), never upsampled.
`scripts/resampling_error.py` shows what the downsampling loses (round trip native -> 125 Hz -> native).

**Per window:**
- **PPG:** polarity corrected (whole record, right after reading), cut with 2 s padding, resampled, band-passed at 0.5-15 Hz (zero-phase, 1 s even extension at the ends), cropped,
  z-scored.
- **ABP:** only resampled, so it stays in mmHg.

**Signals:** `harmonize/sources.py`.
- ppgbp `ppg`
- pttppg `ppg_2` (configurable; clean pulse with the classic shape, see harmonization_description.md step 1). It is inverted in the raw data and flipped here.
- bpgraphene `ppg` + `finapres_bp`
- mimicbp / pulsedb `ppg` + `abp`
- pwdb `ppg_digital` + `abp_brachial`

**Usable segments.** Windows are only placed where all used signals are valid: not in NaN gaps (e.g. between PulseDB's
segments) and, for the Finapres (bpgraphene), not at its calibrations (pressure within 2 mmHg for >= 0.5 s, plus 1 s
on both sides; `harmonize/segments.py`).

**Windows and BP rows.** These are derived from the kind of values in the structured bp table, with no
per-dataset code:
- **Calculated beats** (mimicbp, pulsedb, bpgraphene): windows tile each usable segment. The BP rows are the valid beats
  whose onset lies in the window; `time_s` is relative to the window start. MIMIC-BP's own 30 s medians are not
  copied, because they don't describe a 10 s window; use them from `data/structured` for validation.
- **Timed readings** (pttppg cuff at start and end): only windows within `cuff_window_s` (60 s) of a reading.
  The BP row is the nearest reading, at its time relative to the window (it can lie outside the window).
- **Whole-record values** (pwdb; `time_s` NaN): windows tile each usable segment, each with that value.
- **Records shorter than one window** (ppgbp 2.1 s, pwdb one beat) keep their own length:
  `n_samples` < window, and the arrays are NaN-padded. pwdb's periodic beat is tiled 3x for filtering only.

**Quality** (thresholds in the config; rejected windows are counted in `report.csv`):
- Beats outside SBP 60-250 / DBP 30-150 / pulse pressure >= 10 mmHg are dropped.
- Windows are rejected for:
  - fewer than 0.5 valid beats/s
  - NaN (gaps)
  - flat PPG
  - PPG and ABP peak counts differing by more than 2
- `windows.ppg_dskew` (skewness of the PPG derivative) is > 0 for a correctly oriented pulse. Use it to check
  polarity per dataset.

## Download

All datasets are open access; no login needed (only the optional MIMIC-III demographics need PhysioNet credentials, see below). On a new (Linux) machine:

```bash
scripts/download_all.sh                  # everything
scripts/download_all.sh ppgbp pwdb       # only some
```

Needs `curl`, `unzip`, `md5sum` / `sha1sum` / `sha256sum` and, for PulseDB, 7-Zip (Fedora: `sudo dnf install 7zip`).
Every file is checked against the checksums published by the source; a failed download stops the script for that
dataset with an error. Rerunning is safe (PhysioNet and MIMIC-BP skip complete files, PWDB and PulseDB resume).

| ID           | Script                   | Source                         | Raw size (approx.)                 |
|--------------|--------------------------|--------------------------------|------------------------------------|
| `ppgbp`      | `download_ppgbp.sh`      | figshare 10.6084/m9.figshare.5459299.v5 | 10 MB                     |
| `pttppg`     | `download_pttppg.sh`     | PhysioNet `pulse-transit-time-ppg` 1.1.0 | 2.9 GB                   |
| `bpgraphene` | `download_bpgraphene.sh` | PhysioNet `bp-graphene-bioimpedance` 1.0.0 | 2.3 GB (zip size; incl. unused bioimpedance) |
| `mimicbp`    | `download_mimicbp.sh`    | Harvard Dataverse doi:10.7910/DVN/DBM1NF (v2.2) | 0.5 GB zips + 2.6 GB unpacked (`--all` adds ecg, resp) |
| `pwdb`       | `download_pwdb.sh`       | Zenodo 3275625 (v0.2.0)        | 0.4 GB (zip + unpacked)            |
| `pulsedb`    | `download_pulsedb.sh`    | Box links from the PulseDB GitHub (v2_0) | 388 GB archives (MIMIC 245, VitalDB 143) + 636 GB unpacked (MIMIC 459, VitalDB 177) |
| `mimic3`     | `download_mimic3.sh`     | PhysioNet `mimiciii` 1.4 (**credentialed**): PATIENTS, ADMISSIONS, D_ITEMS, CHARTEVENTS + open `mimic3wdb-matched` record list | 4.0 GB (stays gzipped) |

`mimic3` is not a dataset but demographics for mimicbp / pulsedb; it is not part of `download_all.sh` without
arguments because it asks for the PhysioNet password: `PHYSIONET_USER=<username> scripts/download_mimic3.sh`
(or put `machine physionet.org login <username> password <password>` into `~/.netrc`). Install `aria2` (`sudo dnf
install aria2`) to download over several connections at once; without it the script falls back to wget, which is much slower.

Archives are kept after unpacking (except PPG-BP); delete them with `rm` once the conversion works.
The converted data needs space too: e.g. `pwdb` is ~1.1 GB in `data/structured`.

## LRZ Linux Cluster (CoolMUC-4)

Raw data on **scratch** (large, temporary), structured + harmonized data on the **DSS** (permanent). Since late 2026
the compute nodes have **no internet access** (LRZ security change), so everything that downloads runs on a
**login node**; checking / unpacking / converting runs as Slurm jobs on the `serial` cluster.

| step | where | what |
|---|---|---|
| 1-4 | login node | code, `uv sync`, links, 7-Zip |
| 5 | login node (`nohup`) | `jobs/download_login.sh`: all downloads (~395 GB) |
| 6 | job | `jobs/unpack_pulsedb.sh`: SHA-1 check + unpack PulseDB (636 GB) |
| 7-8 | jobs | `jobs/structure.sh`, `jobs/harmonize.sh` -> DSS |

**1. Code and environment** (login node, needs internet; the jobs later run uv offline):

```bash
ssh <user>@cool.hpc.lrz.de
git clone <repo> ~/ppg_bp_database && cd ~/ppg_bp_database    # or git pull
curl -LsSf https://astral.sh/uv/install.sh | sh                # uv -> ~/.local/bin (once)
uv sync
mkdir -p logs                                                  # Slurm writes its logs there, and fails silently without it
```

**2. Check the existing data links.** `data/` must be a normal folder with three links in it:

```bash
ls -ld data data/*          # expected: data/raw -> <scratch>, data/structured and data/harmonized -> <DSS>
readlink -f data/*          # where they really point
du -sh data/raw/*/          # what has already been downloaded
```

- If `data` itself is a link (an old setup): `rm data` removes only the link, never its target.
- If `data/raw` etc. are real folders (not links) with data in them: move their contents to scratch / DSS first.

**3. Create / fix the links** (repeating it is safe; existing links are replaced):

```bash
echo $SCRATCH_DSS $SCRATCH                     # scratch path (the variable name depends on the system)
dssusrinfo all                                 # DSS containers you have access to (path /dss/dssfs0X/...)
jobs/link_data.sh $SCRATCH_DSS/ppg_bp_raw /dss/dssfs0X/<project>/<container>/$USER/ppg_bp_database   # own user folder in the container
```

**4. 7-Zip for PulseDB** (static binary, once):

```bash
mkdir -p ~/.local/bin && curl -L https://www.7-zip.org/a/7z2409-linux-x64.tar.xz | tar -xJ -C ~/.local/bin 7zz
```

Optional, for the MIMIC-III demographics (credentialed): `~/.netrc` with
`machine physionet.org login <username> password <password>` and `chmod 600 ~/.netrc`. Without it mimic3 is skipped.

**5. Download everything on the login node**, in the background (survives logout; the log is on the shared file system,
so it can be read from any login node):

```bash
nohup nice jobs/download_login.sh > logs/download.log 2>&1 &
tail -f logs/download.log                      # Ctrl-C only stops tail
pgrep -af download_login                       # still running? (only on the login node it was started on: hostname)
```

This downloads ppgbp, pttppg, bpgraphene, mimicbp, pwdb (+ mimic3) completely and the PulseDB archives (388 GB,
curl only). If it breaks off (logout is fine, but a login node reboot kills it), just start the same command again:
complete files are skipped, broken ones resumed. Single datasets: `jobs/download_login.sh pulsedb`.
At the end it prints `Downloads OK` or `FAILED: ...`.

**6. Check + unpack PulseDB** (job, ~1-2 h): `sbatch jobs/unpack_pulsedb.sh`, log in `logs/ppg_unpack_pulsedb.<id>.out`.
Scratch then holds ~1 TB (archives + unpacked); delete the archives once step 7 has worked for pulsedb.

**7. Structure** (scratch -> DSS):

```bash
sbatch jobs/structure.sh ppgbp pttppg bpgraphene mimicbp pwdb
sbatch --partition=serial_long --qos=cm4_serial_long --time=96:00:00 --mem=64G jobs/structure.sh pulsedb
```

**8. Harmonize** (after all structure jobs): `sbatch jobs/harmonize.sh`. Check `data/harmonized/default/report.csv`.

Job status: `squeue --clusters=serial --me`; logs: `logs/<job name>.<job id>.out/.err`.

Scratch deletes files that are not used for a while (see the LRZ docs); `download_login.sh` and `unpack_pulsedb.sh`
reset the file dates to now. Run step 7 soon after the download; the raw data is not needed after step 7 (it can
always be downloaded again), everything permanent is on the DSS.

## Usage

```bash
uv sync
uv run python scripts/structure.py              # all datasets with raw data
uv run python scripts/structure.py ppgbp        # just one
uv run ppg-bp-database                        # overview of the converted datasets
```

In a notebook:

```python
import ppg_bp_database as db
records = db.load_records(["ppgbp", "pttppg"])        # one, several or all (no argument) datasets
waves = db.load_wave(records.iloc[0], start_s=0, end_s=5)   # {signal: pd.Series indexed by time in s}
```

The data folder can be moved by setting `PPG_BP_DATA_DIR`.

## Quick test with a small sample

`scripts/download_sample.py` downloads a few records per dataset (~22 MB in total) to `data/raw/<dataset>` and marks
each folder with a `SAMPLE` file. It only replaces folders that are empty or carry this marker, so a full download is
never deleted. To get the full data, delete the sample folder and run `download_<dataset>.sh`. Files inside zips (including PulseDB's split zip) are read with HTTP range requests, so the large
archives are never downloaded. Each file is capped at 15 MB and the whole run at 100 MB.

```bash
uv run python scripts/download_sample.py
uv run python scripts/structure.py
uv run python scripts/harmonize.py
```

The sample is only for checking that the code runs, not for analysis. pttppg's `subjects_info.csv` is trimmed to the
downloaded records, and the PulseDB files are the smallest ones, each with a single 10 s segment.

## Test set (~9 GB)

`scripts/download_testset.py` downloads data that is representative of the full datasets but fits on a laptop
(details in the script's docstring):

- ppgbp, pwdb, mimicbp: complete
- pttppg, bpgraphene: complete except files the converters never read (pttppg's CSV copies, bpgraphene's
  bioimpedance)
- pulsedb: a random sample of whole subject files, stratified by recording length (size quintiles, same number of
  subjects per quintile; `--seed`, default 0; `--pulsedb-gb`, default 5), split between
  MIMIC and VitalDB in proportion to their full size. The chosen files are listed in `data/raw/pulsedb/subjects.json`.

Each folder gets a `TESTSET` file describing what it holds. Folders with a full download are never touched.

## Checking a download

- All `download_*.sh` scripts check the published checksums themselves (SHA-256 for PhysioNet, MD5 for figshare,
  Dataverse and Zenodo, SHA-1 for PulseDB).
- PhysioNet datasets can be rechecked later: `cd data/raw/pttppg && sha256sum -c --quiet SHA256SUMS.txt`
- All converters fail with a clear message if files are missing or have an unexpected shape or sampling rate.

## TODO

- Validate the beat detection on real data (compare with the MIMIC-BP labels; look at Finapres calibration periods)
- Harmonization on real mimicbp / pulsedb / bpgraphene / pwdb: check report.csv, PPG polarity (`ppg_dskew`) and example windows
- PulseDB also gives its own SBP/DBP per 10 s segment (`SegSBP`, `SegDBP`); could be added as `source = dataset`
- PulseDB: field names checked only on single-segment files; check how mat73 loads a file with many segments
- MIMIC-III demographics: run on the real data and check the `mimic3_match` counts and the printed CHARTEVENTS item table
- PulseDB: check the ECG unit
