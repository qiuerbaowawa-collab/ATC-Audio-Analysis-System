# ATC Controller Extraction — Python Backend

> **On an Apple Silicon Mac processing 600+ files?** Use the batch system in
> [`batch/`](./batch) instead — it uses mlx-whisper (much faster on M-series),
> with resume/skip, per-file error isolation, hotword injection from your own
> transcripts, and an `index.csv` summary. This `atc_pipeline` package below is
> the faster-whisper / library-call variant for NVIDIA/CPU and programmatic use.
> Both share the same multi-signal controller-vs-pilot logic.


Real audio processing for the ATC Audio Analysis System: identify speakers
by **voiceprint (音色)**, transcribe with **high-accuracy speech-to-text**,
match each voice to a **role (controller vs pilot)**, and extract **only the
air-traffic controller's audio and text**.

> The browser app (`../index_professional.html`) simulates audio. This
> backend implements it for real and was on the project roadmap
> ("Real audio processing with Whisper API / Speaker diarization with
> Pyannote").

## How it works

```
audio file
  │
  ├─ ASR (faster-whisper large-v3, aviation prompt, word timestamps)  →  what was said, when
  ├─ Diarization (pyannote speaker-diarization-3.1)                   →  who spoke, when  (by 音色)
  │
  ├─ align()        word/speaker overlap → speaker turns (speaker + text)
  ├─ assign_roles() pick the ONE controller cluster, label rest pilots
  └─ segmentation   cut + concatenate controller audio; write controller text
```

### Why we can pick the controller from anonymous voiceprints

A frequency has exactly **one controller** but **many pilots**. The
controller cluster uniquely:

1. **talks to everyone** — highest *interlocutor diversity* (adjacent in the
   timeline to the most distinct speakers; a pilot only ever talks to the
   controller);
2. **dominates** the channel (most turns / most speech time);
3. **names many callsigns** (different aircraft), while each pilot uses only
   their own one callsign;
4. **speaks imperatively** — high density of instruction/clearance cues
   (`cleared`, `contact`, `descend`, ...) vs pilots' readback/request cues.

Each signal is z-scored across speakers and combined (weights in
`role_assignment.WEIGHTS`); the argmax is the controller. Per-speaker scores
and reasons are returned so every decision is auditable.

## Install

```bash
cd backend
pip install -r requirements.txt
# pyannote models are gated — set a HuggingFace token (accept the model terms first):
export HUGGINGFACE_TOKEN=hf_xxx
```

GPU strongly recommended for `large-v3`; CPU works for short clips.

## Use

```bash
python -m atc_pipeline.cli recording.wav --out-dir results/
```

Outputs:

| file | contents |
|------|----------|
| `controller_only.wav`       | controller audio only (segments concatenated) |
| `controller_transcript.txt` | controller text only, timestamped |
| `full_transcript.txt`       | every turn, labeled by role/speaker |
| `result.json`               | structured result incl. role scores + reasons |

Library use:

```python
from atc_pipeline import ATCPipeline
result = ATCPipeline().run("recording.wav", out_dir="results")
print(result.roles.controller_speaker)
print(result.controller_text)
```

## Try it without models / GPU

The alignment, role-assignment and segmentation logic has no ML deps:

```bash
python examples/demo_offline.py     # synthetic 1-controller / 3-pilot exchange
python -m pytest tests/ -v
```

## Module map

| file | role |
|------|------|
| `asr.py`            | faster-whisper wrapper, aviation prompt, word timestamps |
| `diarization.py`    | pyannote speaker diarization (voiceprint clustering) |
| `alignment.py`      | merge ASR words + diarization into speaker turns |
| `role_assignment.py`| controller-vs-pilot decision (pure logic, tested) |
| `text_norm.py`      | phraseology normalization + callsign/cue extraction |
| `segmentation.py`   | extract controller-only audio + transcript |
| `pipeline.py`       | orchestrator |
| `cli.py`            | command-line entry point |

## Tuning

- **Don't know how many aircraft?** Leave speaker count unset (default);
  pyannote estimates it. `--min-speakers 2` is a safe floor.
- **Accuracy:** extend the airline list in `text_norm.py` (full ICAO 8585),
  enrich `AVIATION_PROMPT` in `asr.py`, and add hotword/glossary fixes.
- **Weights:** adjust `role_assignment.WEIGHTS` if your audio favors a
  different signal (e.g. very short recordings rely more on cues).
