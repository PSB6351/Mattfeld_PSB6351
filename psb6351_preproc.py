#!/usr/bin/env python

# class specific info account = acc_psb6351
# class specific info qos = classroom

# CHANGE YOUR SBATCH ACCORDING TO YOUR ACCESS
#SBATCH --account acc_psb6351
#SBATCH --partition default-part
#SBATCH --qos classroom
#SBATCH -o /scratch/classroom/psb6351/mali092/Mattfeld_PSB6351/crash/preproc_o
#SBATCH -e /scratch/classroom/psb6351/mali092/Mattfeld_PSB6351/crash/preproc_e

## Import Libraries
import os
from glob import glob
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

# SUBJECT AND DIRECTORY CONFIGURATION
subject_id = 'sub-021'

base_dir = '/home/mali092/Mattfeld_PSB6351'
work_dir = '/scratch/classroom/psb6351/mali092/Mattfeld_PSB6351'
sink_dir = os.path.join(base_dir, 'derivatives/preproc')

# HELPER FUNCTIONS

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

# Calculate the SUSAN brightness threshold as 75% of the median functional image intensity.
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

def best_vol(outlier_count):
    import numpy as np

    outliers = np.loadtxt(outlier_count).reshape(-1)
    best_vol_num = int(np.argmin(outliers[:200]))

    return best_vol_num

# Establish workflow and working directory
psb6351_wf = pe.Workflow(name='psb6351_wf')
psb6351_wf.base_dir = work_dir

# NODE 1: SUBJECT IDENTIFICATION

subjID_infosource = pe.Node(IdentityInterface(fields=['subject_id']), name = 'subjID_infosource')
subjID_infosource.inputs.subject_id = subject_id

# NODE 2: DATA COLLECTION

# Collect functional MRI images and corresponding JSON files.

info = dict(
            fmri_files=[['subject_id', 'subject_id']],
            json_files=[['subject_id', 'subject_id']],
           )

datasource = pe.Node(nio.DataGrabber(infields=['subject_id'], outfields=list(info.keys())),
                     name='datasource')
datasource.inputs.template = '*'
datasource.inputs.base_directory = os.path.abspath(base_dir)
datasource.inputs.field_template = dict(
                                        fmri_files='dset/%s/ses-S1/func/%s*.nii.gz',
                                        json_files='dset/%s/ses-S1/func/%s_*.json',
                                       )
datasource.inputs.template_args = info
datasource.inputs.sort_filelist = True
datasource.inputs.raise_on_empty = True
psb6351_wf.connect(subjID_infosource, 'subject_id', datasource, 'subject_id')

# NODE 3: DATASINK SUBSTITUTIONS 

getsubs = pe.Node(Function(input_names=['subject_id'],
                           output_names=['subs'],
                           function=get_subs),
                  name='getsubs')
psb6351_wf.connect(subjID_infosource, 'subject_id', getsubs, 'subject_id')    

# NODE 4: OUTLIER IDENTIFICATION

# Calculate the fraction of outlier voxels in each volume of the first functional run using AFNI 3dToutcount.

id_outliers = pe.Node(afni.OutlierCount(),
                      name = 'id_outliers')
id_outliers.inputs.automask = True
id_outliers.inputs.legendre = True
id_outliers.inputs.polort = 4
id_outliers.inputs.out_file = 'outlier_file'
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), id_outliers, 'in_file')

# NODE 5: REFERENCE VOLUME SELECTION

# Select a low-artifact volume to provide a common reference for motion correction and functional-anatomical registration.

getbestvol = pe.Node(Function(input_names=['outlier_count'],
                              output_names=['best_vol_num'],
                              function=best_vol),
                     name='getbestvol')

psb6351_wf.connect(id_outliers, 'out_file', getbestvol, 'outlier_count')

# NODE 6: REFERENCE VOLUME EXTRACTION

# Extract the selected reference volume using FSL ExtractROI.

extractref = pe.Node(fsl.ExtractROI(t_size=1),
                     name = "extractref")
psb6351_wf.connect(getbestvol, 'best_vol_num', extractref, 't_min')
psb6351_wf.connect(datasource, ('fmri_files', pickfirst), extractref, 'in_file')

# NODE 7: MOTION CORRECTION

# Align all functional volumes to the common reference using AFNI 3dVolreg.
# Save motion parameters for subsequent statistical modeling.

volreg = pe.MapNode(afni.Volreg(),
                    iterfield=['in_file'],
                    name = 'volreg')
volreg.inputs.outputtype = 'NIFTI_GZ'
volreg.inputs.zpad = 4
psb6351_wf.connect(extractref, 'roi_file', volreg, 'basefile')
psb6351_wf.connect(datasource, 'fmri_files', volreg, 'in_file')

# NODE 8: SLICE TIMING INFORMATION

# Extract slice acquisition times for each functional run from json files.

getslctime = pe.Node(Function(input_names=['json_file_list'],
                              output_names=['slctime_list'],
                              function=slc_time),
                     name='getslctime')
psb6351_wf.connect(datasource, 'json_files', getslctime, 'json_file_list')

# NODE 9: SLICE TIMING CORRECTION

# Correct temporal differences in slice acquisition using AFNI 3dTshift with a TR of 1.76 seconds.
# list of fMRI files must equal list of slice_timing derived from JSONs

tshifter = pe.MapNode(afni.TShift(),
                      iterfield=['in_file','slice_timing'],
                      name = 'tshifter')
tshifter.inputs.tr = '1.76'
tshifter.inputs.outputtype = 'NIFTI_GZ'
psb6351_wf.connect(volreg, 'out_file', tshifter, 'in_file')
psb6351_wf.connect(getslctime, 'slctime_list', tshifter, 'slice_timing')

# NODE 10: FUNCTIONAL-ANATOMICAL REGISTRATION

# Register the functional reference image to the anatomical image using FreeSurfer boundary-based registration.
# FSL is used to initialize the registration.


bbregister = pe.Node(fs.BBRegister(),
                     name = 'bbregister')

bbregister.inputs.subjects_dir = '/home/mali092/Mattfeld_PSB6351/derivatives/freesurfer'
bbregister.inputs.contrast_type ='bold'
bbregister.inputs.init ='fsl'
bbregister.inputs.registered_file = True

psb6351_wf.connect(subjID_infosource, 'subject_id', bbregister, 'subject_id')

psb6351_wf.connect(extractref, 'roi_file', bbregister,'source_file')

# NODE 11:  FREESURFER ANATOMICAL SEGMENTATION

#  Retrieve the participant's FreeSurfer anatomical segmentation.

fssource = pe.Node(nio.FreeSurferSource(),
                   name='fssource')
fssource.inputs.subjects_dir = '/home/mali092/Mattfeld_PSB6351/derivatives/freesurfer'

psb6351_wf.connect(subjID_infosource, 'subject_id', fssource, 'subject_id')

# NODE 12: BRAIN MASK GENERATION

# Binarize the aparc+aseg segmentation to create a brain mask.
# Dilate the mask by one voxel to preserve boundary voxels.

binarize = pe.Node(fs.Binarize(),
    name='binarize'
)

binarize.inputs.min = 0.5
binarize.inputs.dilate = 1

psb6351_wf.connect(fssource,
    ('aparc_aseg', get_aparc_aseg),
    binarize,
    'in_file'
)

# NODE 13:TRANSFORM BRAIN MASK TO FUNCTIONAL SPACE

# Transform the anatomical brain mask into EPI space.
# Nearest-neighbor interpolation preserves binary mask values.

transform_mask = pe.Node(fs.ApplyVolTransform(),
                         name = 'transform_mask')
transform_mask.inputs.inverse = True
transform_mask.inputs.interp = 'nearest'
transform_mask.inputs.transformed_file = 'aparc_aseg_mask_epi.nii.gz'

psb6351_wf.connect(extractref, 'roi_file', transform_mask, 'source_file')
psb6351_wf.connect(binarize, 'binary_file', transform_mask, 'target_file')
psb6351_wf.connect(bbregister, 'out_reg_file', transform_mask, 'reg_file')

# NODE 14: FUNCTIONAL BRAIN MASKING

# Apply the brain mask to each functional run to exclude non-brain voxels from subsequent processing.

maskfunc = pe.MapNode(fsl.ApplyMask(),
                      iterfield=['in_file'],
                      name = 'maskfunc')
psb6351_wf.connect(tshifter, 'out_file', maskfunc, 'in_file')

psb6351_wf.connect(transform_mask, 'transformed_file', maskfunc, 'mask_file')

# NODE 15: MEDIAN FUNCTIONAL INTENSITY

# Calculate median intensity within the brain mask for determining the SUSAN brightness threshold.

median_epi = pe.MapNode(
    fsl.ImageStats(op_string='-k %s -p 50'),
    iterfield=['in_file'],
    name='median_epi'
)

psb6351_wf.connect(maskfunc, 'out_file', median_epi, 'in_file')
psb6351_wf.connect(transform_mask, 'transformed_file', median_epi, 'mask_file')

# NODE 16: MEAN FUNCTIONAL IMAGE

# Calculate the temporal mean image for each functional run.

mean_epi = pe.MapNode(
    fsl.MeanImage(dimension='T'),
    iterfield=['in_file'],
    name='mean_epi'
)

psb6351_wf.connect(maskfunc, 'out_file', mean_epi, 'in_file')

# NODE 17: PREPARE SUSAN INPUTS

# Combine the mean functional images and median intensities to generate the USAN inputs for spatial smoothing.

merge = pe.Node(
    util.Merge(2, axis='hstack'),
    name='merge')

psb6351_wf.connect(mean_epi, 'out_file', merge, 'in1')
psb6351_wf.connect(median_epi, 'out_stat', merge, 'in2')

# NODE 18: SPATIAL SMOOTHING

# Apply spatial smoothing using FSL SUSAN.
# SUSAN uses local intensity similarities to reduce noise while limiting smoothing across intensity boundaries.
# A 4 mm FWHM kernel is selected to preserve spatial specificity within the relatively localized FFA and PPA regions of interest while improving signal-to-noise ratio.

susan = pe.MapNode(
    fsl.SUSAN(),
    iterfield=['in_file', 'brightness_threshold', 'usans'],
    name='susan')

susan.inputs.fwhm = 4.0

psb6351_wf.connect(maskfunc, 'out_file', susan, 'in_file')
psb6351_wf.connect(median_epi,
    ('out_stat', getbtthresh),
    susan,'brightness_threshold')

psb6351_wf.connect(merge,
    ('out', getusans),
    susan,'usans')


# NODE 19: TEMPORAL FILTERING

# Apply high-pass temporal filtering to reduce slow-frequency fluctuations while preserving task-related BOLD responses.
# Nominal high-pass cutoff = 100 seconds.
# Sigma = 100 / (2 * 1.76) = 28.41 volumes.
# The -1 disables low-pass filtering.
# Spatially smoothed and temporally filtered images are saved separately for subsequent statistical analysis.

temporal_filter = pe.MapNode(fsl.ImageMaths(),
    iterfield=['in_file'],
    name='temporal_filter')

temporal_filter.inputs.op_string = '-bptf 28.41 -1'
temporal_filter.inputs.suffix = '_tempfilt'

psb6351_wf.connect(susan, 'smoothed_file',temporal_filter, 'in_file')



# NODE 20: ARTIFACT DETECTION

# Identify volumes with excessive motion or global intensity fluctuations using Nipype RapidArt.
# Motion displacement thresholds of 1.0 mm and 0.5 mm are evaluated separately for each functional run.
# The global intensity Z-score threshold is set to 3.0.


from nipype.algorithms.rapidart import ArtifactDetect

# Motion artifact detection at 1 mm
art_1mm = pe.MapNode(ArtifactDetect(
        parameter_source='AFNI',
        use_norm=True,
        use_differences=[True, False],
        norm_threshold=1.0,
        zintensity_threshold=3.0,
        mask_type='thresh',
        mask_threshold=0.1),
    iterfield=['realigned_files', 'realignment_parameters'],
    name='art_1mm')

psb6351_wf.connect(volreg, 'out_file', art_1mm, 'realigned_files')
psb6351_wf.connect(volreg, 'oned_file', art_1mm, 'realignment_parameters')

# Motion artifact detection at 0.5 mm
art_05mm = pe.MapNode(ArtifactDetect(
        parameter_source='AFNI',
        use_norm=True,
        use_differences=[True, False],
        norm_threshold=0.5,
        zintensity_threshold=3.0,
        mask_type='thresh',
        mask_threshold=0.1),
    iterfield=['realigned_files', 'realignment_parameters'],
    name='art_05mm')

psb6351_wf.connect(volreg, 'out_file',art_05mm, 'realigned_files')
psb6351_wf.connect(volreg, 'oned_file',art_05mm, 'realignment_parameters')



# NODE FINAL: DATASINK
datasink = pe.Node(nio.DataSink(), name="datasink")
datasink.inputs.base_directory = sink_dir
psb6351_wf.connect(subjID_infosource, 'subject_id', datasink, 'container')
psb6351_wf.connect(extractref, 'roi_file', datasink, 'study_ref')
psb6351_wf.connect(volreg, 'out_file', datasink, 'motion.@corrfile')
psb6351_wf.connect(volreg, 'oned_matrix_save', datasink, 'motion.@matrix')
psb6351_wf.connect(volreg, 'oned_file', datasink, 'motion.@par')
psb6351_wf.connect(getsubs, 'subs', datasink, 'substitutions')
psb6351_wf.connect(bbregister, 'out_reg_file', datasink ,'coreg.@reg')
psb6351_wf.connect(bbregister, 'registered_file', datasink, 'coreg.@registered')
psb6351_wf.connect(transform_mask, 'transformed_file', datasink, 'coreg.@mask')
psb6351_wf.connect(maskfunc, 'out_file', datasink, 'func.@mask')
psb6351_wf.connect(susan,'smoothed_file',datasink,'func.@smoothed')
psb6351_wf.connect(temporal_filter, 'out_file', datasink, 'func.@tempfilt')
psb6351_wf.connect(art_1mm, 'norm_files', datasink, 'artifacts.threshold_1mm.@norm')
psb6351_wf.connect(art_1mm, 'outlier_files', datasink, 'artifacts.threshold_1mm.@outliers')
psb6351_wf.connect(art_1mm, 'statistic_files', datasink, 'artifacts.threshold_1mm.@stats')
psb6351_wf.connect(art_1mm, 'plot_files', datasink, 'artifacts.threshold_1mm.@plots')
psb6351_wf.connect(art_1mm, 'intensity_files',datasink, 'artifacts.threshold_1mm.@intensity')
psb6351_wf.connect(art_05mm, 'norm_files', datasink, 'artifacts.threshold_05mm.@norm')
psb6351_wf.connect(art_05mm, 'outlier_files', datasink, 'artifacts.threshold_05mm.@outliers')
psb6351_wf.connect(art_05mm, 'statistic_files', datasink, 'artifacts.threshold_05mm.@stats')
psb6351_wf.connect(art_05mm, 'plot_files',datasink, 'artifacts.threshold_05mm.@plots')
psb6351_wf.connect(art_05mm, 'intensity_files',datasink, 'artifacts.threshold_05mm.@intensity')


psb6351_wf.config['execution']['use_relative_paths'] = True
psb6351_wf.config['execution']['crashdump_dir'] = '/scratch/classroom/psb6351/mali092/Mattfeld_PSB6351/ATM/crash'
psb6351_wf.run(plugin='SLURM',
               plugin_args={'sbatch_args': ('--partition default-part --account acc_psb6351 --qos classroom --mem=8G'),
                            'overwrite':True})
