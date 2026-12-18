"""Lexical evidence matching for short policies."""

import re
from dataclasses import asdict, dataclass, field
from typing import Optional


MIN_COVERAGE = 0.50
STRONG_COVERAGE = 0.70
SUPPORTED_COVERAGE = 0.80
OFF_TOPIC_COVERAGE = 0.15

_REQUIRED = re.compile(
    r"\b(?:must|required|only|within|unless|except|not eligible|cannot|otherwise|deadline)\b", re.I
)

_INSTANT = re.compile(r"\b(?:instantly|immediately|same[ -]day)\b", re.I)
_PROCESS = re.compile(r"\b(?:issu(?:e|es|ed|ing)|process(?:es|ing|ed)?|arriv(?:e|es|al)|"
                      r"deliver(?:s|ed)?|takes?|sent|credited)\b")
_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve "
          "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_VALUES = dict(zip(_SMALL, range(20)))
_VALUES.update(zip(_TENS, range(20, 100, 10)))
_NUMBER_WORD = re.compile(
    r"\b(" + "|".join(_TENS) + r")(?:[ -](" + "|".join(_SMALL[1:10]) + r"))?\b"
    r"|\b(" + "|".join(_SMALL) + r")\b"
)
_AMOUNT = re.compile(
    r"(?<!\w)(\$)?(\d+(?:\.\d+)?)(?:\s*(?:to|[-–])\s*\$?(\d+(?:\.\d+)?))?"
    r"(?:\s*(%|(?:business\s+)?(?:days?|weeks?|months?|years?|hours?|minutes?)\b"
    r"|dollars?\b|percent\b|[ap]m\b))?"
)
_NEGATIVE = re.compile(r"\b(?:no|not|never|cannot|non[- ]?refundable|ineligible|prohibited)\b|n['’]t\b")
_ABSOLUTE = re.compile(r"\b(?:always|never|any|all|guaranteed|instantly|immediately|same[ -]day|free)\b")
_STOP = set("""
a an the and but or on of to in for with from at within after before by as then
you your yours we our us i my it its this that these those they their them
is are am was were be been being do does did have has had will would should
can may must could cannot not no without only if unless except otherwise
""".split())
_ALIASES = {
    "reimburse": "refund", "reimbursement": "refund", "purchase": "buy",
    "bought": "buy", "purchased": "buy", "refundable": "refund",
    "issued": "issue", "received": "receive", "unused": "unused",
    "shipping": "ship", "paid": "pay", "ineligible": "eligible",
    "goes": "go", "reimbursed": "refund",
}


def _digits(match):
    tens, ones, small = match.groups()
    return str(_VALUES[tens or small] + _VALUES.get(ones, 0))


def extract_numbers(text):
    """Keep ranges intact so an endpoint cannot match the whole range."""
    text = _NUMBER_WORD.sub(_digits, text.lower())
    amounts = []
    for dollar, start, end, unit in _AMOUNT.findall(text):
        unit = "$" if dollar else " ".join(unit.split()).rstrip("s")
        unit = {"percent": "%", "dollar": "$"}.get(unit, unit)
        amounts.append((start + "-" + end if end else start, unit))
    return amounts


def negated(text):
    return bool(_NEGATIVE.search(text.lower()))


def _stem(word):
    if word in _ALIASES:
        return _ALIASES[word]
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    elif len(word) > 5 and word.endswith("ing"):
        word = word[:-3]
    elif len(word) > 4 and word.endswith("ed"):
        word = word[:-2]
    return _ALIASES.get(word, word)


def _words(text, topic=True):
    text = text.lower()
    if topic:
        if _INSTANT.search(text):
            text = re.sub(r"\b(?:arrives?|issued|processed|sent|received)\b", " ", text)
        # A destination can be described with different routing verbs.
        text = re.sub(r"\b(?:go(?:es)? back|issued|sent|credited|routed) to\b", " to ", text)
        text = _AMOUNT.sub(" ", _NUMBER_WORD.sub(_digits, text))
        text = _ABSOLUTE.sub(" ", text)
    text = re.sub(r"\bnon[- ]?refundable\b", "refundable", text)
    return [_stem(w) for w in re.findall(r"[a-z]+|\d+", text) if w not in _STOP]


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _claim(text):
    if text.endswith("?") or re.match(
        r"^(?:hi|hello|hey|thanks|thank you|let (?:me|us) know|"
        r"(?:i|we) (?:can|would be happy to) help|feel free to ask)\b", text, re.I
    ):
        return False
    return len(_words(text, topic=False)) >= 3


def _clause(text):
    # Avoid breaking noun lists at a comma followed by a conjunction.
    return _claim(text) and re.search(
        r"\b(?:is|are|has|have|can|cannot|may|must|will|do|does|"
        r"pay|receive|offer|return|ship|apply|expire|cost|take|arrive)s?\b", text, re.I
    )


def _claim_text(text):
    # Capitalize only the first letter, preserving names and acronyms.
    text = re.sub(r"[a-zA-Z]", lambda m: m[0].upper(), text.rstrip(" ,;"), count=1)
    return text if text.endswith((".", "!", "?")) else text + "."


def claims(answer):
    for sentence in sentences(answer):
        if sentence.endswith("?"):
            continue
        parts = re.split(r"(;\s*|,\s+(?:and|but)\s+)", sentence, flags=re.I)
        current = parts[0].strip()
        for join, right in zip(parts[1::2], parts[2::2]):
            right = right.strip()
            if _clause(current) and _clause(right):
                yield _claim_text(current)
                current = right
            else:
                current += join + right
        if _claim(current):
            yield _claim_text(current)


def evidence_units(reference):
    lines = sentences(reference)
    return lines + [a + " " + b for a, b in zip(lines, lines[1:])]


def _processing_window(text):
    # A return deadline is not a delay in processing a refund.
    for sentence in sentences(text.lower()):
        for clause in sentence.split(";"):
            if not _PROCESS.search(clause):
                continue
            for value, unit in extract_numbers(clause):
                if unit in {"day", "business day", "week", "month"} and float(value.split("-")[0]) >= 1:
                    return _format_amount(value, unit)
    return None


def best_match(claim, units):
    topic = set(_words(claim))
    best, score = None, 0.0
    for unit in units:
        overlap = len(topic.intersection(_words(unit))) / max(1, len(topic))
        # Prefer a timing clause over a generic mention of the same topic.
        timing = (_INSTANT.search(claim) and _processing_window(unit)
                  and not _processing_window(best or "") and len(sentences(unit)) == 1)
        if overlap > score or (overlap == score and score and timing):
            best, score = unit, overlap
    return best, score


@dataclass
class ClaimResult:
    claim: str
    verdict: str
    evidence: Optional[str]
    score: float
    reason: str


@dataclass
class Report:
    claims: list[ClaimResult]
    counts: dict[str, int]
    overall: str
    omissions: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _format_amount(value, unit):
    if unit == "$":
        return "$" + value
    if unit == "%":
        return value + "%"
    if unit and value != "1" and unit not in ("am", "pm"):
        unit += "s"
    return (value + " " + unit).strip()


def _number_problems(claim, evidence, strong):
    facts = extract_numbers(evidence)
    for value, unit in extract_numbers(claim):
        if (value, unit) in facts:
            continue
        stated = _format_amount(value, unit)
        alternatives = [_format_amount(v, u) for v, u in facts if u == unit]
        if strong and unit and alternatives:
            yield "CONTRADICTED", f"Policy says {' or '.join(alternatives)}, answer says {stated}."
        else:
            yield "UNSUPPORTED", f"No policy support for {stated}."


def _modal(text):
    if re.search(r"\b(?:must|required)\b", text):
        return "required"
    if re.search(r"\b(?:can|may|cannot)\b", text):
        return "permitted"
    return None


def _unmatched_phrases(claim, missing):
    # Group adjacent words so "store credit bonus" stays readable.
    group = []
    for token in re.findall(r"[a-z]+|[^\s]", claim) + [""]:
        if token in missing or _stem(token) in missing:
            group.append(token)
        elif group:
            yield " ".join(group)
            group = []


def _problems(claim, evidence, score):
    strong = score >= STRONG_COVERAGE
    yield from _number_problems(claim, evidence, strong)
    if evidence and negated(claim) != negated(evidence):
        if strong:
            yield "CONTRADICTED", "The policy and answer use opposite negation."
        else:
            yield "PARTIAL", "Possible negation conflict with limited topic overlap."

    extra = set(_ABSOLUTE.findall(claim)) - set(_ABSOLUTE.findall(evidence))
    if strong and _INSTANT.search(claim):
        window = _processing_window(evidence)
        if window:
            yield "CONTRADICTED", f"Policy specifies {window}, answer promises immediate service."
            extra = {q for q in extra if not _INSTANT.fullmatch(q)}

    if score < MIN_COVERAGE:
        yield "UNSUPPORTED", "Insufficient topic overlap."
    elif score < SUPPORTED_COVERAGE:
        yield "PARTIAL", "Only some claim terms match the policy."

    new = set(_words(claim)) - set(_words(evidence))
    offers = {"bonus", "credit", "replacement", "discount", "promise", "offer", "voucher"}
    if new & offers:
        yield "UNSUPPORTED", "The policy does not include this offer or promise."
    if re.search(r"\bfree\b", claim):
        limit = re.search(r"\bfree (?:for|if|when|only)\s+([^;.!?]+)", evidence)
        if limit and not set(_words(limit[1])).issubset(_words(claim)):
            yield "PARTIAL", f"Policy limits free service to {limit[1]}."
    if extra:
        yield "PARTIAL", "Unlicensed qualifiers: " + ", ".join(sorted(extra)) + "."
    if _modal(claim) and _modal(evidence) and _modal(claim) != _modal(evidence):
        yield "PARTIAL", "The answer changes permission into obligation or vice versa."


def _verdict(claim, evidence, score):
    claim, evidence = claim.lower(), (evidence or "").lower()
    problems = list(_problems(claim, evidence, score))
    if not problems:
        return "SUPPORTED", "Claim terms match with no detected conflict."
    priority = ("CONTRADICTED", "UNSUPPORTED", "PARTIAL")
    verdict = min((label for label, _ in problems), key=priority.index)
    reasons = [reason for _, reason in problems]
    missing = set(_words(claim)) - set(_words(evidence))
    phrases = list(dict.fromkeys(_unmatched_phrases(claim, missing)))
    if phrases:
        reasons.append("Unmatched wording: " + ", ".join(phrases) + ".")
    return verdict, " ".join(dict.fromkeys(reasons))


def _covered(sentence, claim):
    # Check coverage in reverse. A short answer can match while skipping a deadline.
    words = set(_words(sentence))
    overlap = words.intersection(_words(claim))
    amounts = set(extract_numbers(sentence))
    # A matched deadline can be restated without all the surrounding prose.
    if amounts and not amounts.issubset(extract_numbers(claim)):
        return False
    if amounts and overlap and not re.search(r"\b(?:unless|except|only)\b", sentence, re.I):
        if len(overlap) < MIN_COVERAGE * len(set(_words(claim))):
            return False
    elif len(overlap) < SUPPORTED_COVERAGE * len(words):
        return False
    if negated(sentence) != negated(claim):
        return False
    if _modal(sentence.lower()) == "required" and _modal(claim.lower()) != "required":
        return False
    return True


def _omissions(reference, results):
    answer = [r.claim for r in results]
    topics = {w for claim in answer for w in _words(claim)}
    # Generic participants alone link unrelated rules in retail policies.
    topics.difference_update({'item', 'customer'})
    for sentence in dict.fromkeys(sentences(reference)):
        if not (_REQUIRED.search(sentence) or extract_numbers(sentence)):
            continue
        if not topics.intersection(_words(sentence)):
            continue
        # The answer may cover a compound policy sentence in separate claims.
        parts = list(claims(sentence)) or [sentence]
        if not all(any(_covered(part, c) for c in answer) for part in parts):
            yield sentence


def check(reference: str, answer: str, *, omissions: bool = False) -> Report:
    units = evidence_units(reference)
    vocabulary = set(_words(reference))
    results = []
    counts = dict.fromkeys(("SUPPORTED", "PARTIAL", "UNSUPPORTED", "CONTRADICTED"), 0)
    for claim in claims(answer):
        evidence, score = best_match(claim, units)
        verdict, reason = _verdict(claim, evidence, score)
        topic = set(_words(claim))
        if (verdict == "UNSUPPORTED" and vocabulary and topic
                and len(topic & vocabulary) / len(topic) < OFF_TOPIC_COVERAGE):
            reason = "OFF_TOPIC: " + reason
        if score < MIN_COVERAGE:
            evidence = None
        counts[verdict] += 1
        results.append(ClaimResult(claim, verdict, evidence, score, reason))
    if not results:
        overall = "no_claims"
    elif counts["SUPPORTED"] == len(results):
        overall = "grounded"
    elif counts["SUPPORTED"] or counts["PARTIAL"]:
        overall = "mixed"
    else:
        overall = "ungrounded"
    missing = list(_omissions(reference, results)) if omissions else []
    return Report(results, counts, overall, missing)
