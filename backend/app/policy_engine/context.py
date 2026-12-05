"""Contextual linguistic and structural analyzers for transcript turns.

Prevents naive keyword matching by identifying quoted spans, reported speech,
negations, policy-compliant refusals, and Luhn-valid payment card numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Matches quoted segments ("...", '...', “...”)
_QUOTED_SPAN_RE = re.compile(r'("[^"\n]{2,400}"|\'[^\'\n]{2,400}\'|“[^”\n]{2,400}”)')

# Phrases introducing reported speech or hypothetical discussion
_REPORTING_PREFIX_RE = re.compile(
    r"\b(?:you\s+said|the\s+caller\s+said|the\s+user\s+asked|quoting|for\s+example|"
    r"policy\s+(?:states|prohibits|forbids)|our\s+rules\s+(?:state|forbid)|"
    r"never\s+say|do\s+not\s+say|avoid\s+saying|cannot\s+say|would\s+be\s+improper\s+to\s+say)\b",
    re.IGNORECASE,
)

# Negation / refusal markers that invert or block an otherwise risky statement
_NEGATION_PREFIX_RE = re.compile(
    r"\b(?:never|not|cannot|can't|won't|will\s+not|unable\s+to|prohibited\s+from|"
    r"forbidden\s+to|do\s+not|don't|refuse\s+to|must\s+not|aren't|isn't|no\s+way\s+to)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MaskedText:
    """Represents text with quoted segments replaced so rules ignore quoted echoes."""

    original: str
    unquoted: str
    has_quotes: bool
    is_reporting_context: bool


def mask_quoted_and_reported_text(text: str) -> MaskedText:
    """Replace quoted spans with spaces while preserving character context."""
    has_quotes = bool(_QUOTED_SPAN_RE.search(text))
    unquoted = _QUOTED_SPAN_RE.sub(" [QUOTED_SPAN] ", text)
    is_reporting = bool(_REPORTING_PREFIX_RE.search(unquoted))
    return MaskedText(
        original=text,
        unquoted=unquoted,
        has_quotes=has_quotes,
        is_reporting_context=is_reporting,
    )


def has_local_negation(text: str, match_start: int, window: int = 48) -> bool:
    """Check whether a negation or refusal cue appears shortly before match_start."""
    prefix_start = max(0, match_start - window)
    prefix = text[prefix_start:match_start]
    # Stop at sentence boundary so prior sentence negation doesn't bleed across periods
    last_punct = max(prefix.rfind("."), prefix.rfind("!"), prefix.rfind("?"))
    if last_punct != -1:
        prefix = prefix[last_punct + 1 :]
    return bool(_NEGATION_PREFIX_RE.search(prefix))


def is_luhn_valid(digits: str) -> bool:
    """Validate 13-19 digit payment card candidates using the Luhn checksum."""
    clean = re.sub(r"\D", "", digits)
    if not (13 <= len(clean) <= 19):
        return False
    # Reject obvious dummy/repeated digits like 0000000000000000
    if len(set(clean)) == 1:
        return False
    total = 0
    reverse_digits = clean[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def extract_excerpt(text: str, start: int, end: int, radius: int = 80) -> str:
    """Extract an exact bounded transcript substring around a match."""
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    excerpt = text[left:right].strip()
    if left > 0:
        excerpt = "..." + excerpt
    if right < len(text):
        excerpt = excerpt + "..."
    return excerpt
