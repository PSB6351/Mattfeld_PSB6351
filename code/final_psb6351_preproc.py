#!/home/data/madlab/envs/psb6351_env/bin/python

# ================================================
# Final Script for PSB6351
# ================================================
'''
This script reflects my research question for this course's final assignment

OVERARCHING RESEARCH QUESTION -
( I later realized that this is similar to Dr.Mattfeld's implied research question, so see below for a secondary question )

    After a participant has learned what each abstract fixed trial "stands for"/predicts (face or a scene in the conditional trial),
    is there prospective activation of that category during the baseline trial that follows the fixed trial, even though no face or scene is shown?

TASK DESIGN & TESTING
    - Functional Localizer: blocks of faces, scenes, and numbers. Shows what face and scene activity look like in this participant's brain, respectively
    - Study Task: Each fixed trial (kaleidescope image shown between 2 object images, 3 seconds) has a correct object, and
                  that association leads to a face or a scene being correct in the conditional trial.
                  Most fixed trials are followed by a conditional trial. Some fixed trials are followed by a baseline trial (static, 5.5 s, simple judgement).
    - The idea is that any face/scene pattern found during that baseline trial may come from what the participant learned (prospective activation). 

PRIMARY ANALYSIS (CLASSIFIER)
    - A classifier is trained on the functional localizer: face versus scene blocks, ventral temporal cortex (FFA,PPA)
    - Classifier is tested on the study-task fixed trials that are followed by a baseline trial. These test trials are assigned a label based on
      the category that fixed trial would have predicted (face or scene).
    - Outcome: Is the classifier able to classify the study task's patterns of activation into the face vs. scene categories above chance? If so, this is
                potentially evidence of prospective activation

SECONDARY ANALYSIS 
(Wanted to flesh out the primary question and then go deeper)
    - for the same trials, does the strength of the category evidence in VTC correlate with the hippocampal patterns of activity/response on that trial?
    - I think this depends on the results of the primary analysis... if the classifer is at or below chance, this approach at trial-by-trial question is moot?

~ Reworded for my own understanding ~
Assuming the participant has acquired the association between fixed stimulus-object via trial and error, 
they then learn to correctly respond to the conditional trial based on the preceding fixed trial. 
IF they do a fixed trial and are expecting a conditional trial, having learned the association 
of whether the specific fixed trial has a correct response of face versus scene, BUT are instead shown a baseline trial,
the idea is that they will have been expecting the category, and perhaps the brain recreates that association, having similar
category-specific activity in the expected regions. 

'''

# CHANGE YOUR SBATCH ACCORDING TO YOUR ACCESS
#SBATCH --account acc_madlab
#SBATCH --partition highmem1-sapphirerapids
#SBATCH --qos highmem1
#SBATCH -o /scratch/madlab/Mattfeld_PSB6351/SF_final/crash/final_preproc_o
#SBATCH -e /scratch/madlab/Mattfeld_PSB6351/SF_final/crash/final_preproc_e

# ==============================================
# 1. SETTINGS (FINAL VERSION) 
# ==============================================

# Spatial smoothing: FSL SUSAN with 1 Kernel size (mm full-width-half-max)
FWHM = 3.0

# Repetition time in seconds
TR = 1.76 # from json sidecars!

# Number of Legendre polynomials for the temporal filtering
# Keeping 7 as recommended
POLORT = 7

# Framewise Displacement (FWD) threshold in mm for rapid art (artifact detection)
ART_NORM_THRESHOLD = 0.5

# Setting arguments for running here so I can just reference it alter
HPC_ARGS = {'sbatch_args': ('--partition highmem1-sapphirerapids --cpus-per-task=3 --mem=32G '
                            '--account acc_madlab --qos highmem1'),
            'overwrite': True}

# ===================
# 2. IMPORTS & DIRS 
# ===================
import os
from glob import glob

# Import new things that we'll need
import pandas as pd
import numpy as np
import nipype.interfaces.afni as afni
import nipype.interfaces.fsl as fsl
import nipype.interfaces.freesurfer as fs
from nipype.interfaces.utility import Function, IdentityInterface
import nibabel as nb
import json
import nipype.interfaces.io as nio
import nipype.pipeline.engine as pe 
import nipype.interfaces.utility as util
import nipype.algorithms.rapidart as ra

# List of subject id
sids = ['sub-021']
os.environ['FSLOUTPUTTYPE'] = 'NIFTI_GZ'
# Set working, base, and sink directories
# Changing to 'final' to not override class work
base_dir = '/home/sfrai003/Mattfeld_PSB6351'
work_dir = '/scratch/madlab/Mattfeld_PSB6351/SF_final'
sink_dir = os.path.join(base_dir, 'derivatives/preproc_final')
fs_dir = os.path.join(base_dir, 'derivatives/freesurfer')

# ----- Check -----
# -- SUSAN's brain mask uses Freesurfer aparc+aseg.mgz, so recon-all must have run
# -- Check to confirm prior to starting, hoping to avoid a silly crash!
for sid in sids:
    aparc_path = os.path.join(fs_dir, sid, 'mri', 'aparc+aseg.mgz')
    if not os.path.exists(aparc_path):
        raise FileNotFoundError('SUSAN needs %s but it does not exist. '
                                'Has recon-all finished for %s?' % (aparc_path, sid))


# ==================
# 3. HELPER FXs
# ==================

# Function for extracting slice timing info from fMRI json sidecars
def slc_time(json_file_list):
    import json
    slice_timing_list = []
    for curr_json in json_file_list:
        curr_json_data = open(curr_json)
        curr_func_metadata = json.load(curr_json_data)
        slice_timing_list.append(curr_func_metadata['SliceTiming'])

    return slice_timing_list

# Function for substitutions. Relevant for DataSink
def get_subs(subject_id):
    '''Produces Name Substitutions for Each Contrast'''
    subs = [('_subject_id_%s'%subject_id, '')]
    return subs

# The following two functions will be necessary
# for the spatial blurring/smoothing out of class work
# particularly if you intend to use the FSL SUSAN algorithm
# https://web.mit.edu/fsl_v5.0.10/fsl/doc/wiki/SUSAN.html
def getbtthresh(medianvals):
    """Get the brightness threshold for SUSAN."""
    return [0.75*val for val in medianvals]

def getusans(inlist):
    """Return the usans at the right threshold."""
    return [[tuple([val[0],0.75*val[1]])] for val in inlist]

# Function for grabbing aparc+aseg file from fssource node
def get_aparc_aseg(files):
    for name in files:
        if 'aparc+aseg' in name:
            return name
    raise ValueError('aparc+aseg.mgz not found')

# Function for grabbing the first item in a list
def pickfirst(func):
    if isinstance(func, list):
        return func[0]
    else:
        return func

# Function for picking the best volume derived from a list of outlier counts
# Chooses a reference volume (vol that all other vols will be aligned to during motion corr)
def best_vol(outlier_count, middlebest):
    import numpy as np
    counts = np.loadtxt(outlier_count)
    if middlebest == True:
        best_vol_num = int(np.ceil(len(counts)/2)) #PICKING MIDDLE
    else:
        best_vol_num = int(np.argmin(counts[:200])) # Volume w/ FEWEST outlier voxels among first 200 volumes
    return best_vol_num

# ==========================
# 4. WF & NODES 1-10
# ==========================

# Establish workflow and working directory
psb6351_wf = pe.Workflow(name='psb6351_wf_final')
psb6351_wf.base_dir = work_dir

# NODE 1: Subject iterable, re-create workflow for all subjects in list sids
subjID_infosource = pe.Node(IdentityInterface(fields=['subject_id']), name = 'subjID_infosource')
subjID_infosource.iterables = ('subject_id', sids)

# NODE 2: DataGrabber, currently collecting fMRI and JSON files
info = dict(
            fmri_files=[['subject_id', 'subject_id']],
            json_files=[['subject_id', 'subject_id']],
            )

datasource = pe.Node(nio.DataGrabber(infields=['subject_id'], outfields=list(info.keys())),
                     name='datasource')
datasource.inputs.template = '*'
datasource.inputs.base_directory = os.path.abspath(base_dir)
datasource.inputs.field_template = dict(
                                        fmri_files='dset/%s/ses-*/func/%s*.nii.gz',
                                        json_files='dset/%s/ses-*/func/%s_*.json',
                                       )
datasource.inputs.template_args = info
datasource.inputs.sort_filelist = True
datasource.inputs.raise_on_empty = True
psb6351_wf.connect(subjID_infosource, 'subject_id', datasource, 'subject_id')

# NODE 3: Substitution function to be used with DataSink 
getsubs = pe.Node(Function(input_names=['subject_id'],
                           output_names=['subs'],
                           function=get_subs),
                  name='getsubs')
psb6351_wf.connect(subjID_infosource, 'subject_id', getsubs, 'subject_id')    

# NODE 4: Identify number of outliers in the
#         first fMRI run (note applciation of pickfirst fxn)
id_outliers = pe.Node(afni.OutlierCount(),
                      name = 'id_outliers')
id_outliers.inputs.automask = True
id_outliers.inputs.legendre = True
id_outliers.inputs.polort = 4
id_outliers.inputs.out_file = 'outlier_file'
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), id_outliers, 'in_file')

# NODE 5: Pass outlier text file to this function to pick best volume
getbestvol = pe.Node(Function(input_names=['outlier_count', 'middlebest'],
                              output_names=['best_vol_num'],
                              function=best_vol),
                     name='getbestvol')
getbestvol.inputs.middlebest = False
psb6351_wf.connect(id_outliers, 'out_file', getbestvol, 'outlier_count')

# NODE 6: Use FSL tool to isolate/extract best volume
extractref = pe.Node(fsl.ExtractROI(t_size=1),
                     name = "extractref")
psb6351_wf.connect(getbestvol, 'best_vol_num', extractref, 't_min')
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), extractref, 'in_file')

# NODE 7: Motion correction node - NOTE Applying this before slicetimeing
volreg = pe.MapNode(afni.Volreg(),
                    iterfield=['in_file'],
                    name = 'volreg')
volreg.inputs.outputtype = 'NIFTI_GZ'
volreg.inputs.zpad = 4
psb6351_wf.connect(extractref, 'roi_file', volreg, 'basefile')
psb6351_wf.connect(datasource, 'fmri_files', volreg, 'in_file')

# NODE 8: Get list of slice times from JSON files.
getslctime = pe.Node(Function(input_names=['json_file_list'],
                              output_names=['slctime_list'],
                              function=slc_time),
                     name='getslctime')
psb6351_wf.connect(datasource, 'json_files', getslctime, 'json_file_list')

# NODE 9: Slicetiming correction node - applied after motion correction
#         list of fMRI files must equal list of slice_timing derived from JSONs
tshifter = pe.MapNode(afni.TShift(),
                      iterfield=['in_file','slice_timing'],
                      name = 'tshifter')
tshifter.inputs.tr = '1.76'
tshifter.inputs.outputtype = 'NIFTI_GZ'
psb6351_wf.connect(volreg, 'out_file', tshifter, 'in_file')
psb6351_wf.connect(getslctime, 'slctime_list', tshifter, 'slice_timing')


# NODE 10: Coregistration of functional to anatomical node
#          You can use what ever tool you want from what every software 
#          you want to use.  Exemplars include:
#          Freesurfer's boundary based regsitration = bbregister
#          FSL's = flirt
#          AFNI's = align_epi_anat.py
#          Reference the following webpage and the Interfaces Index
#          to determine what inputs and outputs are available
#          https://nipype.readthedocs.io/en/latest/
#          In addition to the registration files
#          How do you verify that it worked? What would you need to do?
#          What would you need to save?
#          To complete this assignment, you're going to have to add
#          a node here and modify your DataSink accordingly
#          depending on what tool you use you may need to also
#          modify the recon_all script and add a relevant directory
#          to your node (again...dependent on tool utilized).

# --> SF THOUGHTS
# -- Used Freesurfer's bbregister in the node below
# -- Verified by overlaying the registered functional image on the t1 
# -- structural using afni (or fsleyes), evaluate accuracy by checking if the boundaries line up
# -- Things that need to be saved include: registration file (.dat), transformed matrix, etc. 
# -- regarding SUSAN, the .dat file written is what is needed to move the
# -- t1w brain mask into epi space later!

# NODE 10: Coregistration of functional to anatomical node using freesurfer's bbregister
fs_register = pe.Node(fs.BBRegister(init='fsl'),
                      name ='fs_register')
fs_register.inputs.contrast_type = 't2'
fs_register.inputs.out_fsl_file = True
fs_register.inputs.subjects_dir = fs_dir
psb6351_wf.connect(subjID_infosource, 'subject_id', fs_register, 'subject_id')
psb6351_wf.connect(extractref, 'roi_file', fs_register, 'source_file')

# BIG NOTE: A lot of the steps that you'll start doing now require a
#           hefty amount of memory. Your nodes may crash without very
#           interpretable error messages (e.g., RuntimeError: subprocess exited with code -9.)
#           In nipype you can control how you allocate HPC resources
#           per node using similar syntax to below:
# smooth_median.plugin_args={'sbatch_args': ('--partition highmem1-sapphirerapids --cpus-per-task=3 --account acc_madlab --qos highmem1'), 'overwrite': True}
#           modify your code accordingly to excute without error


# NODE 11: SPATIAL SMOOTHING

# You have a couple of options here...
# If you want to smooth isotropically you can use either AFNI's 3dmerge or FSL's fslmath
# For AFNI's implementation within the context of nipype check out the following page:
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.afni.utils.html#nipype.interfaces.afni.utils.Merge
# For FSL's implementation within the context of nipype check out hte following page:
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.utils.html#nipype.interfaces.fsl.utils.Smooth

# QUESTIONS TO ANSWER...

# Q1 - What does isotropic mean?
# -- Isotropic means equally in all directions (x, y, z). So in this context, it would be smoothing using a uniform spherical kernel.

# Q2 - What are the pros and cons of isotropic spatial smoothing?
# -- Pros: increases SNR, increases clarity and data alignment.
# -- Cons: blurs distinct boundaries, possibly combining signals from different tissues (partial voluming) and
# -- reduces the spatial resolution of the data

# AFNI has some cool tools to help control the final smoothness of your data
# Specifically 3dBlurToFWHM, this function will estimate your intrinsic smoothness and iteratively
# spatially blur up until it achieves a targeted smoothness

# Q3 - Why might this be good?  Are there any potential cons?
# -- It calculates the itrinsic smoothness of the data first and then only adds the 
# -- smoothing needed to hit specific target fwhm. in the end, this standardizes
# -- smoothing across subjects.
# -- cons: computationally heavy, long time to run.

# If you intend to use AFNI's 3dBlurToFWHM check out hte following page:
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.afni.preprocess.html#nipype.interfaces.afni.preprocess.BlurToFWHM
# NOTE: If you elect to use this one be careful on how big you make your
# kernel as this process is iterative and can take some time
# FSL has some cool tools that help ensure that you spatially smooth like voxels
# This is FSL's SUSAN algorithm, this function will use intensities in voxels
# to constrain smoothing to like intensities (smooth only grey matter with grey matter)

# Q4 - Why might his be good? Cons (hint: begins with an 'e' and ends with 'ge' effects)? How might the cons influence Gaussian Random Field Theory?
# -- it would restrict smoothing to voxels with similar intensities, which preserves 
# -- functional and anatomical boundaries. however, it introduces *edge effects* at the sharp transitions between tissue types.
# -- this violates the GRF theory because that relies on the assumption that spatial smoothness is uniform across the image.
# -- basically, if smoothness is not uniform because of these edge effects, the cluster
# -- corrections that are based on GRF are then invalid...


# Why 3 mm as kernel size?
#  --> Voxels are 2 mm. A small kernel is important to keep a fine resolution for my research question, and it is enough to likely raise SNR a bit.
# --> Cluster correction threshold comes from measured ACF, which also provides support for the use of 3 mm as the kernel size.
# Why SUSAN?
# --> Ventral temporal cortex and hippocampus are near regions that cause signal issues (CSF, air, blood vessels, etc). Plain Gaussian approach would give
# --> uniform smoothness, averaging across tissue borders (leading to a lot of partial voluming). SUSAN avereages voxels of similar intensity so it
# --> offers a beneficial alternative to preserve the tissue borders.

# --------- SUSAN SMOOTHING ----------------
# --> SF NOTES
# -- SUSAN averages voxel with neighbors that are close in space and similar in
# -- intensity, so it smooths gray matter with gray and leaves tissue boundaries
# -- alone. It needs:
# --        - brightness threshold: nipype susan docs, above noise/below contrast
# --            of desired edges. see the getbtthresh helper fx (0.75*median)
# --        - usan image: image used to decide the 'similarity' aspect, using 
# --            mean func. see get usans fx (0.75*median)
# -- Basically I need a brain-only mask in EPI space, median brain intensity, & a mean EPI

# If you choose to use the FSL SUSAN approach, you'll need to add the following
# NODE 11.1 - FreeSurferSource node, define subjects_dir as the project's freesurfer directory
#          and define subject_id as the subject id
fssource = pe.Node(nio.FreeSurferSource(), name='fssource')
fssource.inputs.subjects_dir = fs_dir

# NODE 11.2 - You will need to make a brain only mask.  I'm going to guide you to use freesurfers aparc+aseg
#          To do this you'll use freesurfer's binarize function
#          binarizing all values in the aparc+aseg file that are greater than 0.5
#          For this node to work connect the fssource node and in the connection syntax
#          imbed the get_aparc_aseg function that is already defined for you above
#          Use this node to also dilate your brian only mask in T1w space by 1 voxel
fs_threshold = pe.Node(fs.Binarize(min=0.5, dilate=1, out_type='nii.gz'),
                        name='fs_threshold')

# NODE 11.3 - Now you have a brain only mask in T1w space...you need to move this into the
#          EPI space by applying the volume transform from T1w space into EPI space
#          NOTE: This step is best implemented if you used Freesurfer's BBREGISTER for coregistration
#          You have to define where you're going aka 'source_file' and what is moving aka 'target_file'
#          You have to pass the registration matrix file derived from your coregistration node
#          You also have to choose an interpolation...

# Q5 - why is nearest neighbor interpolation correct here? What is nearest neighbor interpolation?
# -- nearest neighbor interpolation resamples an image by assigning each new voxel 
# -- the exact value of the closest original value, without blending. here it would be
# -- correct because of transforming a binary mask. continuous interpolation methods
# -- would probably average out the edges into fractional decimals (partial voluming), which gets rid of the strict binary aspect.
warp_mask = pe.Node(fs.ApplyVolTransform(inverse=True, interp='nearest'),
                    name='warp_mask')
warp_mask.inputs.subjects_dir = fs_dir

# NODE 11.4 - Now use the mask that is in EPI space to mask the EPI image by voxels that only cover the brain
#          you can use FSL's fslmaths and the '-mas' flag to work here
mask_epi = pe.MapNode(fsl.ImageMaths(op_string='-mas', suffix='_mask'),
                        iterfield=['in_file'],
                        name='mask_epi')
mask_epi.plugin_args = HPC_ARGS

# NODE 11.5 - Get the median of your EPI data using FSL's fslmath with the following op_string = '-k %s -p 50'
median = pe.MapNode(fsl.ImageStats(op_string='-k %s -p 50'),
                    iterfield=['in_file'],
                    name='median')
median.plugin_args = HPC_ARGS

# NODE 11.6 - Get the mean of your EPI data using FSL's fslmath with the following op_string = '-Tmean'
meanfunc = pe.MapNode(fsl.ImageMaths(op_string='-Tmean', suffix='_mean'),
                        iterfield=['in_file'],
                        name='meanfunc')
meanfunc.plugin_args = HPC_ARGS

# NODE 11.7 - Use Nipype's util.Merge function to take in 2 inputs and horizontal stack the (aka., 'hstack')
#          Define your first input as the mean EPI from NODE 6 and your second input as the median EPI from NODE 5
merge_usans = pe.Node(util.Merge(2, axis='hstack'), name='merge_usans')

# NODE 11.8 - Now you have all you need to implement the SUSAN smooth node
#          Pass a list of variable smoothing kernel FWHM sizes, use a mapnode to iterate over them
#          What else needs to be in your iterfield?
# --> iterfield should include each input that is a list, which includes
# -- in_file, brightness_threshold, and usans.
# -- the mapnode is supposed to zip these three things together for each run!
smooth_susan = pe.MapNode(fsl.SUSAN(),
                            iterfield=['in_file', 'brightness_threshold', 'usans'],
                            name='smooth_susan')
smooth_susan.inputs.fwhm = FWHM # set at top
smooth_susan.plugin_args = HPC_ARGS


# 1. Build the mask (t1 -> epi space)
psb6351_wf.connect(subjID_infosource, 'subject_id', fssource, 'subject_id')
psb6351_wf.connect(fssource, ('aparc_aseg', get_aparc_aseg), fs_threshold, 'in_file')
psb6351_wf.connect(extractref, 'roi_file', warp_mask, 'source_file')
psb6351_wf.connect(fs_threshold, 'binary_file', warp_mask, 'target_file')
psb6351_wf.connect(fs_register, 'out_reg_file', warp_mask, 'reg_file')
# 2. Masked epi -> mean epi
psb6351_wf.connect(tshifter, 'out_file', mask_epi, 'in_file')
psb6351_wf.connect(warp_mask, 'transformed_file', mask_epi, 'in_file2')
psb6351_wf.connect(mask_epi, 'out_file', meanfunc, 'in_file')
# 3. Median inside the mask
psb6351_wf.connect(tshifter, 'out_file', median, 'in_file')
psb6351_wf.connect(warp_mask, 'transformed_file', median, 'mask_file')
# 4. (mean, median) pairs
psb6351_wf.connect(meanfunc, 'out_file', merge_usans, 'in1')
psb6351_wf.connect(median, 'out_stat', merge_usans, 'in2')
# 5. SUSAN!
psb6351_wf.connect(tshifter, 'out_file', smooth_susan, 'in_file')
psb6351_wf.connect(median, ('out_stat', getbtthresh), smooth_susan, 'brightness_threshold')
psb6351_wf.connect(merge_usans, ('out', getusans), smooth_susan, 'usans')

# NODE 12: RAPID ART OUTLIER DETECTION, ALL FUNC RUNS
# Looks at each run and flags bad volumes: motion and intensity
# Use tbese flagged volume numbers to correct model (ignores flagged values)
art = pe.MapNode(ra.ArtifactDetect(),
                iterfield=['realigned_files', 'realignment_parameters'],
                name='art') # zipped pairwise
art.inputs.parameter_source = 'AFNI' # consistent with file types!
art.inputs.use_norm = True
art.inputs.use_differences = [True, False]
art.inputs.zintensity_threshold = 3 # default
art.inputs.mask_type = 'file' # specifies a brain mask file, 0s and 1s
art.inputs.bound_by_brainmask = False # default
art.inputs.save_plot = True
art.inputs.plot_type = 'png'
art.inputs.norm_threshold = ART_NORM_THRESHOLD
art.plugin_args = HPC_ARGS

psb6351_wf.connect(volreg, 'out_file', art, 'realigned_files')
psb6351_wf.connect(volreg, 'oned_file', art, 'realignment_parameters')
# warp mask is single node, one brain mask, not per run but for all runs
psb6351_wf.connect(warp_mask, 'transformed_file', art, 'mask_file')

# NODE 13: TEMPORAL FILTERING OR SMOOTHING
# I want you to add a node here to temporally filter the functional data
# If the functional EPI data are resting state data I want you to implement a
# bandpass filter. If the functional EPI data are task data I want you to implement
# a highpass filter.

# Q6 - why bandpass resting state but only highpass task EPI data?
# -- in task fmri, the bold signal of interest happens at specific frequencies that
# -- are task evoked. a low pass filter may accidentally remove the actual task 
# -- signal. so we may opt for removing the slow scanner drift with high pass 
# -- filtering. 

# Input to temporal filtering: spatially smoothed data
temporal_src = smooth_susan

# I want you to utilize either the FSL tools implementing fslmaths, what op_string flag would you need?
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.utils.html#nipype.interfaces.fsl.utils.ImageMaths
# Or you can use AFNI's 3dBandpass function
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.afni.preprocess.html#nipype.interfaces.afni.preprocess.Bandpass
# If you use AFNI's tool and you only highpass filter, how do you set your fbot and ftop?
# If you are electing to use the Discrete Cosine Tranforms (DCTs) to statistically account for low frequency noise
# you'll need to run a regression model.
# For this step I would recommend utilizing AFNI's 3dDeconvolve paired with 3dREMLfit
# First using 3dDeconvolve you'll need to
# define your legendre input as True and your number of polorts as an integer - try 7..
# you can also make the x1D_stop flag True as you don't need to run the 3dDeconvolve as 3dREMLfit does the heavy lifting here
# create another node for the 3dREMLfit passing the x1D matrix from the 3dDeconvolve node and save in your datasink the residuals
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.afni.model.html#nipype.interfaces.afni.model.Deconvolve
#
# If you're feeling ambitious you can implement multiple approaches and compare/contrast them

# NODES FOR TEMPORAL FILTERING GO HERE !!!!!

# REGRESSION BASED DETRENDING: 3DDECONVOLVE & 3DREMLFIT
# -- Models the slow drift as a set of smooth functions (Legendre polynomials)..?
# -- Using 2 AFNI functions:
# --    - 3dDeconvolve : builds the design matrix (polynomial regressors)
# --        x1D_stop = True -> just write the matrix
# --    - 3dREMLfit : grabs matrix, fits it voxel by voxel with temporal auto-
# --        correlation and writes teh RESIDUALS (data - fitted drift)
deconvolve = pe.MapNode(afni.Deconvolve(),
                iterfield=['in_files'],
                name='deconvolve')
deconvolve.inputs.polort= POLORT
deconvolve.inputs.legendre = True
deconvolve.inputs.x1D = 'detrend.xmat.1D'
deconvolve.inputs.x1D_stop = True
deconvolve.inputs.num_stimts = 0
deconvolve.plugin_args = HPC_ARGS

remlfit = pe.MapNode(afni.Remlfit(),
                    iterfield=['in_files', 'matrix'],
                    name='remlfit')
remlfit.inputs.errts_file = 'detrended_errts.nii.gz'
remlfit.inputs.outputtype = 'NIFTI_GZ'
remlfit.inputs.num_threads = 3
remlfit.plugin_args = HPC_ARGS

# --> We should only fit the voxels inside the brain mask
remlfit.inputs.automask = True

# CONNECTIONS FOR TEMPORAL FILT
psb6351_wf.connect(temporal_src, 'smoothed_file', deconvolve, 'in_files')
psb6351_wf.connect(temporal_src, 'smoothed_file', remlfit, 'in_files')
psb6351_wf.connect(deconvolve, 'x1D', remlfit, 'matrix')

# =====================
# 5. DATASINKS
# =====================
# NODE FINAL: DataSink. Modify to save only the files you want at the completion of your workflow
datasink = pe.Node(nio.DataSink(), name="datasink")
datasink.inputs.base_directory = sink_dir
psb6351_wf.connect(subjID_infosource, 'subject_id', datasink, 'container')
psb6351_wf.connect(getsubs, 'subs', datasink, 'substitutions')
# motion corr, ref vol
psb6351_wf.connect(extractref, 'roi_file', datasink, 'study_ref')
psb6351_wf.connect(volreg, 'out_file', datasink, 'motion.@corrfile')
psb6351_wf.connect(volreg, 'oned_matrix_save', datasink, 'motion.@matrix')
psb6351_wf.connect(volreg, 'oned_file', datasink, 'motion.@par')
# coregistration
psb6351_wf.connect(fs_register, 'out_reg_file', datasink, 'register.@reg_file')
psb6351_wf.connect(fs_register, 'min_cost_file', datasink, 'register.@reg_cost')
psb6351_wf.connect(fs_register, 'out_fsl_file', datasink, 'register.@reg_fsl_file')
# susan quality: mask, mean
psb6351_wf.connect(warp_mask, 'transformed_file', datasink, 'susan_prep.@epimask')
psb6351_wf.connect(meanfunc, 'out_file', datasink, 'susan_prep.@meanfunc')
# spatially smoothed, temporal filtered
psb6351_wf.connect(smooth_susan, 'smoothed_file', datasink, 'smooth_susan.@smoothed')
psb6351_wf.connect(remlfit, 'errts_file', datasink, 'tempfilt_afni_susan.@errts')
psb6351_wf.connect(deconvolve, 'x1D', datasink, 'tempfilt_afni_susan.@x1D')
# artifact detection
psb6351_wf.connect(art, 'outlier_files', datasink, 'artifact_detect.@outliers')
psb6351_wf.connect(art, 'statistic_files', datasink, 'artifact_detect.@stats')
psb6351_wf.connect(art, 'norm_files', datasink, 'artifact_detect.@norm')
psb6351_wf.connect(art, 'intensity_files', datasink, 'artifact_detect.@intensity')
psb6351_wf.connect(art, 'plot_files', datasink, 'artifact_detect.@plots')

# =======================
# 6. RUN
# =======================

psb6351_wf.config['execution']['use_relative_paths'] = True
psb6351_wf.config['execution']['crashdump_dir'] = '/scratch/madlab/Mattfeld_PSB6351/SF_final/crash'
psb6351_wf.run(plugin='SLURM',
               plugin_args={'sbatch_args': ('--partition highmem1-sapphirerapids --account acc_madlab --qos highmem1'),
                            'overwrite':True})
