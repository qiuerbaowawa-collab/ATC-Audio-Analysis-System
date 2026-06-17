"""ATC audio analysis pipeline.

End-to-end processing for air-traffic-control radio recordings:

    audio file
        -> high-accuracy speech-to-text          (asr.py)
        -> speaker diarization by voiceprint      (diarization.py)
        -> word/speaker alignment                 (alignment.py)
        -> controller-vs-pilot role assignment    (role_assignment.py)
        -> extract ONLY the controller's audio+text (segmentation.py)

The orchestrator lives in `pipeline.py`; a CLI in `cli.py`.

Design note
-----------
A single ATC frequency has exactly ONE controller but potentially MANY
pilots. The controller's voiceprint is consistent across the whole
recording, the controller takes the most turns, and the controller is the
only speaker who converses with every other speaker. `role_assignment`
combines these structural signals with linguistic cues to pick the
controller cluster. That pure logic has no ML dependencies and is unit
tested.
"""

from .types import Turn, SpeakerStats, DiarizationSegment, Word, RoleResult
from .role_assignment import assign_roles
from .pipeline import ATCPipeline, PipelineResult

__all__ = [
    "Turn",
    "SpeakerStats",
    "DiarizationSegment",
    "Word",
    "RoleResult",
    "assign_roles",
    "ATCPipeline",
    "PipelineResult",
]

__version__ = "0.1.0"
