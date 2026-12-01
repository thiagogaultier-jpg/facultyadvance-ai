# FacultyAdvance AI

**The clinical and teaching evidence a radiologist needs for promotion already exists in the
PACS and the RIS. This reads it out over DICOMweb and FHIR, checks it against the College of
Medicine's own required portfolio, and cites the passage behind every expectation.**

Built for the RSNA 2026 Vibe Coding Hackathon.

---

## The problem, in the institution's own paperwork

The University of Florida College of Medicine requires a **Clinical Portfolio** from any
faculty member with a major patient-care assignment, and an **Educational Portfolio** from
anyone claiming distinction in teaching. Two things make those very hard for a radiologist
to fill, and both are documented rather than asserted:

**The route the institution provides for clinical data is a Word form.** It is titled
*Request for Tenure/Promotion Billing History*, is completed and e-mailed to a business
analytics team, and asks for a date range, a deadline, place-of-service filters, a CPT code
range, a diagnosis code range and patient origin. The quantities it offers to track are
clinic visits, surgical procedures and new patient referrals. None of those describe
radiology. A radiologist's output is interpretations recorded in the PACS and the RIS; the
data path on offer is billing-derived, encounter-shaped, manual, and queued behind another
team.

**The Clinical Portfolio template excuses radiologists from one of its own elements.** Under
*Clinical referrals* it notes that faculty in hospital-based practices — naming radiologists
explicitly — need not complete it. The template knows it fits the specialty poorly, and the
remedy it offers is omission.

So the dossier under-represents exactly the work academic radiology departments depend on
most: case volume and complexity, subspecialty mix, night and weekend coverage,
structured-reporting and RADS lexicon adoption, resident supervision and teaching
attestations, peer-review participation, cases contributed to the teaching file. All of it
exists and is machine-readable. None of it reaches the portfolio.

This is a radiology problem before it is an academic-administration one. No other discipline
has a PACS.

---

## What it does

Four layers, each answering a different part of the dossier, each declaring what it cannot
answer.

### 1. Imaging evidence — over the standard interfaces

The portfolio is assembled by **querying imaging systems**, not by reading files off a disk.
A synthetic study set is uploaded to the SIIM hackathon server and read back through
**DICOMweb (QIDO-RS)** for acquisition facts and **FHIR R5** (`ImagingStudy`,
`DiagnosticReport`, `Practitioner`) for attribution — who interpreted the study. A RIS export
supplies what no imaging archive carries: resident involvement and teaching attestation,
structured-report use, RADS lexicon, peer review, turnaround, shift.

That split is not cosmetic. DICOM is authoritative for what the scanner did and when; it
cannot tell you who read the study. Building to the split is what makes the architecture
transfer to a real deployment rather than to a tidy CSV.

### 2. Policy — retrieval with verbatim citations

**471 passages across 14 documents**, indexed with BM25 and returned verbatim with the
document they came from. Deterministic on purpose: no embedding service, no network call and
no model sits in the retrieval path, because on demo day the thing that must not fail is the
citation, and a citation is only worth something if it is the actual text of the actual
document.

Retrieval is scoped to the **rank transition and the academic track**, because the COM states
its criteria per step and per track. Without that scoping the system cites the
Associate-to-Full criteria at a candidate going from Assistant to Associate, and Tenure Track
criteria at a Multi-Mission candidate.

Three tiers: the university regulation and the Provost's current-cycle guidelines; the
College of Medicine guidelines and portfolio templates; and the peer-reviewed literature on
what academic radiology expects, which answers "is this just how one university does it?".

### 3. Scholarly record — no CV required

Identity comes from **ORCID**, the only disambiguated handle a radiologist has. A name search
on PubMed for a common surname merges several people's work into one record, and a dossier
built on that is worse than no dossier. From an ORCID iD the system builds the publication
and presentation elements and reports PubMed's own count beside ORCID's, because the gap
between them measures how well the iD is tagged, not an error.

ORCID linking is not our preference. NIH made it mandatory for senior personnel in May 2026.

Counting works, though, says almost nothing. **Who led them, and when, says a great deal**, so
every DOI on the ORCID record is resolved against **Crossref** for the deposited author list,
the citation count and the venue. That yields the three figures a promotion committee actually
reads — first, last and middle authorship; citations and an h-index; how much of the record
falls in the last five years and how much of *that* is first or last author — plus
**NIH RePORTER** for federally administered research support. Authorship is matched on a
publisher-deposited ORCID iD where one exists and on family name where it does not, and the
two counts are reported separately rather than blended.

Four boundaries travel with those numbers, in the interface and not only in this file.
Crossref counts only references its members deposited, so the citation total is a floor and is
below the Scopus or Web of Science figure for the same work. The h-index is shown because
promotion packets carry one, not because it measures the worth of a body of work. RePORTER
holds no foundation, society, industry, intramural or non-US award, so an empty result is a
gap in the public record and not evidence that someone is unfunded. And nothing here reads a
paper or weighs a finding: **research quality is not assessed**, which is why no score appears.

Standing against peers is deliberately not computed. For subspecialty-normalised percentiles
the service deep-links the published calculators of Yousem and Radmard
(*AJR* 2026;227(1):e2634752) rather than rebuilding them from Scopus-derived data it has no
licence to redistribute.

### 4. What the candidate and the chair submit

Seven of the twelve Clinical Portfolio elements exist in no system at all: the supervisor's
statement, interdisciplinary evaluations, patient satisfaction scores, commitment to ongoing
growth, clinical leadership, professional contributions, other pertinent information. In a
real deployment the faculty member fills these once and the chair countersigns.

The system **receives** them. It still does not write them, and the interface keeps saying
which source each element came from, so a complete dossier never hides the provenance of
anything in it. Only when every applicable element carries evidence does the advisory
position become *Consider pursuing promotion in the next available cycle* — the assessment
cannot conclude on a portfolio with holes in it, which is the correct behaviour.

### 5. NIH biosketch — read, never written

A biosketch the faculty member already keeps answers the honors and professional-contribution
elements. Both circulating formats are handled: the **Biographical Sketch Common Form** with
its Supplement, required for due dates on or after 25 January 2026, and the legacy narrative
sections A–D.

It reads one and never writes one. NIH accepts a biosketch only from SciENcv, so a PDF
generated here would be a document nobody can submit. Nothing is stored either: the parsed
sections live in the process that answered the request and are gone on restart.

---

## What it refuses to do

- estimate a probability of approval
- rank one faculty member against another
- use any protected personal characteristic
- state a figure without the accession behind it

It does not replace a mentor, a chair or a promotion committee. The four advisory positions
are the entire output vocabulary, and "insufficient information" is one of them.

For a tenure-track faculty member claiming distinction in research, the COM requires neither
portfolio — and the system says so and stands down, rather than presenting clinical volume as
if it mattered to that case. A tool that scored radiologists on wRVU would be a productivity
monitor. This one works for the faculty member, on their own evidence, to fill a document the
institution already demands.

---

## Coverage, honestly

For a breast imager on the Multi-Mission Track claiming distinction in patient care, of the
twelve Clinical Portfolio elements one is not applicable — radiologists are excused from
*Clinical referrals* — leaving **11 applicable**. Measured, with every input present:

| Source | Elements |
|---|---|
| Imaging systems (DICOMweb + FHIR + RIS) | 2 |
| Scholarly record (ORCID + PubMed + Crossref) | 2 |
| NIH biosketch, when supplied | 2 |
| Submitted by the candidate and the chair | 5 |
| Awaiting a source | 0 |

The biosketch and the submitted dossier overlap: both can answer *Awards and Honors* and
*Professional contributions*, and whichever arrives first holds the element. Without a
biosketch the same total is reached as 2 + 2 + 7. Either way the four sources account for all
11, and the interface names the source of each one.

The journey the demo walks:

| Inputs present | Covered | Advisory position |
|---|---|---|
| imaging systems only | 2 of 11 | Consider promotion after addressing specific gaps |
| + ORCID iD | 4 of 11 | Consider promotion after addressing specific gaps |
| + NIH biosketch | 6 of 11 | Consider promotion after addressing specific gaps |
| + the submitted dossier | 11 of 11 | **Consider pursuing promotion in the next available cycle** |

Two of twelve from imaging sounds modest, and that is the point: they are the two elements a
faculty member **cannot** self-report accurately. Nobody knows from memory that they
interpreted 15,846 exams with 80.3% structured reporting. Everybody knows which awards they
won.

---

## Data

Entirely synthetic and public. **No patient data of any kind.**

- A synthetic RIS export generated for this project: **76,805 interpreted exams over 24
  months** (2024-01-01 to 2025-12-22) across six fictional radiology faculty spanning the UF
  COM's three tracks. Seeded and reproducible — see `facultyadvance_data/`.
- **48 synthetic DICOM instances** matched to those exams by accession and StudyInstanceUID.
  `PatientName` is the literal string `SYNTHETIC^PHANTOM`.
- Public University of Florida promotion documents, fetched by `fetch_policy_corpus.py` —
  they are public to read, which is not a licence to redistribute, so this repository carries
  the fetcher rather than copies.
- Public scholarly APIs: ORCID, PubMed, Crossref, NIH RePORTER.

The SIIM hackathon test servers hold synthetic and de-identified data only. We uploaded a
subset of our own synthetic set, queried it back, and ran no scans or load tests against
them.

---

## Running it

```bash
pip install -r requirements.txt
python fetch_policy_corpus.py          # pulls the public UF documents into ./policy_corpus/
uvicorn app.main:app --port 8080
# http://localhost:8080
```

Licensed articles for the specialty tier are not in this repository. Put the ones you have
access to in `specialty_corpus/` using the file names in `specialty_sources.md`.

To load the synthetic set into the SIIM server and read it back:

```bash
cd facultyadvance_data
python siim_loader.py --dry-run        # build + validate offline, send nothing
python siim_loader.py --upload         # needs SIIM_API_KEY in .env
python siim_loader.py --verify         # count what is on the server now
```

The SIIM server wipes everything uploaded at 3:00 AM US Eastern. Every bundle entry is a
conditional create keyed on a business identifier, so `--upload` is idempotent and re-running
it after a reset restores the data.

### Endpoints

| Route | What it returns |
|---|---|
| `/` | the single page |
| `/health`, `/readiness` | liveness, and what the container can actually see |
| `/api/faculty` | the six synthetic faculty |
| `/api/portfolio/{faculty_id}` | clinical and educational evidence derived from the imaging systems |
| `/api/policy/search?q=` | passages from the promotion corpus, verbatim, with their source |
| `/api/scholarship/search?family=` | candidate ORCID iDs for a name |
| `/api/scholarship/{orcid}` | publication and presentation sections from ORCID + PubMed |
| `/api/research/{orcid}` | authorship position, citations, h-index, NIH RePORTER funding |
| `/api/readiness/{faculty_id}?orcid=` | the portfolio confronted with what the COM requires |
| `POST /api/biosketch/{faculty_id}` | read an NIH biosketch; `DELETE` forgets it |
| `/api/dossier/{faculty_id}` | what the candidate and the chair submit; add `?supplement=true` to the readiness call to include it |

---

## What would have to be true before anyone relied on this

The prototype runs on synthetic data, and the live DICOMweb/FHIR path runs against a subset
uploaded to a shared test server rather than a production archive. A synthetic RIS export is
tidier than a real one: inconsistent series descriptions, missing attribution, locum coverage
and shared reads are the first things that would break the extraction. Promotion criteria
were ingested from public documents and interpreted by retrieval; a misread of a single
clause changes the assessment, so the policy layer would need review by the people who own
those documents. Publication matching is only as good as the ORCID record the author keeps.
Nothing here has been validated against what a promotion committee actually decides.

Before any real use: institutional authorisation, SSO-authenticated deployment, audit
logging, faculty control over what is shared, and a human mentor between the output and any
decision.
