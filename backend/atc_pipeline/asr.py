"""High-accuracy speech-to-text for ATC audio (faster-whisper backend).

ATC radio is hard for general ASR: heavy accents, clipped numbers, low SNR.
We raise precision with:

  * a large Whisper model (large-v3 by default),
  * an aviation `initial_prompt` that primes standard phraseology,
  * word-level timestamps (needed to align with diarization),
  * VAD filtering to drop dead air / squelch noise.

Heavy imports happen lazily so the rest of the package stays importable
without the ML stack installed.
"""

from __future__ import annotations

from typing import List, Optional

from .types import Word

# Primes the decoder toward standard ICAO phraseology and digit spelling.
AVIATION_PROMPT = (
    "Air traffic control radio. Standard ICAO phraseology. "
    "Callsigns, flight levels and headings spoken as digits. "
    "cleared, contact, climb, descend, maintain, heading, squawk, wilco, "
    "roger, affirm, negative, runway, niner, decimal, QNH."
)


class ASRTranscriber:
    """Thin wrapper around faster-whisper returning word-level timings."""

    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "auto",
        compute_type: str = "default",
        language: Optional[str] = "en",
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self._model = None

    def _load(self):
        if self._model is None:
            # Lazy import: only needed when actually transcribing.
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
        return self._model

    def transcribe(self, audio_path: str) -> List[Word]:
        """Transcribe `audio_path` and return a flat list of timed words."""
        model = self._load()
        segments, _info = model.transcribe(
            audio_path,
            language=self.language,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            initial_prompt=AVIATION_PROMPT,
            beam_size=5,
            temperature=0.0,
        )

        words: List[Word] = []
        for seg in segments:
            if not getattr(seg, "words", None):
                # Fallback: no word timings -> approximate from the segment.
                words.append(
                    Word(text=seg.text.strip(), start=seg.start, end=seg.end)
                )
                continue
            for w in seg.words:
                token = w.word.strip()
                if token:
                    words.append(
                        Word(
                            text=token,
                            start=w.start,
                            end=w.end,
                            probability=getattr(w, "probability", 1.0),
                        )
                    )
        return words


__all__ = ["ASRTranscriber", "AVIATION_PROMPT"]
