"""Command-line entry point.

Example
-------
    python -m atc_pipeline.cli recording.wav --out-dir results/

Outputs in --out-dir:
    controller_only.wav        controller audio only (concatenated)
    controller_transcript.txt  controller text only
    full_transcript.txt        every turn, labeled by role/speaker
    result.json                structured result incl. role scores/reasons
"""

from __future__ import annotations

import argparse
import os
import sys


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Identify the ATC controller by voiceprint + text and "
        "extract only the controller's audio and transcript."
    )
    p.add_argument("audio", help="input audio file (wav/mp3/m4a/flac/ogg)")
    p.add_argument("--out-dir", default="atc_output", help="output directory")
    p.add_argument("--model", default="large-v3", help="Whisper model size")
    p.add_argument("--device", default="auto", help="auto|cpu|cuda")
    p.add_argument("--min-speakers", type=int, default=2)
    p.add_argument("--max-speakers", type=int, default=None)
    p.add_argument(
        "--no-audio",
        action="store_true",
        help="skip writing the controller audio file (transcript only)",
    )
    p.add_argument("--hf-token", default=None, help="HuggingFace token for pyannote")
    args = p.parse_args(argv)

    if not os.path.isfile(args.audio):
        print(f"error: no such file: {args.audio}", file=sys.stderr)
        return 2

    # Build components with CLI options, then run.
    from .asr import ASRTranscriber
    from .diarization import SpeakerDiarizer
    from .pipeline import ATCPipeline

    transcriber = ASRTranscriber(model_size=args.model, device=args.device)
    diarizer = SpeakerDiarizer(auth_token=args.hf_token, device=args.device)
    pipeline = ATCPipeline(transcriber=transcriber, diarizer=diarizer)

    print(f"[1/4] transcribing {args.audio} ...", file=sys.stderr)
    print("[2/4] diarizing (voiceprint clustering) ...", file=sys.stderr)
    result = pipeline.run(
        args.audio,
        out_dir=args.out_dir,
        min_speakers=args.min_speakers,
        max_speakers=args.max_speakers,
        write_audio=not args.no_audio,
    )
    print("[3/4] assigning roles ...", file=sys.stderr)

    os.makedirs(args.out_dir, exist_ok=True)
    _write(os.path.join(args.out_dir, "controller_transcript.txt"), result.controller_text)
    _write(os.path.join(args.out_dir, "full_transcript.txt"), result.full_transcript)
    _write(os.path.join(args.out_dir, "result.json"), result.to_json())

    print("[4/4] done.", file=sys.stderr)
    print(f"  controller speaker : {result.roles.controller_speaker}")
    if result.controller_audio_path:
        print(f"  controller audio   : {result.controller_audio_path}")
    print(f"  outputs in         : {args.out_dir}/")
    return 0


def _write(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


if __name__ == "__main__":
    raise SystemExit(main())
