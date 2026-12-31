"""Clinical vocabulary, the invented code set, and a parser from words to codes.

The codes are made up. Do not use them for real records.
"""

import re
from collections.abc import Mapping
from functools import lru_cache

INJURY = {
    "FR": ("fracture", "fx", "broken bone"),
    "SP": ("sprain", "ligament injury"),
    "CO": ("contusion", "bruise"),
    "LA": ("laceration", "open cut"),
    "DI": ("dislocation", "disloc"),
}
SITE = {
    "WR": ("wrist", "distal radius"),
    "AN": ("ankle", "distal fibula"),
    "SH": ("shoulder", "proximal humerus"),
    "KN": ("knee", "patella"),
    "HI": ("hip", "proximal femur"),
    "EL": ("elbow", "olecranon"),
    "HA": ("hand", "metacarpal"),
    "FO": ("foot", "metatarsal"),
}
SIDE = {"L": ("left", "lt", "left-sided"), "R": ("right", "rt", "right-sided"), "U": ()}
VISIT = {
    "A": ("initial encounter", "first visit", "acute presentation"),
    "D": ("subsequent encounter", "follow-up visit", "routine healing"),
    "S": ("sequela", "late effect"),
}
DISEASE = {
    "D1": ("type 1 diabetes", "t1dm", "dm type 1"),
    "D2": ("type 2 diabetes", "t2dm", "dm type 2"),
    "K3": ("chronic kidney disease stage 3", "ckd stage 3", "ckd 3"),
    "K4": ("chronic kidney disease stage 4", "ckd stage 4", "ckd 4"),
    "HS": ("systolic heart failure", "hfref"),
    "HD": ("diastolic heart failure", "hfpef"),
    "AM": ("mild persistent asthma", "asthma mild"),
    "AS": ("severe persistent asthma", "asthma severe"),
}
COMPLICATION = {
    "0": ("without complication", "w/o complication", "no complications"),
    "1": ("with eye complication", "w/ eye complication", "with retinopathy"),
    "2": ("with nerve complication", "w/ nerve complication", "with neuropathy"),
    "3": ("with circulatory complication", "w/ circulatory complication", "with angiopathy"),
}
CONTROL = {
    "C": ("well controlled", "stable", "at goal"),
    "N": ("not controlled", "unstable", "not at goal"),
}
GROUPS: dict[str, Mapping[str, tuple[str, ...]]] = {
    "injury": INJURY,
    "site": SITE,
    "side": SIDE,
    "visit": VISIT,
    "disease": DISEASE,
    "complication": COMPLICATION,
    "control": CONTROL,
}
CODE = re.compile(r"^SX-(?:[A-Z]{2}[A-Z]{2}\.[LRU][ADS]|[A-Z0-9]{2}\.[0-3][CN])(?:X)?$")


def _pattern(terms: list[str]) -> re.Pattern[str]:
    longest_first = sorted(terms, key=len, reverse=True)
    return re.compile(r"(?<![\w/])(?:" + "|".join(map(re.escape, longest_first)) + r")(?![\w/])")


_LOOKUP = {g: {t: value for value, terms in v.items() for t in terms} for g, v in GROUPS.items()}
_PATTERNS = {g: _pattern(list(lookup)) for g, lookup in _LOOKUP.items()}
WORDS = frozenset(w for lookup in _LOOKUP.values() for term in lookup for w in re.findall(r"[a-z]+", term))


def find(group: str, text: str) -> str | None:
    """The one value of `group` named in the text, or None if absent or contradictory."""
    found = {_LOOKUP[group][t] for t in _PATTERNS[group].findall(text)}
    return found.pop() if len(found) == 1 else None


@lru_cache(maxsize=100_000)
def side_of(text: str) -> str:
    """L, R, U for none, or X when both sides appear."""
    found = {_LOOKUP["side"][t] for t in _PATTERNS["side"].findall(text)}
    return "X" if len(found) > 1 else (found.pop() if found else "U")


def parse(text: str) -> str | None:
    """Code for a note, or None when something needed is missing or contradictory."""
    injury, site, visit, side = (find("injury", text), find("site", text), find("visit", text), side_of(text))
    if injury and site and visit and side != "X":
        return f"SX-{injury}{site}.{side}{visit}"
    disease, complication, control = (find(g, text) for g in ("disease", "complication", "control"))
    if disease and complication and control:
        return f"SX-{disease}.{complication}{control}"
    return None


def valid_for(code: str, text: str) -> bool:
    """Format check, and the side in the code must be the side in the note."""
    if not CODE.match(code):
        return False
    injury_code = len(code.split(".")[0]) == 7
    return code.split(".")[1][0] == side_of(text) if injury_code else True


def all_codes() -> tuple[list[str], list[str]]:
    """Injury codes and chronic-condition codes."""
    injuries = [f"SX-{i}{s}.{side}{v}" for i in INJURY for s in SITE for side in SIDE for v in VISIT]
    chronic = [f"SX-{d}.{c}{k}" for d in DISEASE for c in COMPLICATION for k in CONTROL]
    return injuries, chronic
