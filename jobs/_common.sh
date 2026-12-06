# Sourced by the job scripts (and jobs/download_login.sh): project folder, PATH, and a check that the data folders are
# the links made by jobs/link_data.sh (so nothing large lands in $HOME by accident).
cd "${SLURM_SUBMIT_DIR:-$(dirname "${BASH_SOURCE[0]}")/..}"
export PATH="$HOME/.local/bin:$PATH"   # uv, and 7zz for PulseDB if installed there
# The compute nodes have no internet access: uv must use the environment made by `uv sync` on a login node.
export UV_OFFLINE=1
unset PPG_BP_DATA_DIR
for d in raw structured harmonized; do
    [ -L "data/$d" ] && [ -d "data/$d/" ] || { echo "data/$d is not a link to an existing folder: run jobs/link_data.sh first"; exit 1; }
done
echo "${SLURM_JOB_ID:+job $SLURM_JOB_ID }on $(hostname), $(date)"
