"""End-to-end orchestrator: audio file -> controller audio + text.

    ASRTranscriber.transcribe        -> words (what was said, when)
    SpeakerDiarizer.diarize          -> segments (who spoke, when)
    align                            -> turns (speaker + text)
    assign_roles                     -> controller vs pilots
    segmentation.extract_*           -> controller-only audio + transcript

Each stage is swappable; pass pre-built ASR/diarizer instances to reuse
loaded models across files, or inject mocks for testing.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from typing import List, Optional

from .types import Turn, Word, DiarizationSegment, RoleResult
from .alignment import align
from .role_assignment import assign_roles
from . import segmentation


@dataclass
class PipelineResult:
    turns: List[Turn]
    roles: RoleResult
    controller_text: str
    controller_audio_path: Optional[str]
    full_transcript: str

    def to_json(self) -> str:
        payload = {
            "controller_speaker": self.roles.controller_speaker,
            "roles": self.roles.roles,
            "scores": self.roles.scores,
            "reasons": self.roles.reasons,
            "controller_audio_path": self.controller_audio_path,
            "controller_text": self.controller_text,
            "turns": [
                {
                    "speaker": t.speaker,
                    "role": t.role,
                    "start": round(t.start, 2),
                    "end": round(t.end, 2),
                    "text": t.text,
                }
                for t in self.turns
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)


class ATCPipeline:
    def __init__(self, transcriber=None, diarizer=None):
        # Lazily construct defaults so importing the pipeline doesn't require
        # the ML stack until you actually run it.
        self._transcriber = transcriber
        self._diarizer = diarizer

    @property
    def transcriber(self):
        if self._transcriber is None:
            from .asr import ASRTranscriber

            self._transcriber = ASRTranscriber()
        return self._transcriber

    @property
    def diarizer(self):
        if self._diarizer is None:
            from .diarization import SpeakerDiarizer

            self._diarizer = SpeakerDiarizer()
        return self._diarizer

    # -- stage glue ---------------------------------------------------------

    def build_turns(
        self, words: List[Word], segments: List[DiarizationSegment]
    ) -> List[Turn]:
        turns = align(words, segments)
        result = assign_roles(turns)
        for t in turns:
            t.role = result.roles.get(t.speaker, "unknown")
        return turns, result

    # -- public API ---------------------------------------------------------

    def run(
        self,
        audio_path: str,
        out_dir: str = ".",
        min_speakers: int = 2,
        max_speakers: Optional[int] = None,
        write_audio: bool = True,
    ) -> PipelineResult:
        os.makedirs(out_dir, exist_ok=True)

        words = self.transcriber.transcribe(audio_path)
        segments = self.diarizer.diarize(
            audio_path, min_speakers=min_speakers, max_speakers=max_speakers
        )

        turns, roles = self.build_turns(words, segments)

        controller_text = segmentation.controller_transcript(turns)
        full_transcript = "\n".join(
            f"[{t.role}/{t.speaker}] {t.text}" for t in turns
        )

        audio_out = None
        if write_audio:
            audio_out = segmentation.extract_controller_audio(
                audio_path,
                turns,
                os.path.join(out_dir, "controller_only.wav"),
            )

        return PipelineResult(
            turns=turns,
            roles=roles,
            controller_text=controller_text,
            controller_audio_path=audio_out,
            full_transcript=full_transcript,
        )


__all__ = ["ATCPipeline", "PipelineResult"]
