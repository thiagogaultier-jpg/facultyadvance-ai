"""
policy.py — retrieval over the University of Florida promotion and tenure corpus.

Deterministic on purpose. Chunk the official documents, index them with BM25, and
return passages verbatim with the document and chunk they came from. No embedding
service, no network call, no model in the retrieval path: on demo day the thing
that must not fail is the citation, and a citation is only worth something if it
is the actual text of the actual document.

Run fetch_policy_corpus.py first to populate ./policy_corpus/.
"""
from __future__ import annotations

import html
import os
import re
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path

from rank_bm25 import BM25Okapi

CORPUS_DIR = Path(os.environ.get("POLICY_CORPUS_DIR", "policy_corpus"))
# Peer-reviewed sources on what academic radiology expects, kept separate because
# they are licensed material: they live on the machine running this, never in the
# repository. See specialty_sources.md for the DOIs.
SPECIALTY_DIR = Path(os.environ.get("SPECIALTY_CORPUS_DIR", "specialty_corpus"))

# What each document is, for the citation line the user sees.
SOURCES = {
    "UF_Reg_7019.pdf": ("UF Regulation 7.019", "university"),
    "TP_Guidelines_2026-27.docx": ("UF Provost, Tenure & Promotion Guidelines 2026-2027", "university"),
    "FINAL_TP-Guidelines-2026.docx": ("UF Provost, Tenure & Promotion Guidelines 2026-2027", "university"),
    "UF_TP_Guidelines_2024-25.pdf": ("UF Provost, Tenure & Promotion Guidelines 2024-2025 (superseded)", "university"),
    "COM_PT_Guidelines_2025-26.docx": ("UF COM Promotion and Tenure Guidelines 2025-26", "college"),
    "COM_PT_Guidelines_2025.docx": ("UF COM Promotion and Tenure Guidelines 2025-26", "college"),
    "Clinical_Portfolio_2025-26.docx": ("UF COM Clinical Portfolio template", "college"),
    "Educational_Portfolio_2025-26.docx": ("UF COM Educational Portfolio template", "college"),
    "Candidate_Dossier_Template.docx": ("UF COM Candidate Dossier template", "college"),
    "Request_for_Clinical_Data_PT.docx": ("UF Request for Tenure/Promotion Billing History", "college"),
    "AAMC_CV_Template_UF.docx": ("AAMC master CV template, UF-adapted", "college"),
    "PT_Workshop_2026.pdf": ("UF 2026 P&T Workshop (Health Science Center)", "college"),
    "Chair_Assessment_Form_2026-27.pdf": ("UF Chair Assessment form 2026-27", "university"),
    "Faculty_Impact_Statement_Guidance.pdf": ("UF guidance, faculty impact statement", "university"),
    "PTR_Calendar_2026-27.pdf": ("UF post-tenure review calendar 2026-27", "university"),
    # Aliases for the file names UF serves, in case the corpus was downloaded by hand
    # rather than by fetch_policy_corpus.py, which renames them.
    "2026.27-PTR-Calendar.pdf": ("UF post-tenure review calendar 2026-27", "university"),
    "2026.2027-UF-Chair-Assessment-PTRF.pdf": ("UF Chair Assessment form 2026-27", "university"),
    "Guidance-for-faculty-impact-statement-final.pdf": ("UF guidance, faculty impact statement", "university"),
    "COM_Promotion_and_Tenure_Guidelines-2025-1-1-3.docx": ("UF COM Promotion and Tenure Guidelines 2025-26", "college"),
    # specialty tier
    "JACR2017_ClinicianEducator_Pathway_Radiology.pdf": (
        "Jhala et al., The Clinician-Educator Pathway in Radiology: An Analysis of "
        "Institutional Promotion Criteria, JACR 2017", "specialty"),
}

MIN_CHARS, MAX_CHARS = 220, 1400


@dataclass
class Passage:
    doc: str          # file name
    source: str       # human-readable source
    level: str        # university | college
    index: int        # chunk number within the document
    text: str

    def citation(self) -> str:
        return f"{self.source}, passage {self.index}"


# ------------------------------------------------------------------ extraction
def _docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"</w:tc>", " | ", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(xml)


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader
    try:
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    except Exception:
        return ""


def _chunks(text: str) -> list[str]:
    """Paragraph-aligned chunks that keep all of the text.

    Promotion criteria are written as paragraphs and bulleted lists, so splitting on
    blank lines keeps a criterion whole, and short fragments are glued to the next one
    so a bullet never becomes its own passage. PDFs frequently extract as one long run
    with no blank lines; a buffer longer than MAX_CHARS is therefore sliced on
    whitespace rather than truncated — truncating silently discarded most of a
    document, which is how this was found.
    """
    paras = [re.sub(r"[ \t]+", " ", p).strip(" |").strip()
             for p in re.split(r"\n\s*\n|\n(?=\s*[-•*]\s)", text)]
    paras = [p for p in paras if len(p) > 2]

    def flush(buf: str, out: list[str]) -> None:
        while len(buf) > MAX_CHARS:
            cut = buf.rfind(" ", MIN_CHARS, MAX_CHARS)
            cut = cut if cut > MIN_CHARS else MAX_CHARS
            out.append(buf[:cut].strip())
            buf = buf[cut:].lstrip()
        if buf.strip():
            out.append(buf.strip())

    out, buf = [], ""
    for p in paras:
        buf = f"{buf}\n{p}".strip() if buf else p
        if len(buf) >= MIN_CHARS:
            flush(buf, out)
            buf = ""
    if len(buf) > 60:
        flush(buf, out)
    return out


# A reference list is dense in the vocabulary of the paper and therefore scores well on
# BM25 while saying nothing. Drop those passages at index time rather than filtering
# them per query.
_REF_ENTRY = re.compile(r"\b\d{1,2}\.\s+[A-Z][A-Za-z\-']+ [A-Z]{1,3}[,.]")


# Journal PDFs open with a title and author block that carries the paper's keywords and
# so ranks well, while telling a reader nothing. When a passage begins with that block,
# start it at the abstract instead.
_ABSTRACT = re.compile(r"\bAbstract\b[:\s]*", re.I)


def _strip_front_matter(text: str) -> str:
    m = _ABSTRACT.search(text[:700])
    return text[m.end():].lstrip() if m and m.start() > 60 else text


def _is_reference_list(text: str) -> bool:
    return len(_REF_ENTRY.findall(text)) >= 3 or text.lower().count("doi.org") >= 2


_TOKEN = re.compile(r"[a-z0-9']+")


def _tok(s: str) -> list[str]:
    return _TOKEN.findall(s.lower())


# ----------------------------------------------------------------------- index
class PolicyIndex:
    def __init__(self, corpus_dir: Path = CORPUS_DIR):
        self.dir = Path(corpus_dir)
        self.passages: list[Passage] = []
        self.bm25: BM25Okapi | None = None
        self._load()

    def _load(self) -> None:
        dirs = [d for d in (self.dir, SPECIALTY_DIR) if Path(d).is_dir()]
        for d in dirs:
            self._load_dir(Path(d))
        if self.passages:
            self.bm25 = BM25Okapi([_tok(p.text) for p in self.passages])

    def _load_dir(self, folder: Path) -> None:
        default_level = "specialty" if folder == SPECIALTY_DIR else "other"
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in (".docx", ".pdf"):
                continue
            source, level = SOURCES.get(path.name, (path.stem.replace("_", " "), default_level))
            text = _docx_text(path) if path.suffix.lower() == ".docx" else _pdf_text(path)
            for i, c in enumerate(_chunks(text), 1):
                if _is_reference_list(c):
                    continue
                self.passages.append(Passage(path.name, source, level, i, _strip_front_matter(c)))

    @property
    def ready(self) -> bool:
        return self.bm25 is not None

    def stats(self) -> dict:
        docs = sorted({p.doc for p in self.passages})
        by_level = {}
        for p in self.passages:
            by_level[p.level] = by_level.get(p.level, 0) + 1
        return {"documents": len(docs), "passages": len(self.passages),
                "passages_by_level": by_level, "files": docs}

    def search(self, query: str, k: int = 5, level: str | None = None) -> list[dict]:
        if not self.ready:
            return []
        scores = self.bm25.get_scores(_tok(query))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        hits = []
        for i in order:
            if scores[i] <= 0:
                break
            p = self.passages[i]
            if level and p.level != level:
                continue
            hits.append({**asdict(p), "score": round(float(scores[i]), 3),
                         "citation": p.citation()})
            if len(hits) >= k:
                break
        return hits


_index: PolicyIndex | None = None


def get_index() -> PolicyIndex:
    global _index
    if _index is None:
        _index = PolicyIndex()
    return _index
