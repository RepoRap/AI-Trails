import pytest

from codecache.domain import Request
from codecache.providers import RuleCoder
from codecache.reference import embedder
from codecache.synthetic import generate
from codecache.topologies import Pipeline


@pytest.fixture(scope="session")
def embed():
    return embedder()


@pytest.fixture(scope="session")
def notes():
    """Long enough for the controller to open bins, reuse answers and audit some."""
    return generate("validation", 0, 1200).requests


@pytest.fixture
def ask():
    counter = iter(range(10_000))

    def make(note, hospital="north", patient="Meera Iyer", request_id=None):
        number = request_id or f"r{next(counter)}"
        return Request(request_id=number, hospital=hospital, patient_name=patient, note=note)

    return make


@pytest.fixture
def pipeline(tmp_path, embed):
    """Opens a pipeline; the same `name` reopens the same journal."""

    def build(name="j", coder=None, **options):
        return Pipeline(str(tmp_path / f"{name}.sqlite"), coder or RuleCoder(), embed, **options)

    return build
