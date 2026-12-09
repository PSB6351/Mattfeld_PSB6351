#!/bin/bash

#SBATCH -J psb6351_3dfwhmx
#SBATCH -o out_3dfwhmx_final
#SBATCH -e err_3dfwhmx_final
#SBATCH --qos highmem1
#SBATCH --account acc_madlab
#SBATCH --partition highmem1-sapphirerapids

'''Q: after a ppt learns that a fixed trial predicts a face or scene, is there prospective activation of that category during the baseline trial that follows?
	# 1. classifier trained on vtc patterns from func loc (face v scene) blocks is tested on the study fixed trials followed by baseline trial
	# 2. on those same trials, does the trial by trial strength of the vtc category correlate  with the hippocampal response?

	VTC & hippocampal masks come from freesurfer anat segmentation, need no cluster threshold.
	cluster-size threshold is needed for the localizer face vs. scene functional map (which voxels prefer which stimuli). 
	-> cluster threshold: how many neighboring voxels must be active together before i beleive it is not chance
	
	script:
	o makes brain mask
	o  measures noise smoothness
	o turns it into cluster sizes

	procedure
	-- stage 1: run with steps 1 and 2 active, step 3 commented out
	-- read acf numbers in the txt file output, replace in step 3
	-- stage 2: comment out steps 1 and 2, uncomment and run step 3
'''

# ======================
# Paths & Variables
# ======================
# Setting paths&vars so that the commands are easier to run
SUB=sub-021
FWHM=3.0 
PREPROC_DIR=/home/sfrai003/Mattfeld_PSB6351/derivatives/preproc_final/${SUB}
OUT_DIR=/home/sfrai003/Mattfeld_PSB6351/derivatives/clustsim_final/${SUB}
# created a new folder for this output^
ERRTS_DIR=${PREPROC_DIR}/tempfilt_afni_susan
REF=${PREPROC_DIR}/study_ref/${SUB}_ses-S1_task-ROI_loc_run-1_roi.nii.gz

mkdir -p ${OUT_DIR}
cd ${OUT_DIR} # this will put the outputs in the outdir!
# except for the err and out files, which are in the code dir

# -------- STEP 1: BRAIN MASK (RUN 1x) --------
# A.M. Notes
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Need to run the below line once:
#3dAutomask -prefix COMPLETE THIS LINE...WHAT ARE THE INPUTS, OUTPUTS,  INCLUDE AS A COMMENTED LINE WHY YOU ARE RUNNING THIS COMMAND
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Format to help me:
# 3dAutomask -prefix <output mask> <input dataset>
# Input: Study reference functional volume??
# Output: Binarized brain only mask.
# Why?: So 3dFWHMx and 3dClustSim only use voxels inside the brain. Air and skull are noise and distort smoothness, signal, etc.

#3dAutomask -prefix ${SUB}_mask_final.nii.gz ${REF}


# ------- STEP 2: Estimate Smoothness (ACF) for each run -------

# A.M. Notes
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~`
#3dFWHMx COMPLETE THIS LINE...WHAT INPUTS, OUTPUTS, FLAGS DO YOU NEED.  WHAT ARE YOU TRYING TO ACCOMPLISH WITH THIS LINE?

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
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

# Notes to help me:
# 3dFWHMx -mask <mask> -input <errts> -acf <name>
# Input: I am using the residual (err) time series from the model fit (1 per run)
# Goal: Measuring how spatially smooth it is using ACF model
# ACF = spatial autocorrelation function, how strongly neighboring voxels noise is correlated?? (distance) 

#3dFWHMx -mask ${SUB}_mask_final.nii.gz -input ${ERRTS_DIR}/_remlfit0/detrended_errts.nii.gz -ACF acf_final

# ---> final assignment output numbers: 0.639685  1.74029  6.43378

# ------- STEP 3: Cluster-Size Thresholds -------
# 3dclustSim: estiamtes probability of false positive clusters (so noise-only.
# simulate noise volume given ACF parameters (3)
# determining cluster size thresholds for fmri data, false positve rate control

3dClustSim -mask ${SUB}_mask_final.nii.gz -acf 0.639685 1.74029 6.43378 -prefix psb6351_clustsim_final.1D
