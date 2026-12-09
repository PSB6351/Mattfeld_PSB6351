#!/bin/bash

#SBATCH -J psb6351_dcm_convert
#SBATCH -o /home/amele052/Mattfeld_PSB6351/code/conversion/out_dcm
#SBATCH -e /home/amele052/Mattfeld_PSB6351/code/conversion/err_dcm
#SBATCH --qos classroom
#SBATCH --account acc_psb6351

# DICOM --> BIDS via heudiconv with my heuristic (code/heuristic.py).
heudiconv -d '/home/amele052/Mattfeld_PSB6351/sourcedata/Mattfeld_REVL-000-vCAT-{subject}-S1/*/*/*/*/*/*' -b --minmeta -s 021 -c dcm2niix -f /home/amele052/Mattfeld_PSB6351/code/heuristic.py --overwrite -o /home/amele052/Mattfeld_PSB6351/dset
