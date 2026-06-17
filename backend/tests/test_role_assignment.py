"""Tests for the dependency-free core: alignment + role assignment.

These run without torch/whisper/pyannote installed. They build synthetic
turns that mimic a realistic ATC frequency (one controller, several pilots)
and check that the controller is identified.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from atc_pipeline.types import Word, DiarizationSegment, Turn
from atc_pipeline.alignment import align
from atc_pipeline.role_assignment import assign_roles, build_speaker_stats


def make_turn(speaker, start, text):
    return Turn(speaker=speaker, start=start, end=start + 3.0, text=text)


def test_controller_identified_in_multi_pilot_dialog():
    # SPEAKER_00 = controller, talks to three different aircraft, issues
    # instructions, names many callsigns. Each pilot only talks back once or
    # twice with their own callsign.
    turns = [
        make_turn("SPEAKER_00", 0, "united 985 descend flight level two four zero contact approach"),
        make_turn("SPEAKER_01", 4, "descend flight level two four zero united 985"),
        make_turn("SPEAKER_00", 8, "delta 172 turn left heading three one zero maintain"),
        make_turn("SPEAKER_02", 12, "left heading three one zero delta 172 wilco"),
        make_turn("SPEAKER_00", 16, "speedbird 23 cleared to land runway two seven left wind calm"),
        make_turn("SPEAKER_03", 20, "cleared to land runway two seven left speedbird 23"),
        make_turn("SPEAKER_00", 24, "united 985 climb flight level three one zero"),
        make_turn("SPEAKER_01", 28, "climb flight level three one zero united 985"),
    ]

    result = assign_roles(turns)
    assert result.controller_speaker == "SPEAKER_00", result.reasons
    assert result.roles["SPEAKER_00"] == "controller"
    assert result.roles["SPEAKER_01"] == "pilot"
    assert result.roles["SPEAKER_02"] == "pilot"
    assert result.roles["SPEAKER_03"] == "pilot"


def test_interlocutor_diversity_signal():
    turns = [
        make_turn("C", 0, "alpha"),
        make_turn("P1", 3, "one"),
        make_turn("C", 6, "bravo"),
        make_turn("P2", 9, "two"),
        make_turn("C", 12, "charlie"),
        make_turn("P3", 15, "three"),
    ]
    stats = build_speaker_stats(turns)
    # Controller is adjacent to 3 distinct pilots; each pilot only to C.
    assert stats["C"].interlocutor_diversity == 3
    assert stats["P1"].interlocutor_diversity == 1
    result = assign_roles(turns)
    assert result.controller_speaker == "C"


def test_single_speaker():
    turns = [make_turn("SPEAKER_00", 0, "test")]
    result = assign_roles(turns)
    assert result.controller_speaker == "SPEAKER_00"
    assert result.roles["SPEAKER_00"] == "controller"


def test_empty():
    result = assign_roles([])
    assert result.controller_speaker is None
    assert result.roles == {}


def test_alignment_groups_words_by_speaker():
    words = [
        Word("descend", 0.0, 0.5),
        Word("flight", 0.5, 0.9),
        Word("level", 0.9, 1.3),
        Word("roger", 4.0, 4.4),  # after a gap, different speaker
    ]
    segments = [
        DiarizationSegment(0.0, 2.0, "SPEAKER_00"),
        DiarizationSegment(3.5, 5.0, "SPEAKER_01"),
    ]
    turns = align(words, segments)
    assert len(turns) == 2
    assert turns[0].speaker == "SPEAKER_00"
    assert "descend flight level" in turns[0].text
    assert turns[1].speaker == "SPEAKER_01"
    assert turns[1].text == "roger"


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
