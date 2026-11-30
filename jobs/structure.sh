#!/bin/bash
# Step 1: data/raw (scratch) -> data/structured (DSS). Arguments are passed to scripts/structure.py.
#     sbatch jobs/structure.sh                                 # all datasets with raw data
#     sbatch jobs/structure.sh ppgbp pttppg bpgraphene mimicbp pwdb
# PulseDB alone may need more than 24 h and more memory:
#     sbatch --partition=serial_long --qos=cm4_serial_long --time=96:00:00 --mem=64G jobs/structure.sh pulsedb
# mimicbp / pulsedb use data/raw/mimic3 if it is there (download it first, else the demographics stay empty).
#SBATCH -J ppg_structure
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

uv run python -u scripts/structure.py "$@"
