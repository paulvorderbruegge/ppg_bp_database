#!/bin/bash
# One-time setup on the cluster (login node): points the project's data folders at scratch and the DSS.
#     jobs/link_data.sh <raw dir on scratch> <output dir on the DSS>
#     jobs/link_data.sh $SCRATCH/ppg_bp_raw /dss/dssfs0X/<project>/<container>/$USER/ppg_bp_database
# creates (in the project folder)
#     data/raw        -> <raw dir>                 downloads (download_*.sh write to data/raw/<dataset>)
#     data/structured -> <output dir>/structured   structure.py
#     data/harmonized -> <output dir>/harmonized   harmonize.py
# The code then needs no PPG_BP_DATA_DIR (leave it unset, it would override data/).
set -euo pipefail
[ $# -eq 2 ] || { sed -n 2,9p "$0"; exit 1; }
raw=$(realpath -m "$1"); out=$(realpath -m "$2")
cd "$(dirname "$0")/.."
if [ -L data ] || { [ -e data ] && [ ! -d data ]; }; then
    echo "data is a link or a file ($(ls -ld data)), but must be a normal folder holding the three links."
    echo "Check it; if it is an old link (rm only deletes the link, not its target): rm data && $0 $*"
    exit 1
fi
mkdir -p data "$raw" "$out/structured" "$out/harmonized"
for pair in "raw:$raw" "structured:$out/structured" "harmonized:$out/harmonized"; do
    name=${pair%%:*}; target=${pair#*:}
    if [ -e "data/$name" ] && [ ! -L "data/$name" ]; then
        echo "data/$name is a real folder, not a link; move or delete it first"; exit 1
    fi
    ln -sfn "$target" "data/$name"
    echo "data/$name -> $target"
done
