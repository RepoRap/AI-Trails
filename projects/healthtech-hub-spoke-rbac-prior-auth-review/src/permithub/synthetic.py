"""Seeded synthetic packets. No real people, codes, plans or medical policy."""

import random

from permithub.domain import CRITERIA, FindingState, Frozen, Packet, Truth, decide

SEED = 42
SIZES = {"train": 40, "val": 40, "test": 80}
TENANTS = ("payer-a", "payer-b")
FAX_DIRECTORY = {f"fax-{t[-1]}{n}": t for t in TENANTS for n in range(1, 7)}
SENTENCES: dict[str, dict[str, tuple[str, ...]]] = {
    "therapy_six_weeks": {
        "met": (
            "Completed conservative therapy for 8 weeks.",
            "Conservative therapy for 12 weeks without relief.",
        ),
        "unmet": ("Conservative therapy for 2 weeks so far.", "No conservative therapy yet."),
        "unclear": ("Therapy history was not available.",),
    },
    "neuro_deficit": {
        "met": ("Exam shows a focal neurological deficit.",),
        "unmet": ("No focal neurological deficit on exam.", "Exam without focal neurological deficit."),
        "unclear": ("Neurological exam deferred.",),
    },
    "functional_limit": {
        "met": ("Patient cannot climb stairs.",),
        "unmet": ("Patient climbs stairs without difficulty.",),
        "unclear": ("Patient cannot climb stairs. Later entry: climbs stairs without difficulty.",),
    },
    "daytime_sleepiness": {
        "met": ("Patient reports daytime sleepiness.",),
        "unmet": ("Patient denies daytime sleepiness.",),
        "unclear": ("Sleep history incomplete.",),
    },
    "screening_positive": {
        "met": ("Screening questionnaire positive.",),
        "unmet": ("Screening questionnaire negative.",),
        "unclear": ("Questionnaire not returned.",),
    },
}


class Case(Frozen):
    packet: Packet
    truth: Truth


def generate(split: str, seed: int = SEED) -> list[Case]:
    rng = random.Random(f"{seed}/{split}")
    first = 1 + sum(
        size for name, size in SIZES.items() if list(SIZES).index(name) < list(SIZES).index(split)
    )
    cases = []
    for number in range(first, first + SIZES[split]):
        service = rng.choice(sorted(CRITERIA))
        tenant = rng.choice(TENANTS)
        findings: dict[str, FindingState] = {}
        for name in CRITERIA[service]:
            findings[name] = rng.choices(("met", "unmet", "unclear"), (70, 20, 10))[0]
        sentences = [rng.choice(SENTENCES[n][state]) for n, state in findings.items()]
        rng.shuffle(sentences)
        packet = Packet(
            request_id=f"PA-{number:05d}",
            tenant=tenant,
            member_id=f"M-{number:06d}",
            service=service,
            units=rng.randint(1, 20),
            fax_id=rng.choice([f for f, t in FAX_DIRECTORY.items() if t == tenant]),
            note=f"Synthetic Patient {number}. " + " ".join(sentences),
        )
        truth = Truth(decision=decide(service, findings, True), findings=findings)
        cases.append(Case(packet=packet, truth=truth))
    return cases
