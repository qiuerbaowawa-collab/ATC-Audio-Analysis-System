"""Extract ONLY the controller's audio and text from the analyzed turns.

Given turns that already carry a `role`, this:
  * collects the controller turns,
  * writes the controller transcript (text),
  * cuts and concatenates the controller's audio into a single clean file.

The audio cut uses soundfile/numpy (lazy import). A small `pad` is added
around each turn so words are not clipped, and a short silence is inserted
between turns for listenability.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from .types import Turn


def controller_turns(turns: List[Turn]) -> List[Turn]:
    """Return only the turns whose role is 'controller', time-ordered."""
    return sorted(
        (t for t in turns if t.role == "controller"), key=lambda t: t.start
    )


def controller_transcript(turns: List[Turn]) -> str:
    """Plain-text controller transcript with timestamps."""
    lines = []
    for t in controller_turns(turns):
        lines.append(f"[{_fmt(t.start)} - {_fmt(t.end)}] {t.text}")
    return "\n".join(lines)


def _fmt(sec: float) -> str:
    m, s = divmod(sec, 60)
    return f"{int(m):02d}:{s:05.2f}"


def extract_controller_audio(
    audio_path: str,
    turns: List[Turn],
    out_path: str,
    pad: float = 0.15,
    gap: float = 0.30,
) -> Optional[str]:
    """Cut the controller's segments out of `audio_path` into `out_path`.

    Returns `out_path` on success, or None if there is nothing to extract.
    Heavy imports (soundfile/numpy) are lazy so this module stays importable.
    """
    ctrl = controller_turns(turns)
    if not ctrl:
        return None

    import numpy as np
    import soundfile as sf

    data, sr = sf.read(audio_path, always_2d=False)
    if data.ndim > 1:  # downmix to mono
        data = data.mean(axis=1)

    silence = np.zeros(int(gap * sr), dtype=data.dtype)
    chunks = []
    for t in ctrl:
        a = max(0, int((t.start - pad) * sr))
        b = min(len(data), int((t.end + pad) * sr))
        if b > a:
            chunks.append(data[a:b])
            chunks.append(silence)

    if not chunks:
        return None

    out = np.concatenate(chunks)
    sf.write(out_path, out, sr)
    return out_path


def controller_intervals(turns: List[Turn]) -> List[Tuple[float, float]]:
    """(start, end) intervals of controller speech, for callers that want
    to do their own audio cutting / visualization."""
    return [(t.start, t.end) for t in controller_turns(turns)]


__all__ = [
    "controller_turns",
    "controller_transcript",
    "extract_controller_audio",
    "controller_intervals",
]
