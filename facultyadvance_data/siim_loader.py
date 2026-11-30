#!/usr/bin/env python3
"""
siim_loader.py — load the FacultyAdvance synthetic study set into the SIIM
hackathon server and read it back.

Three modes:
  --dry-run   build every payload, validate it against the FHIR R5 spec, write it
              to ./out, and send nothing. Works without an API key.
  --upload    POST the FHIR transaction bundles and STOW-RS the DICOM instances.
              Idempotent: every resource is a conditional create keyed on a business
              identifier, so re-running after the server's 3:00 AM ET reset is safe
              and is in fact the intended Wednesday-morning ritual.
  --verify    count what is actually on the server right now (QIDO-RS + FHIR search).

The key is read from SIIM_API_KEY (put it in .env, and .env in .gitignore).
Never commit it: this repository is public.

Rate limits observed: 15 req/s with bursts to 40. We run at 12 req/s and honour
Retry-After on 429.
"""
import argparse, json, os, sys, time, uuid, threading, gzip
from collections import deque

import pandas as pd
import requests

BASE = "https://hackathon.siim.org"
FHIR_URL = f"{BASE}/fhir/"                # R5. The trailing slash matters: without it
                                           # the POST is redirected and downgraded to a GET,
                                           # and HAPI answers HAPI-0287.
DICOMWEB_URL = f"{BASE}/dicomweb"
RATE_PER_SEC = 12.0                        # under the documented 15/s
BUNDLE_ENTRIES = 100
STOW_BATCH = 8

SYS_FACULTY = "urn:facultyadvance:faculty-id"
SYS_PATIENT = "urn:facultyadvance:patient-id"
SYS_ACCESSION = "urn:facultyadvance:accession"

MODALITY_SYSTEM = "http://dicom.nema.org/resources/ontology/DCM"
DR_CATEGORY = {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074",
                           "code": "RAD", "display": "Radiology"}]}


# --------------------------------------------------------------- rate limiting
class RateLimiter:
    def __init__(self, per_sec):
        self.interval = 1.0 / per_sec
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if now < self.next_at:
                time.sleep(self.next_at - now)
                now = time.monotonic()
            self.next_at = now + self.interval


class SiimClient:
    def __init__(self, api_key, max_retries=5):
        if not api_key:
            raise SystemExit("SIIM_API_KEY is not set. Put it in .env (and .env in .gitignore).")
        self.s = requests.Session()
        self.s.headers.update({"apikey": api_key})
        self.limiter = RateLimiter(RATE_PER_SEC)
        self.max_retries = max_retries

    def request(self, method, url, **kw):
        for attempt in range(self.max_retries):
            self.limiter.wait()
            r = self.s.request(method, url, timeout=120, **kw)
            if r.status_code == 429:
                delay = float(r.headers.get("Retry-After", 2 ** attempt))
                print(f"  429, waiting {delay:.1f}s", flush=True)
                time.sleep(delay)
                continue
            if 500 <= r.status_code < 600 and attempt < self.max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            return r
        return r


# ------------------------------------------------------------------- the subset
def build_subset(data_dir, n_exams, patient_pool, seed=20261130):
    """Deterministic, reproducible slice of the synthetic RIS export.

    We keep the most recent exams so the demo talks about a current review period,
    and we remap patients onto a small pool so one patient can have several studies
    (and so we create thousands, not tens of thousands, of resources on a shared
    test server)."""
    ris = pd.read_csv(os.path.join(data_dir, "ris_exams.csv.gz"))
    fac = pd.read_csv(os.path.join(data_dir, "faculty.csv"))
    ris = ris.sort_values("exam_datetime")
    per_faculty = max(1, n_exams // len(fac))
    sub = (ris.groupby("faculty_id", group_keys=False)[ris.columns.tolist()]
              .apply(lambda g: g.tail(per_faculty))
              .reset_index(drop=True))
    # Force-include every exam that has a DICOM instance. Without this the FHIR
    # subset and the STOW-RS upload describe disjoint sets of studies, and the join
    # the whole architecture rests on — DICOM for acquisition, FHIR for attribution,
    # matched on accession — returns nothing.
    dicom_dir = os.path.join(data_dir, "dicom")
    if os.path.isdir(dicom_dir):
        have_dicom = {f[:-4] for f in os.listdir(dicom_dir) if f.endswith(".dcm")}
        missing = ris[ris.accession.isin(have_dicom - set(sub.accession))]
        if len(missing):
            sub = pd.concat([sub, missing], ignore_index=True)

    rng = __import__("numpy").random.default_rng(seed)
    pool = [f"SYN-POOL-{i:04d}" for i in range(patient_pool)]
    sub["patient_id"] = rng.choice(pool, size=len(sub))
    return sub.sort_values("exam_datetime").reset_index(drop=True), fac


# ------------------------------------------------------------- FHIR resource build
def fhir_dt(value):
    """FHIR dateTime requires a timezone offset whenever a time is present.
    The synthetic timestamps are naive; we declare them UTC."""
    v = str(value)
    if v.endswith("Z") or ("T" in v and ("+" in v[11:] or "-" in v[11:])):
        return v
    return v + "Z"


def practitioner_res(row):
    family = row.faculty_name.split(". ")[-1]
    given = row.faculty_name.split(".")[0]
    return {"resourceType": "Practitioner",
            "identifier": [{"system": SYS_FACULTY, "value": row.faculty_id}],
            "active": True,
            "name": [{"family": family, "given": [given], "text": row.faculty_name}]}


def patient_res(pid):
    return {"resourceType": "Patient",
            "identifier": [{"system": SYS_PATIENT, "value": pid}],
            "name": [{"family": "SYNTHETIC", "given": ["PHANTOM"]}],
            "active": True}


def ref_patient(pid):
    """Conditional reference. A urn:uuid placeholder only resolves inside the bundle
    that creates the target, so anything crossing a bundle boundary must be matched
    on its business identifier instead (HAPI-0541 otherwise)."""
    return {"reference": f"Patient?identifier={SYS_PATIENT}|{pid}"}


def ref_practitioner(fid):
    return {"reference": f"Practitioner?identifier={SYS_FACULTY}|{fid}"}


def ref_study(accession):
    return {"reference": f"ImagingStudy?identifier={SYS_ACCESSION}|{accession}"}


def imagingstudy_res(r, patient_ref, practitioner_ref):
    return {"resourceType": "ImagingStudy",
            "identifier": [
                {"system": SYS_ACCESSION, "value": r.accession,
                 "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203",
                                      "code": "ACSN"}]}},
                {"system": "urn:dicom:uid", "value": f"urn:oid:{r.study_instance_uid}"}],
            "status": "available",
            "subject": patient_ref,
            "started": fhir_dt(r.exam_datetime),
            # R5: modality is CodeableConcept[] (it was Coding[] in R4)
            "modality": [{"coding": [{"system": MODALITY_SYSTEM, "code": r.modality}]}],
            "description": r.study_description,
            "referrer": practitioner_ref,
            "numberOfSeries": 1,
            "series": [{"uid": f"{r.study_instance_uid}.1",
                        "modality": {"coding": [{"system": MODALITY_SYSTEM, "code": r.modality}]},
                        "description": f"{r.body_part} series",
                        "bodySite": {"concept": {"text": r.body_part}}}]}


def diagnosticreport_res(r, patient_ref, practitioner_ref, study_ref):
    res = {"resourceType": "DiagnosticReport",
           "identifier": [{"system": SYS_ACCESSION, "value": r.accession}],
           "status": "final",
           "category": [DR_CATEGORY],
           "code": {"text": r.study_description},
           "subject": patient_ref,
           "effectiveDateTime": fhir_dt(r.exam_datetime),
           "issued": fhir_dt(r.report_final_datetime),
           "performer": [practitioner_ref],
           "resultsInterpreter": [practitioner_ref],
           # R5: DiagnosticReport.study (it was .imagingStudy in R4)
           "study": [study_ref],
           "conclusion": f"Synthetic report for {r.study_description}."}
    return res


def build_bundles(sub, fac):
    """Three ordered groups of transaction bundles.

    Group 1 creates the Practitioners and Patients, group 2 the ImagingStudies,
    group 3 the DiagnosticReports. Every cross-resource link is a conditional
    reference on a business identifier, so a bundle never depends on a placeholder
    defined in another bundle, and the order guarantees each target already exists.
    Every entry is a conditional create, so re-running after the daily reset is safe.
    """
    groups = []

    people = [(practitioner_res(row), f"identifier={SYS_FACULTY}|{row.faculty_id}")
              for _, row in fac.iterrows()]
    people += [(patient_res(pid), f"identifier={SYS_PATIENT}|{pid}")
               for pid in sorted(sub.patient_id.unique())]
    groups.append(("people", people))

    studies = [(imagingstudy_res(r, ref_patient(r.patient_id), ref_practitioner(r.faculty_id)),
                f"identifier={SYS_ACCESSION}|{r.accession}") for r in sub.itertuples()]
    groups.append(("studies", studies))

    reports = [(diagnosticreport_res(r, ref_patient(r.patient_id),
                                     ref_practitioner(r.faculty_id), ref_study(r.accession)),
                f"identifier={SYS_ACCESSION}|{r.accession}") for r in sub.itertuples()]
    groups.append(("reports", reports))

    bundles, n_res = [], 0
    for label, items in groups:
        entries = []
        for res, cond in items:
            n_res += 1
            entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": res,
                            "request": {"method": "POST", "url": res["resourceType"],
                                        "ifNoneExist": cond}})
            if len(entries) >= BUNDLE_ENTRIES:
                bundles.append({"resourceType": "Bundle", "type": "transaction", "entry": entries})
                entries = []
        if entries:
            bundles.append({"resourceType": "Bundle", "type": "transaction", "entry": entries})
    return bundles, n_res


def validate(bundles):
    """Validate every resource against the FHIR R5 spec, offline."""
    from fhir.resources.bundle import Bundle
    n = 0
    for b in bundles:
        Bundle.model_validate(b)
        n += len(b["entry"])
    return n


# ------------------------------------------------------------------------ upload
def upload_fhir(client, bundles):
    ok = fail = 0
    for i, b in enumerate(bundles, 1):
        r = client.request("POST", FHIR_URL, json=b,
                           headers={"Content-Type": "application/fhir+json"})
        if r.status_code in (200, 201):
            ok += 1
        else:
            fail += 1
            print(f"  bundle {i}: HTTP {r.status_code} {r.text[:300]}", flush=True)
        if i % 5 == 0 or i == len(bundles):
            print(f"  {i}/{len(bundles)} bundles", flush=True)
    return ok, fail


def upload_dicom(client, dicom_dir):
    files = sorted(f for f in os.listdir(dicom_dir) if f.endswith(".dcm"))
    sent = 0
    for i in range(0, len(files), STOW_BATCH):
        batch = files[i:i + STOW_BATCH]
        boundary = uuid.uuid4().hex
        body = b""
        for fn in batch:
            with open(os.path.join(dicom_dir, fn), "rb") as fh:
                body += (f"--{boundary}\r\nContent-Type: application/dicom\r\n\r\n"
                         ).encode() + fh.read() + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        r = client.request("POST", f"{DICOMWEB_URL}/studies", data=body,
                           headers={"Content-Type":
                                    f'multipart/related; type="application/dicom"; boundary={boundary}'})
        if r.status_code in (200, 202):
            sent += len(batch)
        else:
            print(f"  STOW batch {i//STOW_BATCH + 1}: HTTP {r.status_code} {r.text[:300]}", flush=True)
    return sent, len(files)


def verify(client):
    """Count only OUR resources.

    The SIIM server is shared by every team at the event, so an unfiltered count
    returns everyone's data. Each search is scoped to the identifier system this
    project writes under."""
    scoped = [("Practitioner", SYS_FACULTY), ("Patient", SYS_PATIENT),
              ("ImagingStudy", SYS_ACCESSION), ("DiagnosticReport", SYS_ACCESSION)]
    print("FHIR counts (this project's resources only):")
    for rt, system in scoped:
        r = client.request("GET", f"{FHIR_URL}{rt}",
                           params={"identifier": f"{system}|", "_summary": "count"})
        total = r.json().get("total") if r.ok else f"HTTP {r.status_code}"
        print(f"  {rt:18s} {total}")
    r = client.request("GET", f"{DICOMWEB_URL}/studies", params={"limit": 100},
                       headers={"Accept": "application/dicom+json"})
    n = len(r.json()) if r.ok and r.content else f"HTTP {r.status_code}"
    print(f"QIDO-RS studies visible: {n}")


# -------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default="facultyadvance_data")
    ap.add_argument("--out", default="out")
    ap.add_argument("--exams", type=int, default=1000, help="total exams to upload")
    ap.add_argument("--patients", type=int, default=200, help="size of the synthetic patient pool")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--upload", action="store_true")
    g.add_argument("--verify", action="store_true")
    a = ap.parse_args()

    key = os.environ.get("SIIM_API_KEY", "")

    if a.verify:
        verify(SiimClient(key))
        return

    sub, fac = build_subset(a.data_dir, a.exams, a.patients)
    bundles, n_res = build_bundles(sub, fac)
    n_valid = validate(bundles)
    dicom_dir = os.path.join(a.data_dir, "dicom")
    n_dcm = len([f for f in os.listdir(dicom_dir) if f.endswith(".dcm")])

    print(f"exams in subset     {len(sub):,}")
    print(f"FHIR resources      {n_res:,} ({n_valid:,} validated against FHIR R5)")
    print(f"transaction bundles {len(bundles)}")
    print(f"DICOM instances     {n_dcm}")

    if a.dry_run:
        os.makedirs(a.out, exist_ok=True)
        for i, b in enumerate(bundles, 1):
            with open(os.path.join(a.out, f"bundle_{i:03d}.json"), "w") as fh:
                json.dump(b, fh, indent=1)
        biggest = max(len(json.dumps(b)) for b in bundles) / 1e6
        print(f"wrote {len(bundles)} bundles to {a.out}/  (largest {biggest:.2f} MB, limit 10 MB)")
        print("nothing was sent. Set SIIM_API_KEY and rerun with --upload.")
        return

    client = SiimClient(key)
    print("uploading FHIR…")
    ok, fail = upload_fhir(client, bundles)
    print(f"  {ok} bundles accepted, {fail} failed")
    print("uploading DICOM via STOW-RS…")
    sent, total = upload_dicom(client, dicom_dir)
    print(f"  {sent}/{total} instances accepted")
    verify(client)


if __name__ == "__main__":
    main()
