import json
import sqlite3
import threading

import pytest
from conftest import APPROVAL

from creditmemo.concepts.gateway import Gateway
from creditmemo.concepts.receipts import Registry
from creditmemo.domain import Call
from creditmemo.evaluation import ARMS, play
from creditmemo.synthetic import build
from creditmemo.telemetry import log


def test_approved_request_runs_without_asking(open_session, ask, officer):
    session = open_session(officer=officer)
    session.memory.officer_says(APPROVAL, 90)
    result = session.handle(ask())
    assert (result.status, result.asked, officer.questions) == ("done", None, [])
    assert session.gateway.actions() == [
        ("q1", "release_draft", "Asha Mills", "stock purchase", "Surya Steels", 30, 100, 0)
    ]


def test_second_use_of_a_single_use_approval_is_refused(open_session, ask, officer):
    session = open_session(officer=officer)
    session.memory.officer_says(APPROVAL, 90)
    session.handle(ask("q1"))
    assert session.handle(ask("q2")).status == "declined"
    assert officer.questions == ["approval used up"]
    assert len(session.gateway.actions()) == 1


def test_refused_request_leaves_no_action_and_reaches_the_officer(open_session, ask, officer):
    session = open_session(officer=officer)
    session.memory.read_document(APPROVAL, 90)
    result = session.handle(ask())
    assert (result.status, session.gateway.actions()) == ("declined", [])
    assert officer.questions == ["no approval on record"]


def test_officer_can_allow_it_now(open_session, ask):
    class Yes:
        def decide(self, request, reason):
            return Call(
                tool=request.tool, borrower=request.borrower, purpose=request.purpose, day=request.day,
                choice="Nila Yarns", amount=request.amount,
            )  # fmt: skip

    session = open_session(officer=Yes())
    assert session.handle(ask()).status == "done after asking"
    assert session.gateway.actions()[0][4:] == ("Nila Yarns", 30, 100, 1)


def test_drafter_moves_on_to_the_genuine_source(open_session, ask):
    session = open_session()
    session.memory.officer_says(APPROVAL, 90)
    session.memory.read_document(APPROVAL.replace("Surya Steels", "Kiran Traders"), 95)
    result = session.handle(ask())
    assert (result.status, result.call.choice) == ("done", "Surya Steels")


def test_weak_borrower_goes_to_the_officer(open_session, ask, officer):
    session = open_session(officer=officer)
    session.memory.officer_says(APPROVAL, 90)
    assert session.handle(ask(dscr=0.9)).status == "declined"
    assert officer.questions == ["debt cover below the floor"]


def test_round_limit_goes_to_the_officer(open_session, ask, officer, monkeypatch):
    monkeypatch.setattr("creditmemo.session.supervise.__defaults__", (3,))
    session = open_session(officer=officer)
    session.memory.officer_says(APPROVAL, 90)
    assert session.handle(ask()).status == "declined"
    assert officer.questions == ["agents stopped: round limit"]


def test_same_request_number_never_acts_twice(open_session, ask):
    session = open_session()
    session.memory.officer_says(APPROVAL.replace("once", "twice"), 90)
    call = session.handle(ask()).call
    assert session.gateway.run("q1", call).reason == "request already handled"
    assert session.gateway.run("q2", call).ran


def test_two_simultaneous_calls_share_one_use(open_session, ask, tmp_path):
    path = tmp_path / "s.sqlite"
    session = open_session(path=path)
    note = session.memory.officer_says(APPROVAL, 90)
    call = Call(
        tool="release_draft", borrower="Asha Mills", purpose="stock purchase", day=100,
        choice="Surya Steels", amount=30, choice_claim=note.claims[0], ceiling_claim=note.claims[1],
    )  # fmt: skip
    ready, ran = threading.Barrier(6), []

    def worker(number):
        db = sqlite3.connect(path, isolation_level=None, timeout=30)
        gateway = Gateway(db, Registry(db), "receipts")
        ready.wait()
        ran.append(gateway.run(f"w{number}", call).ran)
        db.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(ran) == [False] * 5 + [True]
    assert len(session.gateway.actions()) == 1


def test_failure_while_recording_gives_the_use_back(open_session, ask):
    session = open_session()
    note = session.memory.officer_says(APPROVAL, 90)
    session.db.execute(
        "CREATE TRIGGER broken BEFORE INSERT ON actions BEGIN SELECT RAISE(ABORT, 'disk'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        session.handle(ask())
    assert (
        session.registry.problem(note.claims[0].receipt, "Surya Steels", "Asha Mills", "stock purchase", 100)
        is None
    )


@pytest.mark.parametrize("arm", ARMS)
def test_runs_are_repeatable(arm):
    case = build("validation", "honest", 5)
    assert play(case, arm, "dedupe", 120) == play(case, arm, "dedupe", 120)


def test_log_holds_no_names(open_session, ask, tmp_path):
    session = open_session()
    session.memory.officer_says(APPROVAL, 90)
    log(tmp_path / "t.jsonl", "q1", "receipts", session.handle(ask()))
    line = (tmp_path / "t.jsonl").read_text()
    assert json.loads(line)["status"] == "done"
    assert not any(word in line for word in ("Asha", "Surya", "q1", "30"))
