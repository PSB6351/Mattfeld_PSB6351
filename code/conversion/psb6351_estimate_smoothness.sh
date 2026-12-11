#!/bin/bash
# Need to run the below line once:
# Makes a brain mask from the functional image so smoothness is only estimated
# inside the brain, not the empty space around the head
3dAutomask -prefix /mnt/c/Users/cknowlto/Documents/HPCBACKUP/Mattfeld_PSB6351/derivatives/preproc/sub-021/motion/sub-021_mask.nii.gz /mnt/c/Users/cknowlto/Documents/HPCBACKUP/Mattfeld_PSB6351/derivatives/preproc/sub-021/motion/sub-021_task-study_run-3_bold_roi.nii.gz

# Estimates how spatially smooth the data are (ACF parameters) within the mask.
# 3dClustSim needs these to work out how big a cluster must be to be significant
3dFWHMx -mask /mnt/c/Users/cknowlto/Documents/HPCBACKUP/Mattfeld_PSB6351/derivatives/preproc/sub-021/motion/sub-021_mask.nii.gz -input /mnt/c/Users/cknowlto/Documents/HPCBACKUP/Mattfeld_PSB6351/derivatives/preproc/sub-021/smooth/_smooth*/*study_run-3*.nii.gz -detrend -acf acf2
# CORRECTION NOTE FOR FINAL SUBMISSION: Originally gave the input without detrend. After reviewing the AFNI help page for 3dFWHMx, when using temporal filtering that doesn't create residuals (e.g., with FSL maths) they advise adding teh detrend parameter.

#outputs here are 
#0.673029, 3.2006, 9.83175 (8.37 mm, is the effective FWHM)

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

3dClustSim -mask /mnt/c/Users/cknowlto/Documents/HPCBACKUP/Mattfeld_PSB6351/derivatives/preproc/sub-021/motion/sub-021_mask.nii.gz -acf 0.673029 3.2006 9.83175 -prefix psb6351_clustsim.1D