"""
guidance.py — turn the assembled evidence into what to work on next.

Six faculty members with complete dossiers should not receive the same advice. The
difference has to come out of their data, not out of six paragraphs written in advance,
so every observation below is produced by a rule that names three things: the figure it
read, the threshold it compared against, and the criterion that makes the figure matter.

The thresholds are **ours**, not the institution's. The College of Medicine writes its
criteria qualitatively — "distinction", "sustained record of substantial achievement" —
and inventing a numeric cut-off and presenting it as institutional would be a lie. What
these rules produce is a prompt for the conversation a mentor would have, each one
traceable to the number that raised it.

Nothing here scores a faculty member, and nothing compares one against another.
"""
from __future__ import annotations

# Subspecialties with a dominant RADS lexicon, so that a low adoption rate means something.
# Routine neuro CT has no equivalent, and flagging its absence there would be noise.
HAS_LEXICON = {"Abdominal Imaging": "LI-RADS", "Breast Imaging": "BI-RADS",
               "Cardiothoracic Imaging": "Lung-RADS", "Emergency Radiology": "Lung-RADS"}


RESEARCH_ELEMENTS = ("Scholarly independence", "Scholarly trajectory",
                     "Research support", "Clinical presentations")


def _obs(priority, element, observation, basis, figure=None):
    return {"priority": priority, "element": element, "observation": observation,
            "basis": basis, "figure": figure}


def build(faculty: dict, portfolio: dict, supplement: dict | None,
          scholarship: dict | None, portfolio_name: str | None,
          research: dict | None = None) -> list[dict]:
    s = portfolio["scope_of_practice"]
    q = portfolio["quality_of_care_metrics"]
    e = portfolio["educational_evidence"]
    sub = str(faculty.get("subspecialty") or "")
    area = str(faculty.get("distinction_area_sought") or "")
    target = str(faculty.get("target_rank") or "")
    supp = supplement or {}
    out: list[dict] = []

    # ---- quality of care -------------------------------------------------------
    if q["structured_report_pct"] < 60:
        out.append(_obs(
            1, "Quality of care metrics",
            f"Structured reporting is used on {q['structured_report_pct']}% of interpretations. "
            "Raising it is the single change here that is both measurable and under this "
            "faculty member's control.",
            "The COM Clinical Portfolio asks, under Quality of care metrics, for measures of "
            "how the candidate compares to expected performance for standards of clinical "
            "practice, including compliance with disciplinary and departmental standards.",
            f"{q['structured_report_pct']}% structured"))

    lex = HAS_LEXICON.get(sub)
    if lex and q["rads_lexicon_pct"] < 60:
        out.append(_obs(
            2, "Quality of care metrics",
            f"{lex} appears on {q['rads_lexicon_pct']}% of reports in a subspecialty where it "
            "is the accepted lexicon.",
            "Same element: adherence to a disciplinary standard is what this section asks to "
            "be evidenced.",
            f"{q['rads_lexicon_pct']}% {lex}"))

    if q["peer_reviews_submitted"] < 300:
        out.append(_obs(
            4, "Quality of care metrics",
            f"{q['peer_reviews_submitted']} cases went to peer review over the window. "
            "Participation in a quality programme is evidence; the number is low enough that "
            "it will not read as sustained.",
            "Quality of care metrics, COM Clinical Portfolio.",
            f"{q['peer_reviews_submitted']} peer reviews"))

    # ---- teaching --------------------------------------------------------------
    resident_share = round(100 * e["resident_cases"] / max(s["exams"], 1), 1)
    if area.startswith("Teaching"):
        if e["teaching_file_cases"] < 40:
            out.append(_obs(
                1, "Educational materials",
                f"{e['teaching_file_cases']} cases were contributed to the teaching file against "
                f"{e['resident_cases']:,} cases supervised with a resident ({resident_share}% of "
                "the practice). The teaching volume is already there; what is thin is the "
                "durable material that outlives the shift.",
                "The Educational Portfolio lists Educational materials as a category of its own, "
                "separate from instructional activity. Across US radiology departments, "
                "development of teaching methodologies and materials is among the "
                "frequently specified criteria (Jhala et al., JACR 2017).",
                f"{e['teaching_file_cases']} teaching-file cases"))
        materials = (supp.get("Educational materials") or {}).get("items") or []
        if supplement is not None and len(materials) < 2:
            out.append(_obs(
                1, "Educational materials",
                f"{len(materials)} durable educational item{'' if len(materials) == 1 else 's'} "
                f"is recorded against {e['resident_cases']:,} supervised cases. The teaching is "
                "happening; almost none of it has been turned into something another teacher "
                "could use.",
                "Educational materials is a category of the COM Educational Portfolio in its own "
                "right. Development of teaching methodologies and materials is among the "
                "frequently specified criteria across US radiology departments (Jhala et al., "
                "JACR 2017).",
                f"{len(materials)} item{'' if len(materials) == 1 else 's'}"))
        if resident_share < 25:
            out.append(_obs(
                2, "Instructional Activities and Evaluations",
                f"Residents were involved in {resident_share}% of interpretations. For a "
                "candidate claiming distinction in teaching, that share is the first number a "
                "committee will look for.",
                "Educational Portfolio, category 1.",
                f"{resident_share}% with a resident"))
    elif e["teaching_file_cases"] >= 30 or resident_share >= 40:
        out.append(_obs(
            5, "Other pertinent information",
            f"Teaching activity is substantial for someone not claiming distinction in it: "
            f"{e['teaching_attestations']:,} attestations and {resident_share}% of cases with a "
            "resident. Worth stating in the dossier even though the claimed area is elsewhere.",
            "COM guidelines: the entire portfolio is evaluated, not only the claimed area.",
            f"{e['teaching_attestations']:,} attestations"))

    # ---- shift burden ----------------------------------------------------------
    if s["nights_weekends_pct"] >= 40:
        out.append(_obs(
            1, "Scope of the faculty member's clinical practice",
            f"{s['nights_weekends_pct']}% of interpretations fall on nights and weekends. This "
            "is the clearest thing in the record and the easiest to leave out of a dossier, "
            "because no form asks for it.",
            "Scope of practice, COM Clinical Portfolio. Published work has asked whether "
            "academic emergency radiologists are disadvantaged at promotion relative to other "
            "subspecialties (J Am Coll Radiol 2023).",
            f"{s['nights_weekends_pct']}% out of hours"))

    # ---- leadership and reach --------------------------------------------------
    if "Educational Leadership" in supp:
        lead_el = "Educational Leadership"
    else:
        lead_el = "Clinical leadership"
    lead = (supp.get(lead_el) or {}).get("items") or []
    prof = (supp.get("Professional contributions") or {}).get("items") or []
    if supplement is not None and len(lead) == 0:
        out.append(_obs(
            1, lead_el,
            "No leadership role is recorded. Of everything outstanding this is the one that "
            "takes longest to acquire, so it is the one to start now.",
            "Clinical leadership is a named element of the COM Clinical Portfolio. Committee "
            "leadership is among the most frequently specified criteria across institutions, "
            "tied at the top with meeting presentations and trainee evaluations (Jhala et al., "
            "JACR 2017).", "none recorded"))
    elif supplement is not None and len(lead) == 1:
        out.append(_obs(
            3, lead_el,
            "One leadership role is recorded. A single role reads as an assignment rather than "
            "a pattern.", "Clinical leadership, COM Clinical Portfolio.", "1 role"))

    if "Professor" in target and "Associate" not in target:
        national = [i for i in (lead + prof) if any(
            w in i.lower() for w in ("national", "international", "society", "invited", "editor"))]
        if len(national) < 2:
            out.append(_obs(
                1, "Professional contributions",
                f"Promotion to full professor is the step being sought, and {len(national)} item"
                f"{'' if len(national) == 1 else 's'} in the dossier reaches beyond the "
                "institution.",
                "The COM requires, for promotion to professor, a sustained record of substantial "
                "achievement beyond the level of associate professor.",
                f"{len(national)} external-facing items"))

    # ---- scholarship -----------------------------------------------------------
    if scholarship and not scholarship.get("error"):
        pres = (scholarship.get("Clinical presentations") or {}).get("count") or 0
        if pres < 5:
            out.append(_obs(
                3, "Clinical presentations",
                f"{pres} conference item{'' if pres == 1 else 's'} appear on the ORCID record. "
                "Either the activity is thin or the record is — and the record is the part that "
                "can be fixed this week.",
                "Meeting presentations is among the most frequently specified criteria across the "
                "30 institutional promotion documents analysed by Jhala et al. (JACR 2017), "
                "tied at the top with trainee evaluations and committee leadership. No "
                "criterion in that study was specified by more than 73% of institutions.",
                f"{pres} on record"))

    # ---- the scholarly record, where it is measurable ---------------------------
    # Counting works says almost nothing. Who led them, and when, says a great deal,
    # and both are readable from Crossref without asking the faculty member for a CV.
    if research and not research.get("error"):
        a = research.get("authorship") or {}
        resolved = a.get("resolved") or 0
        lead = a.get("first or last") or 0
        share = a.get("first or last, share of resolved")
        if resolved >= 10 and share is not None and share < 0.40:
            out.append(_obs(
                1 if area.lower().startswith("research") else 2,
                "Scholarly independence",
                f"{lead} of {resolved} works with a resolved author position place this faculty "
                f"member first or last author ({round(share * 100)}%). The rest are middle "
                "authorships. That is a collaborator's record more than a principal "
                "investigator's, and a promotion committee reads the difference.",
                "The COM asks for evidence of an independent and sustained scholarly record. "
                "First and last authorship is the conventional marker of having led a study; "
                "middle authorship evidences participation in one. The 40% line is ours, set "
                "to start a conversation, not taken from any institutional document.",
                f"{round(share * 100)}% first or last"))

        rec = research.get("recency") or {}
        lead_recent = rec.get("first or last author in window")
        if lead_recent is not None and lead_recent < 10:
            out.append(_obs(
                2,
                "Scholarly trajectory",
                f"{lead_recent} work{'' if lead_recent == 1 else 's'} in {rec.get('window')} "
                f"carry this faculty member as first or last author, out of "
                f"{rec.get('works in window')} in the window. Promotion at the next rank is "
                "argued on the work done since the last one, not on the career total.",
                "Promotion is assessed on the record accumulated in rank. Crossref deposits "
                "lag publication by months, so the two most recent years are routinely "
                "undercounted here — read this as a prompt to check, not as a finding.",
                f"{lead_recent} in {rec.get('window')}"))

        fund = research.get("funding") or {}
        if (area.lower().startswith("research") and not fund.get("error")
                and not fund.get("project_records")):
            out.append(_obs(
                1, "Research support",
                "No award administered by NIH or a reporting agency lists this name in "
                "RePORTER. RePORTER does not see foundation, society, industry, intramural, "
                "departmental or non-US funding, so this is a gap in the public record and "
                "not necessarily a gap in the funding. Whatever exists has to be carried by "
                "the dossier, because nothing will fetch it automatically.",
                "Research support is a standing section of the Biographical Sketch Common "
                "Form and of the COM dossier for a candidate claiming distinction in "
                "research.",
                "0 federal records"))

    out.sort(key=lambda o: o["priority"])
    for i, o in enumerate(out, 1):
        o["rank"] = i
    return out[:5]
