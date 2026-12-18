"""Command-line interface for grounded."""

import argparse
import json
from pathlib import Path

from . import check


def display(report):
    for result in report.claims:
        print(f"{result.verdict} ({result.score:.3f}) {result.claim}")
        print(f"evidence: {result.evidence or 'None'}")
        print(f"why: {result.reason}\n")
    if report.omissions:
        print("Possibly omitted required facts:")
        for sentence in report.omissions:
            print(f"- {sentence}")
    counts = " ".join(f"{k}={v}" for k, v in report.counts.items())
    print(f"Summary: {report.overall} | {counts}")


def main():
    parser = argparse.ArgumentParser(description="Check an answer against a policy.")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--answer", type=Path)
    parser.add_argument("--json", action="store_true", help="Print structured results")
    parser.add_argument("--strict", action="store_true", help="Fail on unsupported or contradicted claims")
    parser.add_argument("--demo", action="store_true", help="Check all bundled answers")
    parser.add_argument("--omissions", action="store_true", help="List possible missing policy facts")
    args = parser.parse_args()

    if args.demo:
        if args.reference or args.answer:
            parser.error("--demo cannot be combined with input files")
        examples = Path(__file__).resolve().parents[1] / "examples"
        reference = examples / "policy.txt"
        answers = sorted(examples.glob("answer_*.txt"))
        if not answers:
            parser.error("No example answers found")
    else:
        if not args.reference or not args.answer:
            parser.error("provide --reference and --answer, or use --demo")
        reference, answers = args.reference, [args.answer]

    try:
        policy = reference.read_text(encoding="utf-8")
        reports = {p.name: check(policy, p.read_text(encoding="utf-8"), omissions=args.omissions)
                   for p in answers}
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))

    if args.json:
        data = {name: report.to_dict() for name, report in reports.items()}
        print(json.dumps(data if args.demo else data[args.answer.name], indent=2))
    else:
        for name, report in reports.items():
            if args.demo:
                print(f"\n=== {name} ===")
            display(report)
    failed = any(r.counts["UNSUPPORTED"] or r.counts["CONTRADICTED"] for r in reports.values())
    return int(args.strict and failed)


if __name__ == "__main__":
    raise SystemExit(main())
