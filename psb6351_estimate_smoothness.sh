#!/bin/bash

#SBATCH -J psb6351_3dfwhmx
#SBATCH -o out_3dfwhmx
#SBATCH -e err_3dfwhmx
#SBATCH --qos classroom
#SBATCH --account acc_psb6351
#SBATCH --partition default-part
#SBATCH --mem=16G

# Define input and output paths

data_dir=/home/mali092/Mattfeld_PSB6351/derivatives/preproc/sub-021/study_ref

input_file="/home/mali092/Mattfeld_PSB6351/derivatives/preproc/sub-021/func/_temporal_filter0/sub-021_task-REVL_run-1_bold_volreg_tshift_masked_smooth_tempfilt.nii.gz"

mask_file="${data_dir}/sub-021_mask.nii.gz"

# Generate a brain mask if it does not already exist
# Restrict smoothness estimation to brain voxels

if [ ! -f "$mask_file" ]; then
    3dAutomask \
        -prefix "$mask_file" \
        "$input_file"
fi

# Estimate spatial smoothness and autocorrelation
# Detrend the preprocessed functional time series

3dFWHMx \
    -input "$input_file" \
    -mask "$mask_file" \
    -detrend \
    -acf acf2 \
    > fwhmx_results.1D

# Extract the fitted ACF parameters and effective FWHM
# a = relative contribution of the Gaussian component
# b = Gaussian spatial scale in millimeters
# c = exponential spatial decay scale in millimeters
# fwhm = effective full width at half maximum

read -r a b c fwhm < <(tail -n 1 fwhmx_results.1D)

# Display estimated spatial smoothness parameters

echo "ACF a = $a"
echo "ACF b = $b"
echo "ACF c = $c"
echo "Effective FWHM = $fwhm"

# Estimate cluster-size thresholds for whole-brain
# multiple-comparison correction

3dClustSim \
    -mask "$mask_file" \
    -acf "$a" "$b" "$c" \
    -prefix psb6351_clustsim