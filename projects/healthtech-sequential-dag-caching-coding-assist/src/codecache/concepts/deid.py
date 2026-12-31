"""Removes identifiers from a note, and refuses the note if some seem to be left."""

import re
import unicodedata

from codecache.catalogue import WORDS

MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
PATTERNS = tuple(
    re.compile(p)
    for p in (
        r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
        r"\b(?:mrn|uhid|abha|dob|tel|phone|mobile|ph)\b[\s:#.]*[+(]?\d[\d\s()/.-]*\d",
        r"\b\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}\b",
        rf"\b\d{{1,2}}\s*(?:{MONTHS})[a-z]*\.?,?\s*\d{{2,4}}\b",
        r"[+(]?\d(?:[\s().-]?\d){5,}",
    )
)
# Titles are refused, not removed, because there is no telling where the name after them ends.
LEFTOVER = re.compile(
    r"\d(?:[\s()./_-]{0,3}\d){4,}|@|\b(?:mrn|uhid|abha|dob)\b\W*\w*\d|\b(?:dr|mr|mrs|ms|prof)\b\.?\s+[^\W\d]"
)


class ResidualIdentifier(RuntimeError):
    """The note cannot be de-identified safely."""


def normalise(text: str) -> str:
    """One spelling for look-alike characters, case and spacing. Drops invisible characters."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    visible = "".join(
        "-" if unicodedata.category(c) == "Pd" else c for c in folded if unicodedata.category(c) != "Cf"
    )
    return " ".join(visible.split())


def deidentify(note: str, patient_name: str) -> str:
    text = normalise(note)
    names = [n for n in re.findall(r"\w+", normalise(patient_name)) if len(n) > 1]
    clash = sorted(set(names) & WORDS)
    if clash and any(re.search(rf"\b{re.escape(n)}\b", text) for n in clash):
        raise ResidualIdentifier("patient name is also a clinical word")
    for pattern in PATTERNS:
        text = pattern.sub(" ", text)
    for name in names:
        text = re.sub(rf"\b{re.escape(name)}\b", " ", text)
    if LEFTOVER.search(text) or any(len(n) > 3 and n in text for n in names):
        raise ResidualIdentifier("identifier left after de-identification")
    text = re.sub(r"\b(?:pt|mrn|dob|tel)\b", " ", text)
    text = re.sub(r"\s+([,;:])", r"\1", " ".join(text.split()))
    return text.strip(" ,;:")
