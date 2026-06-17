"""Speaker diarization by voiceprint / 音色 (pyannote.audio backend).

Answers "who spoke when" by clustering speaker embeddings. Each returned
segment carries a raw speaker label (SPEAKER_00, ...). Role assignment
later decides which label is the controller.

`num_speakers` is left unset by default so pyannote estimates the count.
For ATC you usually do NOT know how many aircraft were on frequency, so let
the model decide; you may pass `min_speakers=2` since a useful recording has
at least a controller plus one pilot.

Heavy imports are lazy.
"""

from __future__ import annotations

import os
from typing import List, Optional

from .types import DiarizationSegment


class SpeakerDiarizer:
    """Wrapper around the pyannote speaker-diarization pipeline."""

    def __init__(
        self,
        model_name: str = "pyannote/speaker-diarization-3.1",
        auth_token: Optional[str] = None,
        device: str = "auto",
    ):
        self.model_name = model_name
        # pyannote models are gated; token via arg or env.
        self.auth_token = auth_token or os.environ.get("HUGGINGFACE_TOKEN")
        self.device = device
        self._pipeline = None

    def _load(self):
        if self._pipeline is None:
            from pyannote.audio import Pipeline  # lazy
            import torch

            self._pipeline = Pipeline.from_pretrained(
                self.model_name, use_auth_token=self.auth_token
            )
            if self.device != "cpu":
                dev = (
                    "cuda"
                    if self.device in ("auto", "cuda") and torch.cuda.is_available()
                    else "cpu"
                )
                self._pipeline.to(torch.device(dev))
        return self._pipeline

    def diarize(
        self,
        audio_path: str,
        min_speakers: Optional[int] = 2,
        max_speakers: Optional[int] = None,
        num_speakers: Optional[int] = None,
    ) -> List[DiarizationSegment]:
        """Return time-ordered diarization segments."""
        pipeline = self._load()

        kwargs = {}
        if num_speakers is not None:
            kwargs["num_speakers"] = num_speakers
        else:
            if min_speakers is not None:
                kwargs["min_speakers"] = min_speakers
            if max_speakers is not None:
                kwargs["max_speakers"] = max_speakers

        annotation = pipeline(audio_path, **kwargs)

        segments: List[DiarizationSegment] = []
        for turn, _track, speaker in annotation.itertracks(yield_label=True):
            segments.append(
                DiarizationSegment(
                    start=float(turn.start),
                    end=float(turn.end),
                    speaker=str(speaker),
                )
            )
        segments.sort(key=lambda s: s.start)
        return segments


__all__ = ["SpeakerDiarizer"]
