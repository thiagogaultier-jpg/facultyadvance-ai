"""
Synthetic RIS export + synthetic DICOM instances for FacultyAdvance AI.

Everything here is generated from a seeded RNG. There are no real patients,
no real faculty, no real institution data, and no PHI of any kind.
Run:  python generate_synthetic_ris.py
"""
import numpy as np, pandas as pd, datetime as dt, os
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid, CTImageStorage

SEED = 20261130
rng = np.random.default_rng(SEED)
OUT = os.path.dirname(os.path.abspath(__file__))
START = dt.datetime(2024, 1, 1)
MONTHS = 24

# ---------------------------------------------------------------- faculty
FACULTY = [
    # id, name, rank, track, subspecialty, exams/yr, clin%, res%, edu%, admin%, target rank
    ("F01", "A. Marchetti",  "Assistant Professor", "Multi-Mission Track", "Abdominal Imaging",      6500, 70, 10, 15,  5, "Associate Professor"),
    ("F02", "B. Okonkwo",    "Associate Professor", "Multi-Mission Track", "Neuroradiology",         6000, 65, 10, 15, 10, "Professor"),
    ("F03", "C. Lindqvist",  "Assistant Professor", "Tenure Track",        "Imaging AI / Physics",   1800, 20, 65, 10,  5, "Associate Professor"),
    ("F04", "D. Varela",     "Assistant Professor", "Multi-Mission Track", "Emergency Radiology",   11000, 90,  0,  5,  5, "Associate Professor"),
    ("F05", "E. Nakamura",   "Associate Professor", "Multi-Mission Track", "Cardiothoracic Imaging", 5000, 60, 15, 20,  5, "Professor"),
    ("F06", "F. Adeyemi",    "Assistant Professor", "Multi-Mission Track", "Breast Imaging",         7500, 75,  5, 10, 10, "Associate Professor"),
]
fac = pd.DataFrame(FACULTY, columns=[
    "faculty_id","faculty_name","current_rank","academic_track","subspecialty","target_exams_per_year",
    "pct_clinical","pct_research","pct_education","pct_administration","target_rank"])
fac["appointment_start"] = ["2019-07-01","2014-07-01","2021-07-01","2020-01-15","2013-07-01","2018-09-01"]
fac["protected_time_pct"] = fac.pct_research + fac.pct_education
fac["next_promotion_cycle"] = "2027-09-01"
# COM requires a Clinical Portfolio for a major patient-care assignment and an
# Educational Portfolio for a major teaching assignment; the area of claimed
# distinction decides which one the dossier must carry.
fac["distinction_area_sought"] = ["Teaching/Education","Teaching/Education","Research",
                                  "Patient Care","Teaching/Education","Patient Care"]
fac["com_portfolio_required"] = ["Educational","Educational","None",
                                 "Clinical","Educational","Clinical"]

# -------------------------------------------------------- exam generators
MIX = {
    "Abdominal Imaging":      [("CT","Abdomen/Pelvis",.45),("MR","Abdomen",.20),("US","Abdomen",.25),("CT","Chest/Abdomen/Pelvis",.10)],
    "Neuroradiology":         [("CT","Head",.35),("MR","Brain",.35),("MR","Cervical Spine",.12),("CT","Cervical Spine",.10),("CT","Head Angiography",.08)],
    "Imaging AI / Physics":   [("MR","Brain",.40),("CT","Chest",.30),("PT","Whole Body",.15),("MR","Knee",.15)],
    "Emergency Radiology":    [("CT","Head",.22),("CT","Abdomen/Pelvis",.22),("XR","Chest",.28),("CT","Chest Angiography",.10),("XR","Extremity",.18)],
    "Cardiothoracic Imaging": [("CT","Chest",.40),("CT","Coronary Angiography",.18),("MR","Heart",.12),("XR","Chest",.22),("CT","Chest Angiography",.08)],
    "Breast Imaging":         [("MG","Breast Screening",.55),("MG","Breast Diagnostic",.18),("US","Breast",.20),("MR","Breast",.07)],
}
LEXICON = {"Abdomen":"LI-RADS","Abdomen/Pelvis":"LI-RADS","Breast Screening":"BI-RADS","Breast Diagnostic":"BI-RADS",
           "Breast":"BI-RADS","Chest":"Lung-RADS","Prostate":"PI-RADS"}
WRVU = {("CT","Abdomen/Pelvis"):1.82,("CT","Chest/Abdomen/Pelvis"):2.49,("CT","Chest"):1.16,("CT","Head"):0.85,
        ("CT","Cervical Spine"):1.07,("CT","Head Angiography"):1.75,("CT","Chest Angiography"):1.75,
        ("CT","Coronary Angiography"):2.20,("MR","Brain"):1.60,("MR","Abdomen"):2.01,("MR","Cervical Spine"):1.60,
        ("MR","Heart"):2.35,("MR","Knee"):1.35,("MR","Breast"):1.90,("US","Abdomen"):0.81,("US","Breast"):0.74,
        ("XR","Chest"):0.22,("XR","Extremity"):0.18,("MG","Breast Screening"):0.70,("MG","Breast Diagnostic"):0.87,
        ("PT","Whole Body"):1.50}

rows = []
acc = 1_000_000
for _, f in fac.iterrows():
    n = int(f.target_exams_per_year * MONTHS / 12 * rng.uniform(0.93, 1.07))
    mix = MIX[f.subspecialty]
    probs = np.array([m[2] for m in mix]); probs = probs / probs.sum()
    pick = rng.choice(len(mix), size=n, p=probs)
    # ED reader works nights and weekends; everyone else mostly weekdays
    ed = f.subspecialty == "Emergency Radiology"
    for i in range(n):
        acc += 1
        mod, body, _ = mix[pick[i]]
        day = START + dt.timedelta(days=float(rng.integers(0, MONTHS * 30)))
        if not ed:
            while day.weekday() >= 5 and rng.random() < 0.9:
                day += dt.timedelta(days=1)
            hour = float(rng.normal(13, 3)); hour = min(max(hour, 7), 19)
        else:
            hour = float(rng.choice([rng.normal(10, 3), rng.normal(22, 4)], p=[0.45, 0.55]))
            hour = hour % 24
        exam_dt = day.replace(hour=int(hour), minute=int(rng.integers(0, 60)), second=0)
        shift = ("weekend" if exam_dt.weekday() >= 5 else
                 "night" if exam_dt.hour >= 22 or exam_dt.hour < 7 else
                 "evening" if exam_dt.hour >= 17 else "day")
        complex_ = bool(rng.random() < (0.35 if mod in ("MR", "PT") else 0.18))
        tat = float(rng.gamma(2.0, 28 if not complex_ else 48)) + (15 if shift == "night" else 0)
        final_dt = exam_dt + dt.timedelta(minutes=tat)
        resident = bool(rng.random() < (0.55 if f.pct_education >= 15 else 0.20))
        prelim_dt = exam_dt + dt.timedelta(minutes=float(rng.gamma(2.0, 14))) if resident else pd.NaT
        lex = LEXICON.get(body, "")
        rows.append(dict(
            accession=f"ACC-{acc}", study_instance_uid=f"1.2.826.0.1.3680043.10.{SEED}.{acc}",
            faculty_id=f.faculty_id, interpreting_radiologist=f.faculty_name,
            patient_id=f"SYN-{rng.integers(100000, 999999)}",
            patient_age=int(min(max(rng.normal(58, 17), 18), 95)),
            patient_sex=("F" if f.subspecialty == "Breast Imaging" else rng.choice(["F", "M"])),
            modality=mod, subspecialty=f.subspecialty, body_part=body,
            study_description=f"{mod} {body}" + (" WITH CONTRAST" if complex_ and mod in ("CT", "MR") else ""),
            exam_datetime=exam_dt.isoformat(timespec="seconds"),
            report_prelim_datetime=(prelim_dt.isoformat(timespec="seconds") if resident else ""),
            report_final_datetime=final_dt.isoformat(timespec="seconds"),
            turnaround_minutes=round(tat, 1),
            setting=("ED" if ed else str(rng.choice(["outpatient", "inpatient"], p=[0.72, 0.28]))),
            shift=shift, complexity=("complex" if complex_ else "routine"),
            wrvu=WRVU.get((mod, body), 1.0),
            structured_report=bool(rng.random() < (0.80 if lex else 0.35)),
            rads_lexicon=lex if (lex and rng.random() < 0.85) else "",
            resident_involved=resident,
            resident_id=(f"RES-{rng.integers(1, 25):02d}" if resident else ""),
            teaching_attestation=bool(resident and rng.random() < 0.92),
            peer_review_submitted=bool(rng.random() < 0.06),
            discrepancy_flag=bool(rng.random() < 0.012),
            teaching_file_contributed=bool(rng.random() < (0.004 if f.pct_education >= 15 else 0.001)),
            conference_presented=bool(rng.random() < 0.003),
        ))

ris = pd.DataFrame(rows).sort_values("exam_datetime").reset_index(drop=True)
ris["teaching_file_case_id"] = ["TF-%04d" % i if v else "" for i, v in enumerate(ris.teaching_file_contributed, 1)]

fac.to_csv(f"{OUT}/faculty.csv", index=False)
ris.to_csv(f"{OUT}/ris_exams.csv.gz", index=False, compression="gzip")

# ----------------------------------------------- synthetic DICOM instances
os.makedirs(f"{OUT}/dicom", exist_ok=True)
sample = ris.groupby("faculty_id", group_keys=False)[ris.columns.tolist()].apply(
    lambda g: g.sample(8, random_state=SEED)).reset_index(drop=True)
for _, r in sample.iterrows():
    fm = FileMetaDataset()
    fm.MediaStorageSOPClassUID = CTImageStorage
    fm.MediaStorageSOPInstanceUID = generate_uid()
    fm.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset(); ds.file_meta = fm
    ds.SOPClassUID = CTImageStorage
    ds.SOPInstanceUID = fm.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = r.study_instance_uid
    ds.SeriesInstanceUID = generate_uid()
    e = dt.datetime.fromisoformat(r.exam_datetime)
    ds.AccessionNumber = r.accession
    ds.PatientID = r.patient_id
    ds.PatientName = "SYNTHETIC^PHANTOM"
    ds.PatientSex = r.patient_sex
    ds.PatientAge = "%03dY" % r.patient_age
    ds.Modality = r.modality
    ds.StudyDescription = r.study_description
    ds.SeriesDescription = f"{r.body_part} series"
    ds.BodyPartExamined = r.body_part.split("/")[0].upper()[:16]
    ds.ProtocolName = r.study_description
    ds.StudyDate = e.strftime("%Y%m%d"); ds.StudyTime = e.strftime("%H%M%S")
    ds.SeriesDate = ds.StudyDate; ds.SeriesTime = ds.StudyTime
    ds.AcquisitionDateTime = e.strftime("%Y%m%d%H%M%S")
    ds.InstitutionName = "SYNTHETIC TEACHING HOSPITAL"
    ds.Manufacturer = "SYNTHETIC"; ds.StationName = "SYN-SCANNER-01"
    ds.ReferringPhysicianName = "SYNTHETIC^REFERRER"
    ds.PerformingPhysicianName = r.interpreting_radiologist.replace(". ", "^")
    ds.Rows = ds.Columns = 16
    ds.SamplesPerPixel = 1; ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16; ds.BitsStored = 16; ds.HighBit = 15; ds.PixelRepresentation = 0
    ds.PixelData = rng.integers(0, 2000, size=256, dtype=np.uint16).tobytes()
    ds.save_as(f"{OUT}/dicom/{r.accession}.dcm", enforce_file_format=True)

print(f"faculty.csv        {len(fac)} rows")
print(f"ris_exams.csv.gz   {len(ris):,} rows  ({ris.exam_datetime.min()[:10]} to {ris.exam_datetime.max()[:10]})")
print(f"dicom/             {len(sample)} synthetic instances")
