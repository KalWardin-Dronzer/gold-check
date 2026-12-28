# gold-check

Do a text-to-SQL benchmark's own reference queries return something to score against?

A reference query can run without an error and still return nothing. If a model's query also returns nothing, for any reason, comparing results counts it as correct. If the model finds the right rows, it is counted as wrong.

## Result on Domyn's 1,000-question finance sample

Data: `finch_samples_1000.json` from [domyn/Enterprise-Task-Evaluation](https://huggingface.co/datasets/domyn/Enterprise-Task-Evaluation) and the databases from [domyn/FINCH](https://huggingface.co/datasets/domyn/FINCH), run unchanged on 28 December 2026.

All 1,000 queries run without an error, as the dataset card says. What they return:

| Result | Queries |
|---|---|
| An answer | 382 |
| Only NULL | 333 |
| No rows | 199 |
| Only 0 | 86 |

So 618 of 1,000 give little or nothing to compare. Likely causes, read from the query and the database:

| Cause | Queries | Example |
|---|---|---|
| Date counted from today | 507 | "last year" is worked out from today's date, but the accounting data ends on 26 April 2023 |
| English value, Chinese column | 30 | `education = 'undergraduate'`, while the column holds `本科` |
| Value not in the column | 25 | a customer name that is not in the table |
| Unfilled placeholder | 17 | `payment_method = '[payment_method]'` |
| Lowercase `%y` only | 6 | `STRFTIME('%y', ...)` returns NULL in SQLite |
| Other capitals | 5 | `'1-urgent'`, while the column holds `1-URGENT` |
| No pattern found | 28 | |

63 of the 507 date queries also use `%y`. Only 11 of all 518 queries that count from today return an answer. In the full 75,725-question set, 39,386 queries (52%) count from today.

Fixes worth trying: replace "today" with a fixed date inside the data, use `%Y`, and leave out questions whose reference answer is empty.

## Run it

```
python gold_check.py finch_samples_1000.json path/to/databases --out records.jsonl
python gold_check.py finch_dataset.json          # reads the query text only
python -m pytest
```

Databases are opened read-only. Python's standard library is enough; `pytest` is needed for the tests.

## Limits

- An empty result can be the right answer to some questions, and so can 0. The 86 "only 0" queries need a person to look at them.
- Causes are patterns, not proof. One query can have several.
- It does not re-score any model, so it says nothing about how the published scores would change.
- Queries that count from today can give different results on another day.

I have no connection to Domyn. Their data is CC BY-NC 4.0 and is not copied here. Built with help from an AI assistant.
