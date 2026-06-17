"""Controller-vs-pilot role assignment.

This is the analytical heart of the system and is deliberately free of ML
dependencies so it can be reasoned about and unit tested in isolation.

The problem
-----------
Diarization gives us anonymous voiceprint clusters (SPEAKER_00, SPEAKER_01,
...). We must decide which single cluster is the air-traffic *controller*;
every other cluster is a *pilot*.

Key domain facts exploited
--------------------------
A single ATC frequency has exactly ONE controller but MANY pilots.
Therefore the controller cluster uniquely tends to:

  1. Talk to EVERYONE  -> highest interlocutor diversity (the controller is
     adjacent in the timeline to the most distinct other speakers; a pilot
     essentially only ever talks to the controller).
  2. Dominate the channel -> most turns and most total speech time.
  3. Address MANY callsigns -> the controller names different aircraft; each
     pilot only ever uses their own single callsign.
  4. Speak imperatively -> high density of instruction/clearance cues
     ("cleared", "contact", "descend"...) vs pilots' readback/request cues.

We z-score-normalize each signal across speakers and take a weighted sum.
The argmax is the controller. We also expose the per-speaker scores and a
human-readable reason so the decision is auditable.
"""

from __future__ import annotations

from typing import Dict, List
import statistics

from .types import Turn, SpeakerStats, RoleResult
from .text_norm import extract_callsigns, count_cues


# Relative importance of each signal. Interlocutor diversity is the single
# most reliable structural discriminator, so it dominates; linguistic cues
# break ties and guard against degenerate two-speaker recordings.
WEIGHTS = {
    "interlocutor_diversity": 1.0,
    "n_callsigns": 0.9,
    "controller_cue_ratio": 0.8,
    "dominance": 0.6,        # turns + speech share
}


def build_speaker_stats(turns: List[Turn]) -> Dict[str, SpeakerStats]:
    """Aggregate per-speaker signals from an ordered list of turns."""
    stats: Dict[str, SpeakerStats] = {}

    def get(spk: str) -> SpeakerStats:
        if spk not in stats:
            stats[spk] = SpeakerStats(speaker=spk)
        return stats[spk]

    # Per-turn aggregation.
    for t in turns:
        s = get(t.speaker)
        s.n_turns += 1
        s.total_speech += t.duration
        s.n_words += len(t.text.split())
        s.callsigns |= extract_callsigns(t.text)
        c_hits, p_hits = count_cues(t.text)
        s.controller_phrase_hits += c_hits
        s.pilot_phrase_hits += p_hits

    # Interlocutor diversity: who is adjacent to whom in the turn timeline.
    for prev, cur in zip(turns, turns[1:]):
        if prev.speaker != cur.speaker:
            get(prev.speaker).interlocutors.add(cur.speaker)
            get(cur.speaker).interlocutors.add(prev.speaker)

    return stats


def _zscores(values: Dict[str, float]) -> Dict[str, float]:
    """Population z-scores; returns zeros if there is no spread."""
    vals = list(values.values())
    if len(vals) < 2:
        return {k: 0.0 for k in values}
    mean = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0:
        return {k: 0.0 for k in values}
    return {k: (v - mean) / sd for k, v in values.items()}


def assign_roles(turns: List[Turn]) -> RoleResult:
    """Decide which speaker is the controller; label the rest as pilots.

    Returns a RoleResult. Does not mutate the input turns (the pipeline
    applies the roles back onto turns separately).
    """
    stats = build_speaker_stats(turns)
    speakers = list(stats.keys())

    if not speakers:
        return RoleResult(controller_speaker=None, roles={}, scores={})
    if len(speakers) == 1:
        spk = speakers[0]
        return RoleResult(
            controller_speaker=spk,
            roles={spk: "controller"},
            scores={spk: 1.0},
            reasons={spk: "only speaker in recording"},
        )

    # Raw signal vectors.
    diversity = {s: float(st.interlocutor_diversity) for s, st in stats.items()}
    callsigns = {s: float(st.n_callsigns) for s, st in stats.items()}
    dominance = {
        s: st.n_turns + st.total_speech / max(1.0, _avg_turn_len(stats))
        for s, st in stats.items()
    }
    cue_ratio = {
        s: (st.controller_phrase_hits + 0.5)
        / (st.controller_phrase_hits + st.pilot_phrase_hits + 1.0)
        for s, st in stats.items()
    }

    z_div = _zscores(diversity)
    z_call = _zscores(callsigns)
    z_dom = _zscores(dominance)
    z_cue = _zscores(cue_ratio)

    scores: Dict[str, float] = {}
    reasons: Dict[str, str] = {}
    for s in speakers:
        score = (
            WEIGHTS["interlocutor_diversity"] * z_div[s]
            + WEIGHTS["n_callsigns"] * z_call[s]
            + WEIGHTS["controller_cue_ratio"] * z_cue[s]
            + WEIGHTS["dominance"] * z_dom[s]
        )
        scores[s] = score
        reasons[s] = (
            f"interlocutors={stats[s].interlocutor_diversity}, "
            f"callsigns={stats[s].n_callsigns}, "
            f"turns={stats[s].n_turns}, "
            f"ctrl_cues={stats[s].controller_phrase_hits}, "
            f"pilot_cues={stats[s].pilot_phrase_hits}"
        )

    controller = max(scores, key=scores.get)
    roles = {s: ("controller" if s == controller else "pilot") for s in speakers}

    return RoleResult(
        controller_speaker=controller,
        roles=roles,
        scores=scores,
        reasons=reasons,
    )


def _avg_turn_len(stats: Dict[str, SpeakerStats]) -> float:
    total_speech = sum(st.total_speech for st in stats.values())
    total_turns = sum(st.n_turns for st in stats.values())
    if total_turns == 0:
        return 1.0
    return max(0.5, total_speech / total_turns)


__all__ = ["assign_roles", "build_speaker_stats", "WEIGHTS"]
