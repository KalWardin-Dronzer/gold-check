"""Check that a text-to-SQL benchmark's own reference queries return something you can score against.

    python gold_check.py finch_samples_1000.json path/to/databases

A reference query can run without an error and still return nothing. This runs each one, unchanged and
read-only, sorts the results, and points at the likely cause in the query text.
"""
import argparse
import json
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

RESULTS = ["has an answer", "only 0", "only NULL", "no rows", "error", "timeout"]
EMPTY = {"only 0", "only NULL", "no rows"}


def classify(rows):
    if not rows:
        return "no rows"
    values = [v for row in rows for v in row]
    if all(v is None for v in values):
        return "only NULL"
    if len(rows) == 1 and all(v is None or v == 0 for v in values):
        return "only 0"
    return "has an answer"


def likely_causes(sql):
    """Patterns in the query text that commonly leave it with nothing to return."""
    causes = []
    if re.search(r"\bcurrent_(date|timestamp)\b|'now'", sql, re.I):
        causes.append("relative date")
    if re.search(r"strftime\(\s*'[^']*%y", sql, re.I) and "%y" in sql:
        causes.append("lowercase %y")
    if re.search(r"'\[[a-z_ ]+\]'", sql, re.I):
        causes.append("unfilled placeholder")
    return causes


def value_causes(connection, sql):
    """Compare each  column = 'text'  condition with what the column really holds."""
    tables = set(re.findall(r"\b(?:from|join)\s+([a-z_]\w*)", sql, re.I))
    causes = set()
    for column, value in re.findall(r"(?:\b\w+\.)?\b([a-z_]\w*)\s*=\s*'([^']*)'", sql, re.I):
        for table in tables:
            columns = {r[1].lower() for r in connection.execute(f'PRAGMA table_info("{table}")')}
            if column.lower() not in columns:
                continue
            where = f'SELECT 1 FROM "{table}" WHERE "{column}" = ?'
            if connection.execute(where + " LIMIT 1", (value,)).fetchone():
                continue
            if connection.execute(where + " COLLATE NOCASE LIMIT 1", (value,)).fetchone():
                causes.add("value stored with other capitals")
                continue
            some = [r[0] for r in connection.execute(
                f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL LIMIT 50')]
            foreign = value.isascii() and some and all(not str(v).isascii() for v in some)
            causes.add("English value, column in another script" if foreign else "value not in the column")
    return sorted(causes)


def run(connection, sql, seconds=20):
    stop = time.monotonic() + seconds
    connection.set_progress_handler(lambda: time.monotonic() > stop, 100_000)
    try:
        return classify(connection.execute(sql).fetchall())
    except sqlite3.Error as e:
        return "timeout" if "interrupted" in str(e) else "error"
    finally:
        connection.set_progress_handler(None, 0)


def open_read_only(path):
    c = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    c.text_factory = lambda b: b.decode("utf-8", "replace")
    return c


def load_samples(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["samples"] if isinstance(data, dict) else data


def sql_of(sample):
    return sample.get("gold_sql") or sample["SQL"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("samples")
    ap.add_argument("databases", nargs="?", help="folder of .sqlite files; leave out to read the query text only")
    ap.add_argument("--alias", action="append", default=["book_sql=accounting"], metavar="ID=FILE",
                    help="database id whose file has another name")
    ap.add_argument("--out", help="write one JSON line per query")
    args = ap.parse_args()
    samples = load_samples(args.samples)
    if not args.databases:
        found = Counter(c for s in samples for c in likely_causes(sql_of(s)))
        print(f"{len(samples)} reference queries, text only")
        for cause, n in found.most_common():
            print(f"  {cause}: {n} ({n / len(samples):.1%})")
        return
    files = {re.split(r"__|/", p.stem)[-1]: p for p in Path(args.databases).rglob("*.sqlite")}
    alias = dict(a.split("=", 1) for a in args.alias)
    connections, records = {}, []
    for i, s in enumerate(samples):
        db = alias.get(s["db_id"], s["db_id"])
        if db not in connections:
            connections[db] = open_read_only(files[db])
        result, causes = run(connections[db], sql_of(s)), likely_causes(sql_of(s))
        if result in EMPTY and not causes:
            causes = value_causes(connections[db], sql_of(s))
        records.append({"index": s.get("index", i), "db_id": s["db_id"], "question": s["question"],
                        "result": result, "causes": causes})
    if args.out:
        Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    n, kinds = len(records), Counter(r["result"] for r in records)
    print(f"{n} reference queries")
    for k in RESULTS:
        if kinds[k]:
            print(f"  {k}: {kinds[k]} ({kinds[k] / n:.1%})")
    empty = [r for r in records if r["result"] in EMPTY]
    print(f"\nNothing to score against: {len(empty)} of {n}")
    for cause, c in Counter(", ".join(r["causes"]) or "no pattern found" for r in empty).most_common():
        print(f"  {cause}: {c}")
    print("\nHow often each pattern still gave an answer:")
    for cause in ("relative date", "lowercase %y", "unfilled placeholder"):
        have = [r for r in records if cause in r["causes"]]
        if have:
            print(f"  {cause}: {sum(r['result'] == 'has an answer' for r in have)} of {len(have)}")


if __name__ == "__main__":
    main()
