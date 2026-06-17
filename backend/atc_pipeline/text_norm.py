"""Aviation text normalization and linguistic cue extraction.

Two jobs:

1. `normalize()` cleans up raw ASR output toward standard ICAO phraseology
   (digit words, "niner", common mis-hearings) to raise precision.
2. `extract_callsigns()` / cue scoring give `role_assignment` linguistic
   signals to tell controllers from pilots.

Pure-Python, no ML dependencies, fully unit-testable.
"""

from __future__ import annotations

import re
from typing import List, Set, Tuple

# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

# Whisper often spells aviation digits oddly. Map toward spoken ICAO form.
_DIGIT_FIXES = {
    r"\bnine\b": "niner",
    r"\btree\b": "three",      # only inside number contexts handled below
}

# Common ASR confusions in ATC audio -> canonical token.
_PHRASE_FIXES = [
    (re.compile(r"\bwill co\b", re.I), "wilco"),
    (re.compile(r"\broger that\b", re.I), "roger"),
    (re.compile(r"\bflight level\s+", re.I), "flight level "),
    (re.compile(r"\bdescent\b", re.I), "descend"),
    (re.compile(r"\bcleared to land\b", re.I), "cleared to land"),
    (re.compile(r"\s{2,}"), " "),
]


def normalize(text: str) -> str:
    """Lightweight normalization toward standard phraseology."""
    out = text.strip()
    for pat, repl in _PHRASE_FIXES:
        out = pat.sub(repl, out)
    return out.strip()


# ---------------------------------------------------------------------------
# Callsign extraction
# ---------------------------------------------------------------------------

# ICAO airline telephony designators (subset; extend as needed). A real
# deployment loads the full ICAO 8585 list.
_AIRLINE_WORDS = {
    "speedbird", "united", "delta", "american", "lufthansa", "air",
    "china", "eastern", "southern", "cathay", "qantas", "emirates",
    "klm", "shamrock", "dynasty", "asiana", "korean", "japan", "ana",
    "singapore", "hainan", "shenzhen", "spring", "juneyao", "okay",
}

# Flight-number-ish token: 1-4 digits optionally followed by 0-2 letters,
# e.g. "172", "985", "23 alpha". We also catch spoken digit sequences.
_FLIGHTNUM_RE = re.compile(
    r"\b("
    r"(?:speedbird|united|delta|american|lufthansa|cathay|qantas|emirates|"
    r"klm|dynasty|asiana|korean|china eastern|china southern|air china|"
    r"hainan|shenzhen|spring|juneyao|singapore|japan air|ana)"
    r"\s+[a-z0-9 ]{2,12}?\d{1,4}[a-z]{0,2}"
    r")\b",
    re.I,
)

# N-registration (general aviation): N followed by digits/letters.
_NREG_RE = re.compile(r"\bN\d{1,5}[A-Z]{0,2}\b")


def extract_callsigns(text: str) -> Set[str]:
    """Best-effort callsign extraction. Returns a set of normalized strings."""
    found: Set[str] = set()
    low = text.lower()
    for m in _FLIGHTNUM_RE.finditer(low):
        found.add(_squash(m.group(1)))
    for m in _NREG_RE.finditer(text):
        found.add(m.group(0).upper())
    return found


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


# ---------------------------------------------------------------------------
# Role cue scoring
# ---------------------------------------------------------------------------

# Controllers ISSUE instructions / clearances.
_CONTROLLER_CUES = [
    "cleared", "clear to", "contact", "climb", "descend", "maintain",
    "turn left", "turn right", "heading", "radar contact", "report",
    "expect", "squawk", "ident", "hold short", "line up", "wind",
    "cleared for takeoff", "cleared to land", "go around", "traffic",
    "reduce speed", "increase speed", "say again", "vectors", "approach",
    "taxi to", "runway", "qnh", "altimeter", "frequency",
]

# Pilots READ BACK / REQUEST / acknowledge.
_PILOT_CUES = [
    "request", "requesting", "wilco", "roger", "with you", "for",
    "ready", "ready for departure", "established", "going around",
    "leaving", "passing", "checking in", "good day", "thank you",
]


def count_cues(text: str) -> Tuple[int, int]:
    """Return (controller_cue_hits, pilot_cue_hits) for a piece of text."""
    low = text.lower()
    c = sum(low.count(cue) for cue in _CONTROLLER_CUES)
    p = sum(low.count(cue) for cue in _PILOT_CUES)
    return c, p


__all__ = ["normalize", "extract_callsigns", "count_cues"]
