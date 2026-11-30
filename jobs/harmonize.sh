#!/bin/bash
# Step 2: data/structured -> data/harmonized/<config> (both on the DSS). Arguments are passed to scripts/harmonize.py.
#     sbatch jobs/harmonize.sh                       # all structured datasets, config "default"
#     sbatch jobs/harmonize.sh --config no_bandpass
#SBATCH -J ppg_harmonize
#SBATCH -o logs/%x.%j.out
#SBATCH -e logs/%x.%j.err
#SBATCH --get-user-env
#SBATCH --export=NONE
#SBATCH --clusters=serial
#SBATCH --partition=serial_std
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=24:00:00

module load slurm_setup
set -euo pipefail
source jobs/_common.sh

uv run python -u scripts/harmonize.py "$@"
