"""Shared data structures for the pipeline.

Kept dependency-free (stdlib dataclasses only) so every stage and the unit
tests can import them without pulling in torch / whisper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Dict


@dataclass
class Word:
    """A single recognized word with its timing."""

    text: str
    start: float
    end: float
    probability: float = 1.0


@dataclass
class DiarizationSegment:
    """A contiguous span attributed to one diarized speaker (by voiceprint)."""

    start: float
    end: float
    speaker: str  # raw diarization label, e.g. "SPEAKER_00"

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class Turn:
    """One speaking turn: a speaker + the text said during it.

    Produced by aligning ASR words onto diarization segments. `role` is
    filled in later by role assignment ("controller" / "pilot" / "unknown").
    """

    speaker: str
    start: float
    end: float
    text: str
    words: List[Word] = field(default_factory=list)
    role: str = "unknown"

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class SpeakerStats:
    """Aggregated, per-speaker signals used for role assignment."""

    speaker: str
    n_turns: int = 0
    total_speech: float = 0.0          # seconds of speech
    # set of distinct other speakers this speaker is adjacent to in the
    # turn timeline (its "interlocutors")
    interlocutors: set = field(default_factory=set)
    # distinct callsigns this speaker uttered
    callsigns: set = field(default_factory=set)
    controller_phrase_hits: int = 0    # instruction-style cue count
    pilot_phrase_hits: int = 0         # readback/request cue count
    n_words: int = 0

    @property
    def interlocutor_diversity(self) -> int:
        return len(self.interlocutors)

    @property
    def n_callsigns(self) -> int:
        return len(self.callsigns)


@dataclass
class RoleResult:
    """Outcome of role assignment."""

    controller_speaker: Optional[str]
    roles: Dict[str, str]                 # speaker label -> role
    scores: Dict[str, float]              # speaker label -> controller score
    reasons: Dict[str, str] = field(default_factory=dict)
