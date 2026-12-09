#!/bin/bash

#SBATCH -J psb6351_3dfwhmx
#SBATCH -o out_3dfwhmx
#SBATCH -e err_3dfwhmx
#SBATCH --qos=classroom
#SBATCH --account=acc_psb6351
#SBATCH --partition=default-part
#SBATCH --mem=8G


# Need to run the below line once:
#3dAutomask -prefix COMPLETE THIS LINE...WHAT ARE THE INPUTS, OUTPUTS,  INCLUDE AS A COMMENTED LINE WHY YOU ARE RUNNING THIS COMMAND

# 3dAutomask uses the functional reference image as input to generate a binary brain mask as output, which excludes nonbrain voxels so that smoothness estimation and cluster simulation are restricted to brain tissue.

#3dAutomask -prefix ../../derivatives/preproc/sub-021/study_ref/sub-021_mask.nii.gz ../../derivatives/preproc/sub-021/study_ref/sub-021_task-REVL_run-01_bold_roi.nii.gz


#3dFWHMx COMPLETE THIS LINE...WHAT INPUTS, OUTPUTS, FLAGS DO YOU NEED.  WHAT ARE YOU TRYING TO ACCOMPLISH WITH THIS LINE?

# 3dFWHMx uses the functional image and brain mask as inputs to estimate spatial smoothness within the brain. The -mask flag restricts the analysis to brain voxels, while -acf estimates the spatial autocorrelation parameters needed for cluster-size correction and saves the results to acf2.

#FINAL NOTES:
#I used the OG project older because that is where preprocessing saved my files

#I used the 6 mm smoothed version of study run to estimate the spatial smoothness of the data
#following preprocessing

#6 mm smoothing (comparing to 3mm) gives better spatial noise reduction, this can then improve the SNR
#and increase sensitivity to wider patterns of activation

#TRADE OFF: excessive smoothing could reduce spatial specificity. With this, 6mm was picked to balance noise reduction
#with anatomical details

#I use the first three values (a, b, c) from the ACF model
#row in out_3dfwhmx as inputs for 3dClustSim

# I chose a 6 mm smoothing kernel as the analysis looks at patterns of activation across the whole brain
preproc_dir="/home/umcca001/Mattfeld_PSB6351/derivatives/preproc/sub-021"
3dFWHMx -detrend -mask "$preproc_dir/study_ref/sub-021_mask.nii.gz" -acf acf2 -input "$preproc_dir/smooth/_fwhm_6/_smooth0/sub-021_task-REVL_run-01_bold_volreg_tshift_smooth.nii.gz"


# THE OUTPUT SHOULD LOOK SOMETHING LIKE THE TEXT BELOW:

#++ 3dFWHMx: AFNI version=AFNI_20.2.10 (Aug  4 2020) [64-bit]
#++ Authored by: The Bob
#*+ WARNING:   If you are performing spatial transformations on an oblique dset, 
#  such as /home/amattfel/Mattfeld_PSB6351/derivatives/preproc/sub-021/study_ref/sub-021_mask.nii.gz,
#  or viewing/combining it with volumes of differing obliquity,
#  you should consider running: 
#     3dWarp -deoblique 
#  on this and  other oblique datasets in the same session.
# See 3dWarp -help for details.
#++ Oblique dataset:/home/amattfel/Mattfeld_PSB6351/derivatives/preproc/sub-021/study_ref/sub-021_mask.nii.gz is 30.000002 degrees from plumb.
#++ Number of voxels in mask = 220228
#++ Oblique dataset:/home/amattfel/Mattfeld_PSB6351/derivatives/preproc/sub-021/study_ref/sub-021_task-loc_run-1_bold_roi.nii.gz is 30.000002 degrees from plumb.
#++ start ACF calculations out to radius = 17.31 mm
# + ACF done (0.00 CPU s thus far)
# old-style FWHM parameters
# 0  0  0    0
# ACF model parameters for a*exp(-r*r/(2*b*b))+(1-a)*exp(-r/c) plus effective FWHM
#--># #######  #######  #######    ###### <-- THIS IS THE MOST IMPORTANT LINE....WHAT HAS BEEN MASKED HERE THAT YOU NEED FOR COMMAND BELOW?
#++ ACF 1D file [radius ACF mixed_model gaussian_NEWmodel] written to acf2
#++ 1dplot: AFNI version=AFNI_20.2.10 (Aug  4 2020) [64-bit]
#++ Authored by: RWC et al.
#++ and 1dplot-ed to file acf2.png

# Use the three ACF values from study run 01 to estimate cluster-size thresholds within the same brain mask.
3dClustSim -mask "$preproc_dir/study_ref/sub-021_mask.nii.gz" -acf 0.68679 3.93612 12.4825 -prefix psb6351_clustsim.1D
