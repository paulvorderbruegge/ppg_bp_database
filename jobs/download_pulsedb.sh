#!/bin/bash
# Download + unpack PulseDB (388 GB archives + 636 GB unpacked) to data/raw/pulsedb (-> scratch).
#     sbatch jobs/download_pulsedb.sh
# Needs 7-Zip (7zz, 7z or 7za) in PATH, e.g. the static 7zz from https://www.7-zip.org in ~/.local/bin.
# Rerunning resumes broken downloads. Once structure.py pulsedb has worked: rm data/raw/pulsedb/Segment_Files/PulseDB_*.zip.*
#SBATCH -J ppg_download_pulsedb
#SBATCH -o logs/%x.%j.out
#SBATCH -e logs/%x.%j.err
#SBATCH --get-user-env
#SBATCH --export=NONE
#SBATCH --clusters=serial
#SBATCH --partition=serial_long
#SBATCH --qos=cm4_serial_long
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=96:00:00

module load slurm_setup
set -euo pipefail
source jobs/_common.sh

command -v 7zz || command -v 7z || command -v 7za || { echo "7-Zip not found in PATH"; exit 1; }
scripts/download_pulsedb.sh
find -L data/raw/pulsedb/ -type f -exec touch -c {} +   # see download.sh (14-day scratch deletion)
