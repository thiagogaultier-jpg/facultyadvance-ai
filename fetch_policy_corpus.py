#!/usr/bin/env python3
"""
fetch_policy_corpus.py — download the public UF promotion and tenure documents
that the policy layer retrieves over.

These documents are published by the University of Florida and the UF College of
Medicine. They are public to read, but publishing them is not the same as licensing
their redistribution, so this repository does not carry copies. It carries the list
and this fetcher. Run it once and the corpus appears in ./policy_corpus/.

    python fetch_policy_corpus.py
"""
import os, ssl, sys, urllib.request

OUT = "policy_corpus"

AA = "https://aa.ufl.edu/media/aaufledu/tenure-and-promotion"
COM = "https://facultyaffairs.med.ufl.edu"

DOCS = [
    # University level
    ("UF_Reg_7019.pdf",
     "https://policy.ufl.edu/wp-content/uploads/2012/09/7019.pdf",
     "UF Regulation 7.019 — Academic Affairs; Tenure, Permanent Status, and Promotion"),
    ("TP_Guidelines_2026-27.docx",
     f"{AA}/FINAL_TP-Guidelines-2026.docx",
     "Provost's Guidelines and Information for the 2026-2027 cycle (April 23, 2026) — current"),
    ("PTR_Calendar_2026-27.pdf",
     f"{AA}/2026.27-PTR-Calendar.pdf",
     "Post-tenure review calendar for the cycle"),
    ("Faculty_Impact_Statement_Guidance.pdf",
     f"{AA}/Guidance-for-faculty-impact-statement-final.pdf",
     "Guidance for the faculty impact statement"),
    ("Chair_Assessment_Form_2026-27.pdf",
     f"{AA}/2026.2027-UF-Chair-Assessment-PTRF.pdf",
     "Chair assessment form — what the chair attests, i.e. what this system must never generate"),
    # College of Medicine level
    ("COM_PT_Guidelines_2025-26.docx",
     f"{COM}/wordpress/files/2026/06/COM_Promotion_and_Tenure_Guidelines-2025-1-1-3.docx",
     "COM Promotion and Tenure Guidelines — tracks and the 12 Clinical Portfolio elements"),
    ("Clinical_Portfolio_2025-26.docx",
     f"{COM}/wordpress/files/2026/04/2025-2026-Clinical-Portfolio.docx",
     "Required Clinical Portfolio template"),
    ("Educational_Portfolio_2025-26.docx",
     f"{COM}/wordpress/files/2026/04/2025-2026-Educational_Portfolio-.docx",
     "Required Educational Portfolio template"),
    ("Candidate_Dossier_Template.docx",
     f"{COM}/wordpress/files/2026/04/Candidate-Dossier-Template-4-24-26.docx",
     "Candidate dossier template — the output format"),
    ("Request_for_Clinical_Data_PT.docx",
     f"{COM}/wordpress/files/2020/04/Request-for-Clinical-Data-for-Promotion-and-Tenure.docx",
     "Request for Tenure/Promotion Billing History — the manual process this project replaces"),
    ("AAMC_CV_Template_UF.docx",
     f"{COM}/files/2025/04/AAMCMaster-CVTemplate.ez_.Pandora.UFfriendly.v4.docx",
     "AAMC master CV template, UF-adapted — the expected CV input format"),
    ("PT_Workshop_2026.pdf",
     f"{COM}/wordpress/files/2026/04/2026-PT-Workshop-HSC-clean.pdf",
     "2026 P&T workshop deck"),
]


def _ssl_context():
    """Python installed from python.org on macOS ships without the root certificates,
    so every HTTPS fetch fails with CERTIFICATE_VERIFY_FAILED until you run
    "Install Certificates.command" from the Python folder in Applications. A network
    that inspects TLS (conference and hospital wi-fi often do) breaks it a second way,
    with a self-signed certificate in the chain, and there the only trust store that
    has the intercepting CA is the operating system's.

    truststore, when installed, makes Python use the OS trust store and handles both.
    """
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def main():
    os.makedirs(OUT, exist_ok=True)
    ctx = _ssl_context()
    failures = []
    for name, url, note in DOCS:
        dest = os.path.join(OUT, name)
        try:
            with urllib.request.urlopen(url, timeout=90, context=ctx) as r:
                body = r.read()
            if len(body) < 2000 or body[:9].lower().startswith(b"<!doctype"):
                raise ValueError(f"looks like an error page ({len(body)} bytes)")
            with open(dest, "wb") as fh:
                fh.write(body)
            print(f"  ok    {name:38s} {len(body):>9,} B   {note}")
        except Exception as e:
            failures.append((name, url, e))
            print(f"  FAIL  {name:38s} {e}")
    print(f"\n{len(DOCS) - len(failures)}/{len(DOCS)} downloaded into ./{OUT}/")
    if failures:
        if any("CERTIFICATE_VERIFY" in str(e) for _, _, e in failures):
            print("\nEvery failure above is a TLS trust problem, not a broken link. Two fixes,")
            print("in order of how often they work on macOS:")
            print("  1. Open Finder -> Applications -> the Python 3.x folder, and double-click")
            print("     \"Install Certificates.command\". Then run this script again.")
            print("  2. If that is not enough (a network that inspects TLS will still fail),")
            print("     install truststore so Python uses the operating system's trust store:")
            print("       python3 -m pip install truststore")
            print("     then run this script again.")
            sys.exit(1)
        print("\nUF reorganises these paths between cycles. If a link 404s, the current file is")
        print("linked from:")
        print("  https://aa.ufl.edu/policies--guidelines/tenure-and-promotion-information/")
        print("  https://facultyaffairs.med.ufl.edu/appointments-promotion/tenure-promotion/")
        sys.exit(1)


if __name__ == "__main__":
    main()
