#!/usr/bin/env python3
"""Mix explicitly timed audio cues over a silent master timeline with FFmpeg.

Usage: python mix_master.py manifest.json output.wav [--ffmpeg PATH] [--ffprobe PATH] [--overwrite]
See references/master-audio.md for the manifest and limitations.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")

SAMPLE_RATE = 48000


class MixError(Exception):
    pass


def run(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError as exc:
        raise MixError(f"Program not found: {args[0]}") from exc
    except OSError as exc:
        raise MixError(f"Could not start program {args[0]}: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise MixError(f"Processing command failed ({args[0]}):\n{detail[-5000:]}") from exc


def num(value: object, label: str, minimum: float, maximum: float) -> float:
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (float, int))
                 and math.isfinite(value) and minimum <= value <= maximum)
    except (OverflowError, ValueError):
        valid = False
    if not valid:
        raise MixError(f"{label} must be a number between {minimum} and {maximum}.")
    return float(value)


def audio_duration(path: Path, ffprobe: str) -> float:
    # PCM WAV carries an exact duration; this avoids requiring ffprobe for WAV.
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wav:
                frames, rate = wav.getnframes(), wav.getframerate()
                if frames > 0 and rate > 0:
                    return frames / rate
        except (wave.Error, EOFError, OSError):
            pass
    result = run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                  "stream=codec_type,duration:format=duration", "-of", "json", str(path)])
    try:
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        if not any(stream.get("codec_type") == "audio" for stream in streams):
            raise MixError(f"File has no audio stream: {path}")
        values = [stream.get("duration") for stream in streams]
        values.append(data.get("format", {}).get("duration"))
        for raw in values:
            try:
                value = float(raw)
                if math.isfinite(value) and value > 0:
                    return value
            except (ValueError, TypeError):
                continue
    except (json.JSONDecodeError, AttributeError, TypeError) as exc:
        raise MixError(f"Could not read audio information: {path}") from exc
    raise MixError(f"Could not determine audio duration: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mix audio cues on the master timeline into a WAV file.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="PCM WAV output")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    manifest = args.manifest.resolve()
    output = args.output.resolve()
    if output.suffix.lower() != ".wav":
        raise MixError("The output file must use the .wav extension.")
    if output == manifest:
        raise MixError("The output must not overwrite the manifest.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MixError(f"Could not read the manifest: {exc}") from exc
    if not isinstance(data, dict):
        raise MixError("The manifest must be a JSON object.")
    duration = num(data.get("duration_seconds"), "duration_seconds", 1 / SAMPLE_RATE, 86400)
    cues = data.get("cues")
    if not isinstance(cues, list) or not cues:
        raise MixError("cues must be a nonempty list.")
    if len(cues) > 256:
        raise MixError("A master supports up to 256 cues. Split the mix into stems if needed.")
    if output.exists() and not args.overwrite:
        raise MixError(f"Output already exists: {output}. Use --overwrite to replace it.")

    specs = []
    # Validate metadata and all inputs before generating output.
    for index, cue in enumerate(cues, 1):
        if not isinstance(cue, dict):
            raise MixError(f"Cue {index} must be an object.")
        value = cue.get("source")
        if not isinstance(value, str) or not value.strip():
            raise MixError(f"Cue {index} needs an audio file path for source.")
        source = Path(value).expanduser()
        source = (manifest.parent / source).resolve() if not source.is_absolute() else source.resolve()
        if not source.is_file():
            raise MixError(f"Source for cue {index} not found: {source}")
        if output == source:
            raise MixError("The output must not overwrite a source audio file.")
        start = num(cue.get("start_seconds", 0), f"Cue {index} start_seconds", 0, duration)
        trim_in = num(cue.get("trim_start_seconds", 0), f"Cue {index} trim_start_seconds", 0, 86400)
        gain = num(cue.get("gain", 1), f"Cue {index} gain", 0, 4)
        allow_truncate = cue.get("allow_truncate", False)
        if not isinstance(allow_truncate, bool):
            raise MixError(f"Cue {index} allow_truncate must be true or false.")
        length = audio_duration(source, args.ffprobe)
        trim_out = num(cue.get("trim_end_seconds", length), f"Cue {index} trim_end_seconds", 0, length)
        if trim_out <= trim_in:
            raise MixError(f"Cue {index}: trim_end_seconds must be greater than trim_start_seconds.")
        if start >= duration:
            raise MixError(f"Cue {index}: the start time must be before the end of the timeline.")
        if start + trim_out - trim_in > duration + 1 / SAMPLE_RATE and not allow_truncate:
            raise MixError(f"Cue {index} extends past the timeline end. Increase duration_seconds or set allow_truncate: true.")
        specs.append((source, start, trim_in, trim_out, gain))

    # A silent input anchors the master to its full duration, including an empty tail.
    inputs = [args.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
              "-y" if args.overwrite else "-n", "-f", "lavfi", "-i",
              f"anullsrc=channel_layout=stereo:sample_rate={SAMPLE_RATE}"]
    for source, *_ in specs:
        inputs += ["-i", str(source)]
    filters = [f"[0:a]atrim=duration={duration:.9f},asetpts=PTS-STARTPTS[base]"]
    for index, (_, start, trim_in, trim_out, gain) in enumerate(specs, 1):
        delay_samples = round(start * SAMPLE_RATE)
        filters.append(
            f"[{index}:a:0]atrim=start={trim_in:.9f}:end={trim_out:.9f},"
            f"asetpts=PTS-STARTPTS,aresample={SAMPLE_RATE},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={gain:.9f},adelay={delay_samples}S:all=1[a{index}]"
        )
    labels = "[base]" + "".join(f"[a{index}]" for index in range(1, len(specs) + 1))
    filters.append(f"{labels}amix=inputs={len(specs) + 1}:duration=first:"
                   f"dropout_transition=0:normalize=0,atrim=duration={duration:.9f}[mixed]")
    command = inputs + ["-filter_complex", ";".join(filters), "-map", "[mixed]", "-t", f"{duration:.9f}",
                        "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s24le", str(output)]
    if sys.platform == "win32" and len(subprocess.list2cmdline(command)) >= 32767:
        raise MixError("The FFmpeg command exceeds the Windows limit. Split the cues into shorter stems.")
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"Mixing {len(specs)} cue(s) over {duration:.3f}s...", flush=True)
    run(command)
    print(f"Created master: {output}")
    print("Check peak levels and listen to the mix; overlapping cues can cause clipping.")


if __name__ == "__main__":
    try:
        main()
    except MixError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
