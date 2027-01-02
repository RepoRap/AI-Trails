import sqlite3

import pytest

from creditmemo.topologies import Agent, Board, StaleWrite, supervise


@pytest.fixture
def board():
    b = Board(sqlite3.connect(":memory:", isolation_level=None), "q")
    b.write("supervisor", "start", 0, {})
    return b


def test_stale_write_is_rejected(board):
    _, seen = board.read("start")
    board.write("one", "start", 1, seen)
    with pytest.raises(StaleWrite):
        board.write("two", "result", "based on the old start", seen)
    assert board.read("result")[0]["result"] is None


def test_loop_stops_when_nothing_changes(board):
    done = supervise(board, [Agent("double", ("start",), "twice", lambda v: v["start"] * 2)])
    assert (done.ended, done.rounds, board.read("twice")[0]["twice"]) == ("agreed", 1, 0)


def test_repeated_state_stops_the_loop(board):
    flip = Agent("flip", ("b",), "a", lambda v: not v["b"])
    flop = Agent("flop", ("a",), "b", lambda v: v["a"])
    board.write("supervisor", "b", False, {})
    done = supervise(board, [flip, flop])
    assert done.ended == "repeated state"


def test_endless_change_hits_the_round_limit(board):
    count = Agent("count", ("start",), "start", lambda v: v["start"] + 1)
    assert supervise(board, [count], max_rounds=12) == ("round limit", 12)


def test_every_version_is_kept(board):
    supervise(board, [Agent("double", ("start",), "twice", lambda v: 7)])
    rows = board._db.execute("SELECT version, key, agent FROM board ORDER BY version").fetchall()
    assert rows == [(1, "start", "supervisor"), (2, "twice", "double")]
