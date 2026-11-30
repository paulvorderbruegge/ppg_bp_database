#!/bin/bash
# Download to data/raw (-> scratch). Submit from the project folder:
#     sbatch jobs/download.sh                    # ppgbp pttppg bpgraphene mimicbp pwdb, + mimic3 if ~/.netrc has physionet.org
#     sbatch jobs/download.sh mimicbp mimic3     # only these
# PulseDB is too large for 24 h: jobs/download_pulsedb.sh.
#SBATCH -J ppg_download
#SBATCH -o logs/%x.%j.out
#SBATCH -e logs/%x.%j.err
#SBATCH --get-user-env
#SBATCH --export=NONE
#SBATCH --clusters=serial
#SBATCH --partition=serial_std
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=24:00:00

module load slurm_setup
set -euo pipefail
source jobs/_common.sh

datasets=("$@")
if [ ${#datasets[@]} -eq 0 ]; then
    datasets=(ppgbp pttppg bpgraphene mimicbp pwdb)
    if grep -qs physionet.org ~/.netrc; then datasets+=(mimic3); else echo "no physionet.org in ~/.netrc: skipping mimic3"; fi
fi
status=0
scripts/download_all.sh "${datasets[@]}" || status=$?

# Scratch deletes files older than 14 days, and unzip keeps the archives' (old) file dates: reset them to now.
find -L data/raw/ -type f -exec touch -c {} +
exit $status
