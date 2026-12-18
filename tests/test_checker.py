import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from grounded import check
from grounded.checker import claims, extract_numbers, negated


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
POLICY = (EXAMPLES / "policy.txt").read_text(encoding="utf-8")
RETURN, PROCESSING, SHIPPING, GIFTS, FINAL = POLICY.splitlines()


def example(name):
    answer = (EXAMPLES / f"answer_{name}.txt").read_text(encoding="utf-8")
    return check(POLICY, answer)


class CoreTests(unittest.TestCase):
    def one(self, answer, policy=POLICY):
        result, = check(policy, answer).claims
        return result

    def test_supported(self):
        report = example("supported")
        self.assertEqual(report.overall, "grounded")
        self.assertEqual([c.verdict for c in report.claims], ["SUPPORTED"] * 2)
        self.assertEqual(report.claims[1].evidence, PROCESSING)
        self.assertEqual(report.claims[1].score, 1)

    def test_unsupported_details(self):
        report = example("unsupported")
        self.assertEqual(report.overall, "ungrounded")
        result, = report.claims
        self.assertEqual(result.verdict, "UNSUPPORTED")
        self.assertIsNone(result.evidence)
        self.assertAlmostEqual(result.score, 2 / 7)
        for part in ("free", "replacement", "any", "10%", "store credit bonus"):
            self.assertIn(part, result.reason)

    def test_mixed(self):
        report = example("mixed")
        self.assertEqual(report.overall, "mixed")
        self.assertEqual([c.verdict for c in report.claims], ["SUPPORTED", "PARTIAL"])
        self.assertIn("defective", report.claims[1].reason)
        self.assertIn("always", report.claims[1].reason)

    def test_midband(self):
        results = example("midband").claims
        self.assertEqual([c.score for c in results], [0.5, 2 / 3, 0.75, 0.4])
        self.assertEqual([c.verdict for c in results], ["PARTIAL"] * 3 + ["UNSUPPORTED"])

    def test_deadlines(self):
        result = self.one("You have 90 days to return items.")
        self.assertEqual(result.verdict, "CONTRADICTED")
        self.assertIn("30 days", result.reason)
        self.assertIn("90 days", result.reason)
        self.assertEqual(self.one("You have 30 days to return items.").verdict, "SUPPORTED")

    def test_immediate_refunds(self):
        for timing in ("instantly", "immediately", "the same day"):
            with self.subTest(timing=timing):
                result = self.one(f"Refunds arrive {timing}.")
                self.assertEqual(result.verdict, "CONTRADICTED")
                self.assertEqual(result.evidence, PROCESSING)
                self.assertIn("5-7 business days", result.reason)

    def test_return_deadline_is_not_processing_time(self):
        self.assertEqual(self.one("Refunds arrive instantly.", RETURN).verdict, "PARTIAL")

    def test_matching_processing_window(self):
        result = self.one(PROCESSING.replace("5 to 7", "5-7"))
        self.assertEqual(result.verdict, "SUPPORTED")

    def test_shipping(self):
        self.assertEqual(self.one("Return shipping is free for defective items.").verdict, "SUPPORTED")
        report = check(POLICY, "Return shipping is always free.")
        self.assertEqual(report.overall, "mixed")
        self.assertEqual(report.counts["PARTIAL"], 1)

    def test_numbers(self):
        self.assertEqual(extract_numbers("thirty days, one week, $50, 10%, 5 to 7 business days"),
                         [("30", "day"), ("1", "week"), ("50", "$"), ("10", "%"),
                          ("5-7", "business day")])
        result = self.one("Return unused items for $20 and 15% credit.")
        self.assertIn("$20", result.reason)
        self.assertIn("15%", result.reason)

    def test_negation(self):
        for text in ("cannot", "no returns", "not eligible", "non-refundable"):
            self.assertTrue(negated(text))
        self.assertFalse(negated("Refunds are available."))
        self.assertEqual(self.one("Gift cards can be returned.").verdict, "CONTRADICTED")
        self.assertEqual(self.one("Gift cards cannot be returned.").verdict, "SUPPORTED")
        self.assertEqual(self.one("You cannot return unused items.").verdict, "CONTRADICTED")

    def test_modals(self):
        self.assertEqual(self.one("Customers must return unused items.").verdict, "PARTIAL")

    def test_nonclaims(self):
        for text in ("", "Thanks for contacting us!", "Hello!", "Can I return items?",
                     "Let us know if you need help.", "Unused items."):
            self.assertEqual(check(POLICY, text).overall, "no_claims")
            self.assertEqual(check(POLICY, text).claims, [])

    def test_empty_policy(self):
        result = self.one("You can return unused items.", "")
        self.assertIsNone(result.evidence)
        self.assertEqual(result.verdict, "UNSUPPORTED")

    def test_boundaries(self):
        for text in ("You can return unused items and get a full refund.",
                     "You can return unused items, and original packaging materials."):
            self.assertEqual(list(claims(text)), [text])
        for join in (", and ", ", but ", "; "):
            text = "You CAN return unused items" + join + "return shipping is FREE!"
            self.assertEqual([c.claim for c in check(POLICY, text).claims],
                             ["You CAN return unused items.", "Return shipping is FREE!"])

    def test_mixed_claim_text(self):
        self.assertEqual([c.claim for c in example("mixed").claims], [
            "You can return unused items within 30 days for a full refund.",
            "Return shipping is always free.",
        ])

    def test_adjacent_and_tie(self):
        policy = "Customers return items. We cover shipping."
        self.assertEqual(self.one("Customers return items with shipping.", policy).evidence, policy)
        self.assertEqual(self.one("Customers return items.", policy).evidence, "Customers return items.")

    @unittest.expectedFailure
    def test_reversed_shipping_condition(self):
        # The same words occur on opposite sides of "otherwise".
        result = self.one("The customer pays return shipping for defective items.")
        self.assertEqual(result.verdict, "CONTRADICTED")

    @unittest.expectedFailure
    def test_sent_back_paraphrase(self):
        # "Sent back" should mean "returned" in this policy.
        result = self.one("Gift cards cannot be sent back.")
        self.assertEqual(result.verdict, "SUPPORTED")

    @unittest.expectedFailure
    def test_before_delivery(self):
        # Dropping "before" loses the direction of the deadline.
        result = self.one("Customers may return unused items within 30 days before delivery for a full refund.")
        self.assertNotEqual(result.verdict, "SUPPORTED")


class StretchTests(unittest.TestCase):
    def test_related_exceptions(self):
        answer = "You can return unused items within 30 days."
        self.assertEqual(check(POLICY, answer).omissions, [])
        report = check(POLICY, answer, omissions=True)
        self.assertIn(FINAL, report.omissions)
        self.assertIn(GIFTS, report.omissions)
        self.assertNotIn(RETURN, report.omissions)
        self.assertNotIn(PROCESSING, report.omissions)
        self.assertEqual(report.overall, "grounded")

    def test_covered_and_unrelated(self):
        policy = GIFTS + " Tickets must be validated."
        self.assertEqual(check(policy, GIFTS, omissions=True).omissions, [])
        self.assertEqual(check(POLICY, "", omissions=True).omissions, [])
        self.assertEqual(check(POLICY, POLICY, omissions=True).omissions, [])

    def test_missing_deadline_and_obligation(self):
        policy = "Customers must return unused items within 30 days."
        for answer in ("Customers must return unused items.",
                       "Customers may return unused items within 30 days.",
                       "Customers must return unused items within 90 days."):
            self.assertEqual(check(policy, answer, omissions=True).omissions, [policy])

    def test_off_topic(self):
        result, = example("off_topic").claims
        self.assertEqual(result.verdict, "UNSUPPORTED")
        self.assertIn("OFF_TOPIC", result.reason)
        self.assertNotIn("OFF_TOPIC", example("unsupported").claims[0].reason)


class CliTests(unittest.TestCase):
    def test_omissions(self):
        args = ("--reference", EXAMPLES / "policy.txt", "--answer",
                EXAMPLES / "answer_omissions.txt", "--omissions", "--strict")
        run = self.run_cli(*args)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Possibly omitted required facts:", run.stdout)
        self.assertIn(GIFTS, json.loads(self.run_cli(*args, "--json").stdout)["omissions"])

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "grounded", *args], cwd=ROOT,
                              capture_output=True, text=True)

    def test_demo_json(self):
        run = self.run_cli("--demo", "--json")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["answer_mixed.txt"], example("mixed").to_dict())
        self.assertEqual(self.run_cli("--demo", "--strict").returncode, 1)

    def test_strict(self):
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / "answer.txt"
            for text, code in [("Thanks for contacting us!", 0), ("You have 90 days to return items.", 1),
                               ("Return shipping is always free.", 0)]:
                answer.write_text(text, encoding="utf-8")
                self.assert_strict(answer, code)
            for name, code in [("supported", 0), ("mixed", 0), ("unsupported", 1)]:
                self.assert_strict(EXAMPLES / f"answer_{name}.txt", code)

    def assert_strict(self, path, code):
        run = self.run_cli("--reference", EXAMPLES / "policy.txt", "--answer", path, "--strict")
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertIn("Summary:", run.stdout)
