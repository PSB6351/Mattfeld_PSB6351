#!/bin/bash

#SBATCH -J psb6351_3dfwhmx
#SBATCH -o out_3dfwhmx
#SBATCH -e err_3dfwhmx
#SBATCH --account acc_psb6351
#SBATCH --qos classroom
#SBATCH --mem=32G
#SBATCH --cpus-per-task=4

# FIX (after Dr. Mattfeld's feedback on PR #131):
#   The old version estimated smoothness on the reference volume
#   (study_ref/..._bold_roi.nii.gz), a single volume taken BEFORE spatial smoothing.
#   That underestimated how smooth the data really are, so 3dClustSim gave
#   cluster-size thresholds that were too small (not conservative enough).
#   Now smoothness is estimated on the SUSAN-smoothed study runs from the
#   preprocessing pipeline, one run at a time, and the ACF values are averaged
#   across runs before 3dClustSim.
#   Also: this now runs on the class account (acc_psb6351 / classroom), not madlab.
#   First try ran out of memory (oom_kill) on the 4D runs, so it now asks for 32G.

source /etc/profile
module load afni/25.2.07-none-none

# ---- paths ----
sub=sub-021
fwhm=8.0      # SUSAN kernel used in the final paper (3.0, 6.0, 8.0, 9.0 or 12.0)
proj=/home/aoste011/Mattfeld_PSB6351
smooth_dir=${proj}/derivatives/preproc/${sub}/smooth/_fwhm_${fwhm}
mask=${proj}/code/conversion/smoothness_outputs/${sub}_mask.nii.gz   # brain mask made earlier with 3dAutomask
out_dir=${proj}/code/conversion/smoothness_outputs/fwhm_${fwhm}

mkdir -p ${out_dir}
cd ${out_dir}
rm -f acf_per_run.txt

# Estimate smoothness on each smoothed study run (4D), inside the brain mask.
# -detrend removes slow drift first so drift isn't mistaken for spatial smoothness.
# The last line 3dFWHMx prints holds the ACF values: a b c effective_FWHM
for run in $(ls ${smooth_dir}/_smooth*/*task-study*_smooth.nii.gz | sort); do
    echo "Estimating smoothness for $(basename ${run})"
    name=$(basename ${run} .nii.gz)
    3dFWHMx -mask ${mask} -input ${run} -detrend -acf NULL > ${name}_fwhmx.txt
    tail -n 1 ${name}_fwhmx.txt >> acf_per_run.txt
done

# Stop here if any run failed, instead of passing empty values to 3dClustSim
n_ok=$(awk 'NF==4 && $1>0' acf_per_run.txt | wc -l)
if [ "${n_ok}" -ne 4 ]; then
    echo "ERROR: only ${n_ok} of 4 runs gave smoothness values. Check err_3dfwhmx." >&2
    exit 1
fi

echo "ACF per run (a b c FWHM):"
cat acf_per_run.txt

# Average the ACF values across the runs
read a b c fw <<< $(awk '{a+=$1; b+=$2; c+=$3; f+=$4; n++} END {printf "%f %f %f %f", a/n, b/n, c/n, f/n}' acf_per_run.txt)
echo "Average ACF: a=${a} b=${b} c=${c}  effective FWHM=${fw} mm" | tee fwhmx_results.txt

# Simulate noise with the measured smoothness inside the same mask to get the
# minimum cluster size for each voxel-wise p threshold and corrected alpha
3dClustSim -mask ${mask} -acf ${a} ${b} ${c} -prefix psb6351_clustsim
