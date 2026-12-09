#!/usr/bin/env python 

# class specific info account = acc_psb6351
# class specific info qos = classroom

# CHANGE YOUR SBATCH ACCORDING TO YOUR ACCESS
#SBATCH --account acc_psb6351
#SBATCH --qos classroom
#SBATCH -o /home/amele052/Mattfeld_PSB6351/preproc_assignment/crash/preproc_o
#SBATCH -e /home/amele052/Mattfeld_PSB6351/preproc_assignment/crash/preproc_e

# for the SBATCH lines, I removed one that included the highmem-sapphirerapids, since running my SLURM job was rejected because of it (a stack overflow discussion
# board mentioned that it might have caused issues with the classroom qos, but I'm not sure). 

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
import nipype.algorithms.rapidart as rapidart
# For my final edits to this workflow, I will import Nipype's rapidart (for 11/23/26) as shown in line 29 ^^.


# list of subject ids
sids = ['sub-021']

# set working, base, and sink directories
base_dir = '/home/amele052/Mattfeld_PSB6351'
work_dir = '/home/amele052/Mattfeld_PSB6351/preproc_assignment'
sink_dir = os.path.join(base_dir, 'derivatives/preproc')
# removed fs_dir since I didn't use FreeSurfer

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

# Function for grabbing the first item in a list
def pickfirst(func):
    if isinstance(func, list):
        return func[0]
    else:
        return func

# Function for picking the best volume derived from a 
# list of outlier counts
def best_vol(outlier_count, middlebest):
    if middlebest == True:
        best_vol_num = int(np.ceil(len(outlier_count)/2)) #PICKING MIDDLE
    else:
        best_vol_num = outlier_count.index(min(outlier_count[:200]))
        if isinstance(best_vol_num, list):
            best_vol_num = best_vol_num[0]

    return best_vol_num

# Establish workflow and working directory
psb6351_wf = pe.Workflow(name='psb6351_wf')
psb6351_wf.base_dir = work_dir

# NODE 1: Subject iterable, re-create workflow for all subjects in list sids
subjID_infosource = pe.Node(IdentityInterface(fields=['subject_id']), name = 'subjID_infosource')
subjID_infosource.iterables = ('subject_id', sids)

# ---------------------------------------------------------------------------------------------------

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
                                        fmri_files='dset/%s/func/%s*.nii.gz',
                                        json_files='dset/%s/func/%s_*.json',
                                       )
datasource.inputs.template_args = info
datasource.inputs.sort_filelist = True
datasource.inputs.raise_on_empty = True
psb6351_wf.connect(subjID_infosource, 'subject_id', datasource, 'subject_id')
# ---------------------------------------------------------------------------------------------------

# NODE 3: Substitution function to be used with DataSink 
getsubs = pe.Node(Function(input_names=['subject_id'],
                           output_names=['subs'],
                           function=get_subs),
                  name='getsubs')
psb6351_wf.connect(subjID_infosource, 'subject_id', getsubs, 'subject_id')    

# ---------------------------------------------------------------------------------------------------
 
# NODE 4: Identify number of outliers in the
# first fMRI run (note applciation of pickfirst fxn)
id_outliers = pe.Node(afni.OutlierCount(),
                      name = 'id_outliers')
id_outliers.inputs.automask = True
id_outliers.inputs.legendre = True
id_outliers.inputs.polort = 4
id_outliers.inputs.out_file = 'outlier_file'
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), id_outliers, 'in_file')

# ---------------------------------------------------------------------------------------------------

# NODE 5: Pass outlier text file to this function to pick best volume
getbestvol = pe.Node(Function(input_names=['outlier_count', 'middlebest'],
                              output_names=['best_vol_num'],
                              function=best_vol),
                     name='getbestvol')
getbestvol.inputs.middlebest = False
psb6351_wf.connect(id_outliers, 'out_file', getbestvol, 'outlier_count')

# ---------------------------------------------------------------------------------------------------

# NODE 6: Use FSL tool to isolate/extract best volume
extractref = pe.Node(fsl.ExtractROI(t_size=1),
                     name = "extractref")
psb6351_wf.connect(getbestvol, 'best_vol_num', extractref, 't_min')
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), extractref, 'in_file')

# ---------------------------------------------------------------------------------------------------

# NODE 7: Motion correction node - NOTE Applying this before slicetimeing
volreg = pe.MapNode(afni.Volreg(),
                    iterfield=['in_file'],
                    name = 'volreg')
volreg.inputs.outputtype = 'NIFTI_GZ'
volreg.inputs.zpad = 4
psb6351_wf.connect(extractref, 'roi_file', volreg, 'basefile')
psb6351_wf.connect(datasource, 'fmri_files', volreg, 'in_file')

# NODE 7.1: Artifact Detect - Detects outliers in a functional imaging series. AKA, it finds outlier timepoints (vols) in fMRI imaging series
# caused by sudden head movement or signal spikes.

# 0.5mm FWD Threshold:
art_detect_05mm = pe.MapNode(rapidart.ArtifactDetect(),
                    iterfield=['realigned_files', 'realignment_parameters'],
                    name = 'art_detect_05mm')
art_detect_05mm.inputs.parameter_source = 'AFNI'
art_detect_05mm.inputs.norm_threshold = 0.5
art_detect_05mm.inputs.use_differences = [True, False]
art_detect_05mm.inputs.zintensity_threshold = 3
art_detect_05mm.inputs.mask_type = 'spm_global'
art_detect_05mm.plugin_args = {'sbatch_args': ('--account acc_psb6351 --qos classroom --mem=8G'), 'overwrite': True}   # <-- added memory since ART gave errors at the default
psb6351_wf.connect(volreg, 'out_file', art_detect_05mm, 'realigned_files')
psb6351_wf.connect(volreg, 'oned_file', art_detect_05mm, 'realignment_parameters')


# For final script: A single ART threshold of 0.5 mm was chosen (i.e., a stricter cutoff that better aligns with Power et al.'s scrubbing approach). 

# ---------------------------------------------------------------------------------------------------

# NODE 8: Get list of slice times from JSON files.
getslctime = pe.Node(Function(input_names=['json_file_list'],
                              output_names=['slctime_list'],
                              function=slc_time),
                     name='getslctime')
psb6351_wf.connect(datasource, 'json_files', getslctime, 'json_file_list')

# ---------------------------------------------------------------------------------------------------

# NODE 9: Slicetiming correction node - applied after motion correction
#         list of fMRI files must equal list of slice_timing derived from JSONs
tshifter = pe.MapNode(afni.TShift(),
                      iterfield=['in_file','slice_timing'],
                      name = 'tshifter')
tshifter.inputs.tr = '1.76'
tshifter.inputs.outputtype = 'NIFTI_GZ'
psb6351_wf.connect(volreg, 'out_file', tshifter, 'in_file')
psb6351_wf.connect(getslctime, 'slctime_list', tshifter, 'slice_timing')


# ---------------------------------------------------------------------------------------------------

# NODE 10: Coregistration and Skull-stripping using FSL BET/FSL FLIRT
#https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.preprocess.html 

# I will use FSL's flirt for coregistration! Attempted to follow the FSL documentation as seen in https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.preprocess.html#nipype.interfaces.fsl.preprocess.FLIRT 
# the coreg = pe.Node line creates the node itself, much like the extracted node from Node 6. Coreg input and output lines follow a similar template to what the nipype website above provided in their FSL FLIRT breakdown. psb6351_wf.connect line connects the input (in file; similar to what's seen in Node 7).  

skullstrip = pe.Node(fsl.BET(), name='skullstrip')
skullstrip.inputs.in_file = os.path.join(base_dir, 'dset/sub-021/anat/sub-021_run-01_T1w.nii.gz')
skullstrip.inputs.frac = 0.7
skullstrip.inputs.robust = True     
skullstrip.inputs.mask = True 
skullstrip.inputs.output_type = 'NIFTI_GZ'
skullstrip.plugin_args = {'sbatch_args': ('--account acc_psb6351 --qos classroom'), 'overwrite': True}


coreg = pe.Node(fsl.FLIRT(),
        name = 'coreg') 
coreg.inputs.dof = 6
coreg.inputs.output_type = 'NIFTI_GZ'
psb6351_wf.connect(extractref, 'roi_file', coreg, 'in_file') 
psb6351_wf.connect(skullstrip, 'out_file', coreg, 'reference')

# QUESTIONS TO ANSWER...

# Q1 - What does isotropic mean?
# Isotropic smoothing uses a Gaussian kernel with the same FWHM in all three axes (x, y, and z). In this assignment, I have applied a 6mm FWHM, meaning it will blur equally in all directions.


# Q2 - What are the pros and cons of isotropic spatial smoothing?
# The benefits of isotropic spatial smoothing is that it is effective at increasing signal clarity, improving SNR and data alignment. On the other hand, isotropic spatial smoothing can degrade spatial resolution since it blurs structural boundaries, and may drown out minor signals if the filter is too large. 


# AFNI has some cool tools to help control the final smoothness of your data
# Specifically 3dBlurToFWHM, this function will estimate your intrinsic smoothness and iteratively
# spatially blur up until it achieves a targeted smoothness

# Q3 - Why might this be good?  Are there any potential cons?
#3dBlurToFWHM is a good technique as it ensures that data end with the same smoothness, making comparisons consistent. That is, 3dBlurToFWHM serves as an "equalizer", smoothing fMRI data regardless of scanner typeor site. This technique would also improve the validity of Random Field Theory (RFT), which was discussed in this week's lecture on spatial and temporal smoothing! Assuming a baseline FWHM with a uniform smoothness makes statistical analyses more robust. Potential cons is that if a mask if used, any issues with the masks could negatively impact the data, producing artifacts if the mask is not properly aligned. It may also scale kernels across various voxels, making it much slower than basic Gaussian smoothing.


# FSL has some cool tools that help ensure that you spatially smooth like voxels
# This is FSL's SUSAN algorithm, this function will use intensities in voxels
# to constrain smoothing to like intensities (smooth only grey matter with grey matter)

# Q4 - Why might his be good? Cons (hint: begins with an 'e' and ends with 'ge' effects)?
#      How might the cons influence Gaussian Random Field Theory?
# SUSAN may be a good application to use since is preserves boundaries by averaging to local voxels with similar brightness, reducing noise while maintaining structural features. Its cons lie in potential edge effects, so the amount of smoothing is dependent on the area of the brain (i.e., smoothing is different in tissue boundaries vs. tissues themselves). These edge effects would influence Gaussian Random Field Theory (GRFT) since the theory assumes that smoothess is homogenous across the imaging itself. With a structure as complex as the brain, these irregular boundaries (and application of SUSAN) could cause data by the edges to get cut off, skewing threshold.



# Q5 - why is nearest neighbor interpolation correct here? What is nearest neighbor interpolation?
# Nearest neighbor interpolation assigns the value of an adjacent data point (or voxel), without blending. When transforming a 3D fMRI volume to a new space (such as MNI), nearest neighbor interpolation sumply grabs the value of a nearby voxel and replaces it. Here applying nearest neighbor interpolation would be correct since the brain mask is binary (i.e., 0 and 1), and applying this interpolation keeps it within this range. 


# In addition to the registration files, you can verify that it worked by visualizing the data, where you would look at your T1 reference and compare it to the tool of choice to see if the two align. Tools such as afni, fsleyes, and mango can be used for visualization. After opening the T1 image, lay one of the tools (e.g., mango or fsleyes) on top to see if the two match. You would have to save both the file and image (i.e., out_file, out_matrix_file through Datasink). 

# ---------------------------------------------------------------------------------------------------

# NODE 11: SPATIAL SMOOTHING USING FSL SMOOTH (based on https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.utils.html#nipype.interfaces.fsl.utils.Smooth)
smooth = pe.MapNode(fsl.Smooth(),
        iterfield=['in_file'],
        name='smooth')
smooth.inputs.fwhm = 6.0 
smooth.plugin_args = {'sbatch_args': ('--account acc_psb6351 --qos classroom --cpus-per-task=3'), 'overwrite': True}
psb6351_wf.connect(tshifter, 'out_file', smooth, 'in_file')

# To compare how smoothing kernels play a role in cluster size estimation for Monte Carlo simulations, I went and tweaked this file a bit. Instead of strictly setting my smoothing to 6mm,
# I created a list of iterables that should HOPEFULLY create 6 branches that iterate our fwhm over different mm values via smooth.iterables = ('fwhm' , [3, 5, 6, 8, 10, 12]).
# That way, I can now run 3dFWHMx AND 3dClustSim with these iterables and look at any differences in their outputs! Final script only focuses on 6mm for my methods paper.

# Now that the files for different kernel sizes has been created (for Week 13), I commented out my smooth.iterables line and replaced it with smooth.inputs.fwhm, setting it to 6mm. That'll require less time to run my job, while also preventing the creation of more files.

# ---------------------------------------------------------------------------------------------------
# I want you to add a node here to temporally filter the functional data --> should this be a mapnode or regular node?
# If the functional EPI data are resting state data I want you to implement a 
# bandpass filter. If the functional EPI data are task data I want you to implement
# a highpass filter.

# Q6 - why bandpass resting state but only highpass task EPI data?

# Goal is to remove slow drift and lowpass noises such as respiratory or cardiac signals; lowpass filter could remove real task-based signals, hence why only highpass task EPI data (getting rid of slow drift). 


# I want you to utilize either the FSL tools implementing fslmaths, what op_string flag would you need?
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.utils.html#nipype.interfaces.fsl.utils.ImageMaths
# You would use "-bptf", as shown below.


# For this step I would recommend utilizing AFNI's 3dDeconvolve paired with 3dREMLfit
# First using 3dDeconvolve you'll need to 
# define your legendre input as True and your number of polorts as an integer - try 7..
# you can also make the x1D_stop flag True as you don't need to run the 3dDeconvolve as 3dREMLfit does the heavy lifting here
# create another node for the 3dREMLfit passing the x1D matrix from the 3dDeconvolve node and save in your datasink the residuals
# https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.afni.model.html#nipype.interfaces.afni.model.Deconvolve


# NODE 12: TEMPORAL FILTERING

highpass = pe.MapNode(fsl.ImageMaths(op_string='-bptf 28.41 -1'),
                      iterfield=['in_file'],
                      name='highpass')
highpass.plugin_args = {'sbatch_args': ('--account acc_psb6351 --qos classroom --cpus-per-task=3'), 'overwrite': True}
psb6351_wf.connect(smooth, 'smoothed_file', highpass, 'in_file')

# Based on this nipype page (https://nipype.readthedocs.io/en/latest/api/generated/nipype.interfaces.fsl.maths.html), the first value after -bptf is the highpass sigma, in volume. Calculating sigma depends on the cutoff time (s), divided by 2*TR.

# I also chose a cutoff time of 100s--based on this week's discussion on spatial and temporal smoothing, the goal is to have cycle over 65-70s (anything less than that range would cause signal loss in lower frequencies), hence why I went for 100s.

# ---------------------------------------------------------------------------------------------------

# NODE FINAL: DataSink. Modify to save only the files you want at the completion of your workflow
datasink = pe.Node(nio.DataSink(), name="datasink")
datasink.inputs.base_directory = sink_dir
psb6351_wf.connect(subjID_infosource, 'subject_id', datasink, 'container')
psb6351_wf.connect(extractref, 'roi_file', datasink, 'study_ref')
psb6351_wf.connect(volreg, 'out_file', datasink, 'motion.@corrfile')
psb6351_wf.connect(volreg, 'oned_matrix_save', datasink, 'motion.@matrix')
psb6351_wf.connect(volreg, 'oned_file', datasink, 'motion.@par')
psb6351_wf.connect(skullstrip, 'out_file', datasink, 'skullstrip.@brain')
psb6351_wf.connect(skullstrip, 'mask_file', datasink, 'skullstrip.@mask')

psb6351_wf.connect(art_detect_05mm, 'outlier_files', datasink, 'art_05mm.@outliers')
psb6351_wf.connect(art_detect_05mm, 'statistic_files', datasink, 'art_05mm.@stats')
psb6351_wf.connect(art_detect_05mm, 'norm_files', datasink, 'art_05mm.@norm')
# ALSO for DataSink --> art_detect outputs! ^^ as for the output names, I went based off of Nipype's output section from the rapidart doc (https://nipype.readthedocs.io/en/latest/api/generated/nipype.algorithms.rapidart.html).
# The site also mentioned how these outputs come out (one file per  run), meaning my  MapNode should result in six of each (one per run). 

# Just the highpass-filtered data (i.e., what goes into 3dDeconvolve) is saved, similar to 'resids'.
highpass_sink = pe.Node(nio.DataSink(), name = "highpass_sink")
highpass_sink.inputs.base_directory = sink_dir
psb6351_wf.connect(subjID_infosource, 'subject_id', highpass_sink, 'container')
psb6351_wf.connect(getsubs, 'subs', highpass_sink, 'substitutions')
psb6351_wf.connect(highpass, 'out_file', highpass_sink, 'highpass.@file')

psb6351_wf.connect(getsubs, 'subs', datasink, 'substitutions')
psb6351_wf.connect(coreg, 'out_file', datasink, 'coreg.@out_file')
psb6351_wf.connect(coreg, 'out_matrix_file', datasink, 'coreg.@matrix')

psb6351_wf.config['execution']['use_relative_paths'] = True
psb6351_wf.config['execution']['crashdump_dir'] = '/home/amele052/Mattfeld_PSB6351/preproc_assignment/crash'
psb6351_wf.run(plugin='SLURM',
               plugin_args={'sbatch_args': ('--account acc_psb6351 --qos classroom'),
                            'overwrite':True})
