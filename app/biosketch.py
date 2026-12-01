"""
biosketch.py — read an NIH biographical sketch the faculty member already has, and
pull out the parts a promotion portfolio asks for.

Two formats are in circulation and both are handled:

* the **Biographical Sketch Common Form** plus **NIH Biosketch Supplement**, which NIH
  requires for due dates on or after 25 January 2026 and which is produced only inside
  SciENcv — headings: Professional Preparation, Appointments and Positions, Products,
  Personal Statement, Honors, Contributions to Science;
* the **legacy narrative biosketch**, sections A to D, which most faculty still have a
  copy of on disk.

This reads; it does not write. NIH accepts a biosketch only from SciENcv, so generating
one here would produce a document nobody can submit.

Nothing parsed is stored. The extracted sections live in the process that answered the
request and are discarded when the service restarts — a biosketch is personal data and
there is no reason for this to keep a copy.
"""
from __future__ import annotations

import io
import re
import zipfile

# Headings that open a section, in both the Common Form/Supplement and the legacy layout.
SECTION_PATTERNS = {
    "professional_preparation": r"(?:^|\n)\s*(?:Professional Preparation|Education(?:/| and )Training)\b",
    "positions": r"(?:^|\n)\s*(?:Appointments and Positions|B\.?\s*Positions[^\n]{0,60})",
    "products": r"(?:^|\n)\s*(?:Products|Products Most Closely Related[^\n]*)",
    "personal_statement": r"(?:^|\n)\s*(?:A\.?\s*)?Personal Statement\b",
    "honors": r"(?:^|\n)\s*Honors\b",
    "contributions": r"(?:^|\n)\s*(?:C\.?\s*)?Contributions to Science\b",
    "certification": r"(?:^|\n)\s*Certification\b",
    "research_support": r"(?:^|\n)\s*(?:D\.?\s*)?(?:Research Support|Scholastic Performance)\b",
}

# In the legacy layout honors share a heading with positions ("B. Positions, Scientific
# Appointments and Honors"), so they have to be told apart by what the line says.
HONOR_WORDS = re.compile(
    r"\b(award|awarded|honou?r|prize|medal|fellow(?:ship)?\b(?!\s*,?\s*(?:in|at)\b)|"
    r"distinguished|laureate|induct|elected member|gold medal|best paper|magna cum|summa cum)\b",
    re.I)

CITATION = re.compile(r"(?:doi\.org/|doi:\s*)(10\.\d{4,9}/\S+)", re.I)
PMID = re.compile(r"PMID:?\s*(\d{6,8})", re.I)


def extract_text(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf8", "ignore")
        xml = re.sub(r"</w:p>", "\n", xml)
        xml = re.sub(r"</w:tc>", " | ", xml)
        import html as _html
        return _html.unescape(re.sub(r"<[^>]+>", "", xml))
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf8", "ignore")


def _split_sections(text: str) -> dict[str, str]:
    """Locate each heading, then take everything up to the next heading."""
    marks = []
    for key, pat in SECTION_PATTERNS.items():
        m = re.search(pat, text, re.I)
        if m:
            marks.append((m.start(), m.end(), key))
    marks.sort()
    out = {}
    for i, (start, end, key) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out[key] = text[end:stop].strip()
    return out


def _lines(block: str, min_len: int = 4) -> list[str]:
    seen, out = set(), []
    for raw in block.split("\n"):
        line = re.sub(r"\s+", " ", raw).strip(" |•-\t")
        if len(line) >= min_len and line.lower() not in seen:
            seen.add(line.lower())
            out.append(line)
    return out


def parse(data: bytes, filename: str) -> dict:
    text = extract_text(data, filename)
    sec = _split_sections(text)

    detected = "NIH Biosketch Supplement / Common Form" if (
        "honors" in sec or "professional_preparation" in sec) else (
        "legacy narrative biosketch (sections A-D)" if "contributions" in sec else "unrecognised")

    honors = _lines(sec.get("honors", ""))
    positions = _lines(sec.get("positions", ""))
    if not honors and positions:
        honors = [l for l in positions if HONOR_WORDS.search(l)]
        positions = [l for l in positions if l not in honors]
    prep = _lines(sec.get("professional_preparation", ""))
    contributions = [b.strip() for b in re.split(r"\n\s*\n", sec.get("contributions", ""))
                     if len(b.strip()) > 80]
    products_block = sec.get("products", "")
    dois = sorted(set(CITATION.findall(products_block + sec.get("contributions", ""))))
    pmids = sorted(set(PMID.findall(products_block + sec.get("contributions", ""))))

    return {
        "format_detected": detected,
        "sections_found": sorted(sec.keys()),
        "characters_parsed": len(text),
        "Awards and Honors": {"count": len(honors), "items": honors[:15]},
        "Professional contributions": {
            "appointments_and_positions": positions[:15],
            "contributions_to_science": len(contributions),
            "first_contribution_preview": (contributions[0][:400] + "…") if contributions else None,
        },
        "professional_preparation": prep[:10],
        "product_identifiers": {"doi": dois[:20], "pmid": pmids[:20]},
        "personal_statement_chars": len(sec.get("personal_statement", "")),
        "caveats": [
            "Parsed from the document as given; nothing here was verified against an "
            "external source except the DOIs and PMIDs, which can be.",
            "Nothing is stored. The parsed sections live only in the process that answered "
            "this request.",
            "This reads a biosketch and never writes one: NIH accepts the Biographical "
            "Sketch Common Form and its Supplement only from SciENcv.",
        ],
    }
