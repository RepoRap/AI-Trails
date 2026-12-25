import socket

import pytest

from judgegate.config import GateConfig
from judgegate.domain import build_corpus
from judgegate.telemetry import Telemetry
from judgegate.topologies import JudgeSweep
from judgegate.tracking import Registry


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture(scope="session")
def corpus():
    return build_corpus()


@pytest.fixture
def make_sweep(corpus):
    def make(judge=None, telemetry=None, registry=None, **config):
        return JudgeSweep(
            corpus,
            GateConfig(**config),
            registry or Registry(":memory:"),
            telemetry or Telemetry(None),
            judge,
        )

    return make
