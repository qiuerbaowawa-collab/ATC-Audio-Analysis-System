"""Offline demo of the analysis logic — no GPU, no model downloads.

It feeds synthetic ASR words + diarization segments (mimicking one
controller talking to three aircraft) through the real alignment ->
role-assignment -> segmentation stages, and prints the controller-only
transcript the pipeline would extract.

Run:
    python examples/demo_offline.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from atc_pipeline.types import Word, DiarizationSegment
from atc_pipeline.pipeline import ATCPipeline
from atc_pipeline import segmentation


def synthetic_words():
    """(text, start, end, speaker_for_truth) — speaker only used to build
    matching diarization segments; the pipeline does not see the truth."""
    script = [
        ("united 985 descend flight level two four zero contact approach", 0.0, 4.0, "SPEAKER_00"),
        ("descend flight level two four zero united 985", 5.0, 8.0, "SPEAKER_01"),
        ("delta 172 turn left heading three one zero", 9.0, 12.0, "SPEAKER_00"),
        ("left heading three one zero delta 172 wilco", 13.0, 16.0, "SPEAKER_02"),
        ("speedbird 23 cleared to land runway two seven left", 17.0, 21.0, "SPEAKER_00"),
        ("cleared to land runway two seven left speedbird 23", 22.0, 25.0, "SPEAKER_03"),
        ("united 985 climb flight level three one zero", 26.0, 29.0, "SPEAKER_00"),
        ("climb flight level three one zero united 985", 30.0, 33.0, "SPEAKER_01"),
    ]
    words, segs = [], []
    for text, start, end, spk in script:
        toks = text.split()
        step = (end - start) / len(toks)
        for i, tok in enumerate(toks):
            words.append(Word(tok, start + i * step, start + (i + 1) * step))
        segs.append(DiarizationSegment(start, end, spk))
    return words, segs


def main():
    words, segments = synthetic_words()

    pipeline = ATCPipeline(transcriber=object(), diarizer=object())
    turns, roles = pipeline.build_turns(words, segments)

    print("=== Role assignment ===")
    print(f"controller -> {roles.controller_speaker}")
    for spk, score in sorted(roles.scores.items(), key=lambda x: -x[1]):
        print(f"  {spk}: score={score:+.2f}  role={roles.roles[spk]}")
        print(f"      {roles.reasons[spk]}")

    print("\n=== Full transcript (all roles) ===")
    for t in turns:
        print(f"[{t.role:10s} {t.speaker}] {t.text}")

    print("\n=== CONTROLLER-ONLY transcript (the deliverable) ===")
    print(segmentation.controller_transcript(turns))

    print("\n=== Controller audio intervals (seconds) ===")
    print(segmentation.controller_intervals(turns))


if __name__ == "__main__":
    main()
