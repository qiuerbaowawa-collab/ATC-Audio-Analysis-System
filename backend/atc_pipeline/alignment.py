"""Align ASR words onto diarization segments to produce speaker turns.

ASR gives us *what* was said with word-level timestamps; diarization gives
us *who* spoke when (by voiceprint). We assign each word to the speaker
whose segment overlaps it most, then group consecutive same-speaker words
into turns.

Pure-Python; no ML dependencies.
"""

from __future__ import annotations

from typing import List, Optional

from .types import Word, DiarizationSegment, Turn
from .text_norm import normalize


def _word_speaker(word: Word, segments: List[DiarizationSegment]) -> Optional[str]:
    """Speaker whose segment overlaps `word` the most (None if no overlap)."""
    best_spk: Optional[str] = None
    best_overlap = 0.0
    wmid = 0.5 * (word.start + word.end)
    nearest_spk: Optional[str] = None
    nearest_dist = float("inf")

    for seg in segments:
        overlap = min(word.end, seg.end) - max(word.start, seg.start)
        if overlap > best_overlap:
            best_overlap = overlap
            best_spk = seg.speaker
        # Track nearest segment as a fallback for words that fall in a gap.
        if seg.start <= wmid <= seg.end:
            dist = 0.0
        else:
            dist = min(abs(wmid - seg.start), abs(wmid - seg.end))
        if dist < nearest_dist:
            nearest_dist = dist
            nearest_spk = seg.speaker

    if best_spk is not None:
        return best_spk
    return nearest_spk


def align(
    words: List[Word],
    segments: List[DiarizationSegment],
    max_gap: float = 1.5,
) -> List[Turn]:
    """Merge ASR words + diarization into speaker turns.

    `max_gap`: a silence longer than this between two same-speaker words
    starts a new turn (so a controller's two separate transmissions don't
    fuse into one turn).
    """
    if not words:
        return []

    segments = sorted(segments, key=lambda s: s.start)
    turns: List[Turn] = []
    cur: Optional[Turn] = None

    for w in sorted(words, key=lambda x: x.start):
        spk = _word_speaker(w, segments) or "SPEAKER_UNK"
        new_turn = (
            cur is None
            or cur.speaker != spk
            or (w.start - cur.end) > max_gap
        )
        if new_turn:
            if cur is not None:
                cur.text = normalize(cur.text)
                turns.append(cur)
            cur = Turn(speaker=spk, start=w.start, end=w.end, text=w.text, words=[w])
        else:
            cur.end = w.end
            cur.text = f"{cur.text} {w.text}".strip()
            cur.words.append(w)

    if cur is not None:
        cur.text = normalize(cur.text)
        turns.append(cur)

    return turns


__all__ = ["align"]
