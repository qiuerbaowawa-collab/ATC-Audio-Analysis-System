"""Tests for the upgraded controller identification in batch/atc_batch.py.

Runs without numpy/soundfile/mlx/pyannote because those are lazily imported
inside the functions that use them. We feed synthetic utterances that
reproduce the readback trap (pilots echo controller instructions) and check
the controller is still identified via interlocutor + callsign diversity.
"""

import os
import sys

_BATCH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "batch"))
sys.path.insert(0, _BATCH)

import atc_batch as ab
import icao_abbrev as ia


def utt(speaker, start, text):
    return {"speaker": speaker, "start": start, "end": start + 3.0, "text": text}


def test_extract_callsigns_icao_abbreviation():
    # Spoken telephony -> ICAO 3-letter code.
    cs = ia.extract_callsigns("China Eastern 523 descend, Air China 891 contact")
    assert "ces 523" in cs        # China Eastern -> CES
    assert "cca 891" in cs        # Air China -> CCA
    # Already-abbreviated codes are recognized too.
    assert "csn 110" in ia.extract_callsigns("CSN 110 taxi via Y 12")


def test_normalize_text_rules():
    # China Southern -> CSN, holding point Lima 4 -> L4, split taxiway L 13 -> L13.
    out = ia.normalize_text("China Southern 523 hold short of lima 4 then L 13")
    assert "CSN 523" in out
    assert "L4" in out
    assert "L13" in out


def test_qnh_not_a_callsign():
    # QNH / ILS look like 3-letter codes but must not be treated as callsigns.
    assert ia.extract_callsigns("QNH 1013 ILS 27") == set()


def test_waypoint_counting():
    wp = ia.count_waypoints("taxi via Y 12 Y 12 then papa 9")
    assert wp["Y12"] == 2
    assert wp["P9"] == 1


def test_controller_survives_readback_trap():
    # Pilots read back the controller's instructions verbatim, so their text
    # is loaded with controller keywords (descend/climb/cleared/heading).
    # Naive keyword counting could be fooled; the multi-signal version should
    # still pick SPEAKER_00 because it alone talks to every aircraft and names
    # many distinct callsigns.
    utts = [
        utt("SPEAKER_00", 0, "china eastern 523 descend flight level 240 contact approach"),
        utt("SPEAKER_01", 4, "descend flight level 240 contact approach china eastern 523"),
        utt("SPEAKER_00", 8, "air china 891 climb flight level 360 cleared direct bekla"),
        utt("SPEAKER_02", 12, "climb flight level 360 cleared direct bekla air china 891"),
        utt("SPEAKER_00", 16, "china southern 12 turn left heading 310 reduce speed 250"),
        utt("SPEAKER_03", 20, "left heading 310 reduce speed 250 china southern 12"),
        utt("SPEAKER_00", 24, "china eastern 523 climb flight level 300"),
        utt("SPEAKER_01", 28, "climb flight level 300 china eastern 523"),
    ]
    controller, stats = ab.identify_controller(utts)
    assert controller == "SPEAKER_00", {s: stats[s].get("score") for s in stats}
    # The controller talks to 3 distinct aircraft; each pilot to only 1.
    assert stats["SPEAKER_00"]["diversity"] == 3
    assert stats["SPEAKER_01"]["diversity"] == 1
    # The controller names many distinct callsigns; each pilot uses one.
    assert stats["SPEAKER_00"]["n_callsigns"] >= 3
    assert stats["SPEAKER_02"]["n_callsigns"] == 1


def test_single_speaker():
    controller, stats = ab.identify_controller([utt("SPEAKER_00", 0, "test")])
    assert controller == "SPEAKER_00"


def test_empty():
    controller, stats = ab.identify_controller([])
    assert controller is None


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
