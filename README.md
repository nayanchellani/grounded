# Grounded

Grounded checks a support answer against a policy, one claim at a time. It shows the closest matching evidence, a coverage score and a reason for each verdict. I built it as a take-home project for ID8NXT using an invented retail policy. It runs offline using only the Python standard library. Tested on Python 3.14. No third-party packages, models or API keys are needed.

## Run it

From the repository root, run all seven examples with one command.

```sh
python -m grounded --demo
```

To check a single answer, supply two UTF-8 text files.

```sh
python -m grounded --reference examples/policy.txt --answer examples/answer_mixed.txt
```

```text
SUPPORTED (1.000) You can return unused items within 30 days for a full refund.
evidence: Customers may return unused items within 30 days of delivery for a full refund.
why: Claim terms match with no detected conflict.

PARTIAL (1.000) Return shipping is always free.
evidence: Return shipping is free for defective items; otherwise the customer pays return shipping.
why: Policy limits free service to defective items. Unlicensed qualifiers: always.

Summary: mixed | SUPPORTED=1 PARTIAL=1 UNSUPPORTED=0 CONTRADICTED=0
```

Both claims score 1.000. The score measures how many distinct topic words matched. The separate check for **always** catches the missing condition. A score of 1.000 can still accompany a contradiction.

| Option | Effect |
| --- | --- |
| `--json` | Print a report as JSON. In demo mode, each filename maps to its report. |
| `--strict` | Exit 1 if any claim is UNSUPPORTED or CONTRADICTED. PARTIAL and omission warnings alone leave the exit code at 0. |
| `--omissions` | List related policy requirements, deadlines or exceptions the answer may have skipped. These warnings do not change verdicts. |

Try `python -m grounded --demo --omissions` to see why an answer can be grounded yet incomplete.

## Run the tests

```sh
python -m unittest
```

A successful run ends with this summary (timing omitted).

```text
Ran 27 tests ... OK (expected failures=3)
```

Three tests use `@unittest.expectedFailure` (see [the table below](#where-this-checker-gets-it-wrong)). Each `x` marks one known bug. When a fix makes a test pass, unittest reports an unexpected success. Remove the marker after verifying the fix.

## Project layout

```text
grounded/__init__.py  Public check() function and report types
grounded/checker.py   Claim splitting, evidence matching and verdict rules
grounded/__main__.py  Command-line interface
examples/             Invented policy and seven sample answers
tests/                unittest suite
```

## How it works

1. Split the answer into sentences. Split at a semicolon, `, and` or `, but` when both sides look like claims. Skip questions, common greetings, offers of help and fragments with fewer than three content words.
2. Compare each claim with individual policy sentences and adjacent pairs. Lowercase the text, remove stopwords, apply light stemming and map a few synonyms such as *reimburse* and *refund*.
3. Divide the number of matched distinct topic words by the number in the claim. Pick the highest score. Single sentences usually win ties. For immediate-service claims, prefer a matching processing window.
4. Check numbers, ranges, units, negation, absolutes and permission versus obligation separately. Treat *can* and *may* as equivalent. Hide evidence below 0.50.
5. With `--omissions`, check coverage in the other direction. Look for related policy clauses with obligation, exception or number cues that no claim covers.

Python callers can use `from grounded import check` and call `check(reference, answer, omissions=True)`. The report exposes `claims`, `counts`, `overall`, `omissions` and `to_dict()`.

## Verdicts

The first applicable verdict in this table wins. Reasons can include multiple findings.

| Verdict | Rule |
| --- | --- |
| CONTRADICTED | Coverage of at least 0.70 with opposing negation, a conflicting value in the same unit, or immediate service promised against a processing window of at least a day. |
| UNSUPPORTED | Coverage below 0.50, an unsupported amount or a detected new offer or promise. Very low overlap with the whole policy (below 0.15) can add an OFF_TOPIC flag to the reason. |
| PARTIAL | Coverage from 0.50 up to 0.80, excluding 0.80, or a qualification problem such as unconditional free shipping or a change from *may* to *must*. |
| SUPPORTED | Coverage of at least 0.80 with no detected problem. |

**Grounded means every extracted claim is supported. It does not measure completeness.** The deadline in `answer_omissions.txt` is supported, so the answer is `grounded` even though it skips the Final Sale and gift card exceptions. With `--omissions`, the shipping warning may be noise for someone asking only about the deadline.

An empty claim list gives `no_claims`. If every claim is unsupported or contradicted, the label is `ungrounded`. Other combinations, including an all-PARTIAL answer, give `mixed`.

## Where this checker gets it wrong

Each row is a separate answer tested against [the bundled policy](examples/policy.txt) with `@unittest.expectedFailure`.

| Answer | Observed | Why it is wrong |
| --- | --- | --- |
| The customer pays return shipping for defective items. | SUPPORTED · 1.000 | **Most serious false approval.** The policy says shipping is free for defective items. Words from both sides of *otherwise* match, reversing who pays. This should be CONTRADICTED. |
| Gift cards cannot be sent back. | PARTIAL · 0.500 | The synonym map misses *sent back* as a paraphrase of *returned*. This should be SUPPORTED. |
| Customers may return unused items within 30 days before delivery for a full refund. | SUPPORTED · 1.000 | The checker drops *before* as a stopword. The policy gives no permission for a pre-delivery return, even though the number matches. |

Other limitations

- The checker measures word overlap. A fluent answer can preserve the vocabulary while changing the meaning. It handles *refundable* versus *non-refundable* explicitly but can miss other antonyms such as *allowed* versus *forbidden*.
- There is no general antonym handling. *Customers can return opened items* scores PARTIAL (0.750). The policy requires unused items. Opening an item does not prove use, so the checker cannot infer a definite contradiction or guarantee eligibility.
- It cannot resolve pronouns like *it* across sentences. Evidence spanning three or more sentences may be missed, and adjacent sentences can mix unrelated facts.
- English number words through ninety-nine are supported. *One hundred*, comma-separated amounts such as *$1,000* and equivalent units such as *one week* versus *seven days* can be misread.
- The thresholds were checked on a handful of examples and left unchanged. They may overfit this policy. Omission warnings can also be noisy when different rules share a topic.
