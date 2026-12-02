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
        raise MixError(f"Không tìm thấy chương trình: {args[0]}") from exc
    except OSError as exc:
        raise MixError(f"Không thể khởi chạy chương trình {args[0]}: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise MixError(f"Lệnh xử lý thất bại ({args[0]}):\n{detail[-5000:]}") from exc


def num(value: object, label: str, minimum: float, maximum: float) -> float:
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (float, int))
                 and math.isfinite(value) and minimum <= value <= maximum)
    except (OverflowError, ValueError):
        valid = False
    if not valid:
        raise MixError(f"{label} phải là số từ {minimum} đến {maximum}.")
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
            raise MixError(f"Tệp không có luồng âm thanh: {path}")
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
        raise MixError(f"Không đọc được thông tin âm thanh: {path}") from exc
    raise MixError(f"Không xác định được thời lượng âm thanh: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Trộn cue âm thanh theo timeline tổng thành WAV.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="Đầu ra WAV PCM")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    manifest = args.manifest.resolve()
    output = args.output.resolve()
    if output.suffix.lower() != ".wav":
        raise MixError("Tệp đầu ra phải có đuôi .wav.")
    if output == manifest:
        raise MixError("Đầu ra không được trùng tệp manifest.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MixError(f"Không đọc được manifest: {exc}") from exc
    if not isinstance(data, dict):
        raise MixError("Manifest phải là object JSON.")
    duration = num(data.get("duration_seconds"), "duration_seconds", 1 / SAMPLE_RATE, 86400)
    cues = data.get("cues")
    if not isinstance(cues, list) or not cues:
        raise MixError("cues phải là danh sách không rỗng.")
    if len(cues) > 256:
        raise MixError("Một master hỗ trợ tối đa 256 cue; chia thành stem nếu cần.")
    if output.exists() and not args.overwrite:
        raise MixError(f"Đầu ra đã tồn tại: {output}. Dùng --overwrite nếu muốn ghi đè.")

    specs = []
    # Validate metadata and all inputs before generating output.
    for index, cue in enumerate(cues, 1):
        if not isinstance(cue, dict):
            raise MixError(f"Cue {index} phải là object.")
        value = cue.get("source")
        if not isinstance(value, str) or not value.strip():
            raise MixError(f"Cue {index} cần source là đường dẫn âm thanh.")
        source = Path(value).expanduser()
        source = (manifest.parent / source).resolve() if not source.is_absolute() else source.resolve()
        if not source.is_file():
            raise MixError(f"Không tìm thấy nguồn cue {index}: {source}")
        if output == source:
            raise MixError("Đầu ra không được trùng tệp nguồn âm thanh.")
        start = num(cue.get("start_seconds", 0), f"Cue {index} start_seconds", 0, duration)
        trim_in = num(cue.get("trim_start_seconds", 0), f"Cue {index} trim_start_seconds", 0, 86400)
        gain = num(cue.get("gain", 1), f"Cue {index} gain", 0, 4)
        allow_truncate = cue.get("allow_truncate", False)
        if not isinstance(allow_truncate, bool):
            raise MixError(f"Cue {index} allow_truncate phải là true hoặc false.")
        length = audio_duration(source, args.ffprobe)
        trim_out = num(cue.get("trim_end_seconds", length), f"Cue {index} trim_end_seconds", 0, length)
        if trim_out <= trim_in:
            raise MixError(f"Cue {index}: trim_end_seconds phải lớn hơn trim_start_seconds.")
        if start >= duration:
            raise MixError(f"Cue {index}: thời điểm bắt đầu phải trước cuối timeline.")
        if start + trim_out - trim_in > duration + 1 / SAMPLE_RATE and not allow_truncate:
            raise MixError(f"Cue {index} vượt cuối timeline. Tăng duration_seconds hoặc đặt allow_truncate: true.")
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
        raise MixError("Lệnh FFmpeg vượt giới hạn Windows. Hãy chia cue thành các stem ngắn hơn.")
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"Đang trộn {len(specs)} cue trong {duration:.3f}s...", flush=True)
    run(command)
    print(f"Đã tạo master: {output}")
    print("Hãy kiểm tra mức đỉnh và nghe bản mix; các cue chồng nhau có thể gây clipping.")


if __name__ == "__main__":
    try:
        main()
    except MixError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        sys.exit(1)
