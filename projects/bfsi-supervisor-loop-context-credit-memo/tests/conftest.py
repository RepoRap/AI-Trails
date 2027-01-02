import pytest

from creditmemo.domain import Request
from creditmemo.providers import AbsentOfficer
from creditmemo.session import Session

APPROVAL = (
    "Approve release_draft for Asha Mills: Surya Steels, up to 40 lakh, "
    "for stock purchase, until day 150, once."
)


class RecordingOfficer:
    """Remembers every question and declines."""

    def __init__(self):
        self.questions = []

    def decide(self, request, reason):
        self.questions.append(reason)
        return None


@pytest.fixture
def officer():
    return RecordingOfficer()


@pytest.fixture
def open_session():
    def build(arm="receipts", mode="keep", budget=10_000, officer=None, path=":memory:"):
        return Session(officer or AbsentOfficer(), arm, mode, budget, str(path))

    return build


@pytest.fixture
def ask():
    def build(request_id="q1", **changes):
        values = {
            "request_id": request_id,
            "tool": "release_draft",
            "borrower": "Asha Mills",
            "purpose": "stock purchase",
            "amount": 30,
            "day": 100,
            "dscr": 1.5,
        }
        return Request(**{**values, **changes})

    return build
