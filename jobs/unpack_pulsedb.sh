#!/bin/bash
# Verify (SHA-1) and unpack the PulseDB archives downloaded by jobs/download_login.sh (388 GB archives -> 636 GB
# unpacked, both on scratch). No internet needed.
#     sbatch jobs/unpack_pulsedb.sh
# Needs 7-Zip (7zz, 7z or 7za) in PATH, e.g. the static 7zz from https://www.7-zip.org in ~/.local/bin.
# Rerunning unpacks everything again. Once structure.py pulsedb has worked: rm data/raw/pulsedb/Segment_Files/PulseDB_*.zip.*
#SBATCH -J ppg_unpack_pulsedb
#SBATCH -o logs/%x.%j.out
#SBATCH -e logs/%x.%j.err
#SBATCH --get-user-env
#SBATCH --export=NONE
#SBATCH --clusters=serial
#SBATCH --partition=serial_std
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=24:00:00

module load slurm_setup
set -euo pipefail
source jobs/_common.sh

command -v 7zz || command -v 7z || command -v 7za || { echo "7-Zip not found in PATH"; exit 1; }
scripts/download_pulsedb.sh --unpack
find -L data/raw/pulsedb/ -type f -exec touch -c {} +   # see download_login.sh (scratch deletion)
