# Sourced by the job scripts: project folder, PATH, and a check that the data folders are the links made by
# jobs/link_data.sh (so nothing large lands in $HOME by accident).
cd "${SLURM_SUBMIT_DIR:-$(dirname "${BASH_SOURCE[0]}")/..}"
export PATH="$HOME/.local/bin:$PATH"   # uv, and 7zz for PulseDB if installed there
unset PPG_BP_DATA_DIR
for d in raw structured harmonized; do
    [ -L "data/$d" ] && [ -d "data/$d/" ] || { echo "data/$d is not a link to an existing folder: run jobs/link_data.sh first"; exit 1; }
done
echo "job $SLURM_JOB_ID on $(hostname), $(date)"
