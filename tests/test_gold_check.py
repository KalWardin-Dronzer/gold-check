import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gold_check as gc


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "shop.sqlite"
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE t(day TEXT, amount REAL); INSERT INTO t VALUES ('2023-04-26', 5), ('2022-01-01', 7);")
    c.commit()
    c.close()
    return gc.open_read_only(path)


@pytest.mark.parametrize("sql,expected", [
    ("SELECT SUM(amount) FROM t", "has an answer"),
    ("SELECT SUM(amount) FROM t WHERE day > '2030-01-01'", "only NULL"),
    ("SELECT COUNT(*) FROM t WHERE day > '2030-01-01'", "only 0"),
    ("SELECT day FROM t WHERE day > '2030-01-01'", "no rows"),
    ("SELECT missing FROM t", "error"),
])
def test_results_are_sorted(db, sql, expected):
    assert gc.run(db, sql) == expected


def test_zero_among_other_rows_is_an_answer():
    assert gc.classify([("a", 0), ("b", 3)]) == "has an answer"
    assert gc.classify([(None,), (None,)]) == "only NULL"


def test_the_database_cannot_be_changed(db):
    assert gc.run(db, "DELETE FROM t") == "error"
    assert gc.run(db, "SELECT COUNT(*) FROM t") == "has an answer"


def test_slow_queries_stop(db):
    slow = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n) SELECT COUNT(*) FROM n"
    assert gc.run(db, slow, seconds=0.2) == "timeout"


def test_causes_are_read_from_the_text():
    assert gc.likely_causes("SELECT 1 WHERE d > DATE(CURRENT_DATE, '-1 year')") == ["relative date"]
    assert gc.likely_causes("SELECT STRFTIME('%y', d) FROM t") == ["lowercase %y"]
    assert gc.likely_causes("SELECT STRFTIME('%Y', d) FROM t") == []
    assert gc.likely_causes("SELECT 1 WHERE m = '[payment_method]'") == ["unfilled placeholder"]


def test_sqlite_gives_null_for_lowercase_y(db):
    assert gc.run(db, "SELECT STRFTIME('%Y', day) FROM t") == "has an answer"
    assert gc.run(db, "SELECT STRFTIME('%y', day) FROM t") == "only NULL"


def test_values_are_compared_with_the_column(tmp_path):
    path = tmp_path / "fund.sqlite"
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE person(education TEXT, priority TEXT, name TEXT);"
                    "INSERT INTO person VALUES ('本科', '1-URGENT', 'Li Na'), ('博士', '2-HIGH', '王帅');")
    c.commit()
    c.close()
    db = gc.open_read_only(path)
    assert gc.value_causes(db, "SELECT name FROM person WHERE education = 'undergraduate'") == ["English value, column in another script"]
    assert gc.value_causes(db, "SELECT name FROM person AS p WHERE p.priority = '1-urgent'") == ["value stored with other capitals"]
    assert gc.value_causes(db, "SELECT education FROM person WHERE name = 'nobody'") == ["value not in the column"]
    assert gc.value_causes(db, "SELECT name FROM person WHERE priority = '2-HIGH'") == []
