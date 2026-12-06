#!/bin/bash
# Download to data/raw (-> scratch) on a LOGIN node: the compute nodes of the Linux Cluster have no internet access.
# Runs in the background, survives logout, log in logs/ (shared file system, readable from every login node):
#     nohup nice jobs/download_login.sh > logs/download.log 2>&1 &              # everything
#     nohup nice jobs/download_login.sh mimicbp pulsedb > logs/download.log 2>&1 &   # only these
# "Everything" = ppgbp pttppg bpgraphene mimicbp pwdb pulsedb, + mimic3 if ~/.netrc has physionet.org.
# PulseDB: only the archives are downloaded here (curl only, light on the login node). Checking and unpacking is a
# compute job afterwards: sbatch jobs/unpack_pulsedb.sh
# Rerunning is safe (complete files are skipped, broken ones resumed).
set -euo pipefail
[ -z "${SLURM_JOB_ID:-}" ] || { echo "run this on a login node, not as a job (compute nodes have no internet)"; exit 1; }
source "$(dirname "$0")/_common.sh"

datasets=("$@")
if [ ${#datasets[@]} -eq 0 ]; then
    datasets=(ppgbp pttppg bpgraphene mimicbp pwdb pulsedb)
    if grep -qs physionet.org ~/.netrc; then datasets+=(mimic3); else echo "no physionet.org in ~/.netrc: skipping mimic3"; fi
fi
others=(); pulsedb=false
for d in "${datasets[@]}"; do
    if [ "$d" = pulsedb ]; then pulsedb=true; else others+=("$d"); fi
done

status=0
[ ${#others[@]} -eq 0 ] || scripts/download_all.sh "${others[@]}" || status=$?
if $pulsedb; then
    echo "=== pulsedb (download only)"
    scripts/download_pulsedb.sh --download || { status=1; echo "FAILED: pulsedb (rerun to resume)"; }
fi

# Scratch deletes old files, and unzip keeps the archives' (old) file dates: reset them to now.
find -L data/raw/ -type f -exec touch -c {} +
if [ $status -eq 0 ]; then
    echo "Downloads OK, $(date)."
    $pulsedb && echo "Next: sbatch jobs/unpack_pulsedb.sh"
fi
exit $status
