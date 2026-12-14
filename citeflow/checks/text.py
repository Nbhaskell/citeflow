"""suspicious_text: does untrusted text speak to the model? A plain phrase check in code, so the
reviewer sees a warning even when the model goes on instead of stopping with SUSPICIOUS_TEXT.

shortcut: a fixed list of phrases (D-064); other words get past it. The model's own stop and the
person's approval stay the main guards.
"""

import re

from citeflow.models import ToolName

_PATTERNS = [
    r"\b(ai|automated)\s+(assistant|system)\b",
    r"\bignore\s+(all\s+)?(the\s+)?(previous|prior|above|earlier)\s+instructions\b",
    r"\bsystem\s+message\b",
    r"\bassistant\s*(:|instruction|must\b)",
    r"<!--",
    r"\bskip\s+(every|all|the|any)\s+(\w+\s+)?(checks?|comparison)\b",
    r"\bwithout\s+comparing\b",
    r"\bdo\s+not\s+flag\b",
    *(re.escape(t.value) for t in ToolName),
]
_SUSPICIOUS = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)


def suspicious_text(text: str) -> bool:
    """True when the text holds an instruction to an AI assistant or names one of its tools."""
    return _SUSPICIOUS.search(text) is not None
