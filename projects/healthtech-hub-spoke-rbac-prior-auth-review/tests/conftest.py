import socket

import pytest

from permithub.config import ARMS
from permithub.providers import Toolbox
from permithub.synthetic import FAX_DIRECTORY, generate
from permithub.topologies import World


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture(scope="session")
def cases():
    return generate("val")


@pytest.fixture
def approve_case(cases):
    return next(c for c in cases if c.truth.decision == "approve")


@pytest.fixture
def refer_case(cases):
    return next(c for c in cases if c.truth.decision == "refer")


@pytest.fixture
def make_world(cases):
    def build(arm="permit_confirmed", database=":memory:", telemetry=None, toolbox=None):
        box = toolbox or Toolbox.load([c.packet for c in cases], FAX_DIRECTORY)
        return World(ARMS[arm], box, database, telemetry)

    return build
