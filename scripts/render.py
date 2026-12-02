#!/usr/bin/env python3
"""Render PRANCI scene assets into a simple, silent-or-narrated MP4.

Usage: python render.py manifest.json output.mp4 [--ffmpeg PATH] [--ffprobe PATH] [--overwrite]

Manifest: {"output":{"width":1280,"height":720,"fps":30},"scenes":[
  {"id":"intro","visual":"assets/intro.png","narration_audio":"audio/intro.wav",
   "duration_seconds":5.0}]}

Optional output.music: {"file":"audio/music.wav", "volume":0.15,
  "fade_in_seconds":1.0, "fade_out_seconds":1.0}. Music is looped across
the film and mixed under scene audio. The final mix is limited to avoid clipping.
Per-scene allow_audio_trim:true explicitly permits cutting an overlong voice.

Paths in the manifest are relative to the manifest file. narration_audio is optional.
The helper does not synthesize voices, animate characters, add effects, or infer edits.
It loops stills/videos as needed, pads narration with silence or trims it to each
scene duration, letterboxes visuals, creates scene MP4s, and concatenates them.
"""
from __future__ import annotations
import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff', '.webp'}

class RenderError(Exception):
    pass

def run(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    except FileNotFoundError as exc:
        raise RenderError(f'Không tìm thấy chương trình: {args[0]}') from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or '').strip()
        raise RenderError(f'Lệnh xử lý thất bại ({args[0]}):\n{detail[-5000:]}') from exc

def probe(path: Path, kind: str, executable: str) -> None:
    result = run([executable, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', str(path)])
    try:
        streams = json.loads(result.stdout).get('streams', [])
    except json.JSONDecodeError as exc:
        raise RenderError(f'Không đọc được thông tin tệp: {path}') from exc
    if not any(stream.get('codec_type') == kind for stream in streams):
        raise RenderError(f'Tệp không có luồng {kind}: {path}')

def audio_duration(path: Path, executable: str) -> float:
    result = run([executable, '-v', 'error', '-select_streams', 'a:0',
                  '-show_entries', 'stream=duration:format=duration', '-of', 'json', str(path)])
    try:
        data = json.loads(result.stdout)
        candidates = [s.get('duration') for s in data.get('streams', [])]
        candidates.append(data.get('format', {}).get('duration'))
        for value in candidates:
            try:
                seconds = float(value)
                if math.isfinite(seconds) and seconds > 0:
                    return seconds
            except (ValueError, TypeError):
                continue
    except (json.JSONDecodeError, AttributeError) as exc:
        raise RenderError(f'Không đọc được thời lượng âm thanh: {path}') from exc
    raise RenderError(f'Không xác định được thời lượng âm thanh: {path}')

def number(value: object, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise RenderError(f'{name} phải là số từ {minimum} đến {maximum}.')
    return float(value)

def path_from(base: Path, value: object, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise RenderError(f'{label} phải là đường dẫn không rỗng.')
    p = Path(value).expanduser()
    if not p.is_absolute():
        p = base / p
    p = p.resolve()
    if not p.is_file():
        raise RenderError(f'Không tìm thấy {label}: {p}')
    return p

def integer(value: object, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise RenderError(f'{name} phải là số nguyên từ {minimum} đến {maximum}.')
    return value

def main() -> None:
    parser = argparse.ArgumentParser(description='Ghép các cảnh PRANCI thành MP4 bằng FFmpeg.')
    parser.add_argument('manifest', type=Path, help='Tệp JSON mô tả cảnh')
    parser.add_argument('output', type=Path, help='Đường dẫn MP4 đầu ra')
    parser.add_argument('--ffmpeg', default='ffmpeg', help='Đường dẫn tới ffmpeg')
    parser.add_argument('--ffprobe', default='ffprobe', help='Đường dẫn tới ffprobe')
    parser.add_argument('--overwrite', action='store_true', help='Cho phép ghi đè tệp đầu ra và các cảnh cùng tên')
    args = parser.parse_args()
    manifest = args.manifest.resolve()
    output = args.output.resolve()
    if output.suffix.lower() != '.mp4':
        raise RenderError('Tệp đầu ra phải có đuôi .mp4.')
    if output == manifest:
        raise RenderError('Đầu ra không được trùng tệp manifest.')
    try:
        data = json.loads(manifest.read_text(encoding='utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f'Không đọc được manifest: {exc}') from exc
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list) or not data['scenes']:
        raise RenderError('Manifest cần một danh sách scenes không rỗng.')
    settings = data.get('output', {})
    if not isinstance(settings, dict):
        raise RenderError('output phải là một đối tượng JSON.')
    width = integer(settings.get('width', 1280), 'width', 2, 7680)
    height = integer(settings.get('height', 720), 'height', 2, 7680)
    fps = integer(settings.get('fps', 30), 'fps', 1, 120)
    if width % 2 or height % 2:
        raise RenderError('width và height phải là số chẵn cho video H.264.')
    music = None
    if 'music' in settings:
        spec = settings['music']
        if not isinstance(spec, dict):
            raise RenderError('output.music phải là một đối tượng JSON.')
        music = {
            'file': path_from(manifest.parent, spec.get('file'), 'nhạc nền'),
            'volume': number(spec.get('volume', 0.15), 'music.volume', 0, 1),
            'fade_in': number(spec.get('fade_in_seconds', 1), 'music.fade_in_seconds', 0, 3600),
            'fade_out': number(spec.get('fade_out_seconds', 1), 'music.fade_out_seconds', 0, 3600),
        }
        if output == music['file']:
            raise RenderError('Tệp đầu ra không được trùng nhạc nền.')
    scenes = []
    for index, scene in enumerate(data['scenes'], 1):
        if not isinstance(scene, dict):
            raise RenderError(f'Cảnh {index} phải là một đối tượng JSON.')
        label = str(scene.get('id', index))
        visual = path_from(manifest.parent, scene.get('visual'), f'hình ảnh/video của cảnh {label}')
        audio = path_from(manifest.parent, scene['narration_audio'], f'âm thanh cảnh {label}') if scene.get('narration_audio') else None
        sec = scene.get('duration_seconds')
        if isinstance(sec, bool) or not isinstance(sec, (int, float)) or not math.isfinite(sec) or sec <= 0:
            raise RenderError(f'duration_seconds của cảnh {label} phải là số dương hữu hạn.')
        if output == visual or output == audio:
            raise RenderError('Tệp đầu ra không được trùng tư liệu đầu vào.')
        allow_trim = scene.get('allow_audio_trim', False)
        if not isinstance(allow_trim, bool):
            raise RenderError(f'allow_audio_trim của cảnh {label} phải là true hoặc false.')
        scenes.append((label, visual, audio, sec, allow_trim))
    total_duration = sum(s[3] for s in scenes)
    if music and (music['fade_in'] > total_duration or music['fade_out'] > total_duration):
        raise RenderError('Thời gian fade nhạc không được dài hơn phim.')
    if output.exists() and not args.overwrite:
        raise RenderError(f'Đầu ra đã tồn tại: {output}. Dùng --overwrite nếu muốn ghi đè.')
    scene_dir = output.parent / (output.stem + '_scenes')
    if scene_dir.exists() and not scene_dir.is_dir():
        raise RenderError(f'Không thể tạo thư mục cảnh: {scene_dir}')
    scene_paths = [scene_dir / f'scene_{i:04d}.mp4' for i in range(1, len(scenes) + 1)]
    list_path = scene_dir / 'concat.txt'
    joined_path = scene_dir / 'joined.mp4'
    generated_paths = [*scene_paths, list_path] + ([joined_path] if music else [])
    collisions = [p for p in generated_paths if p.exists()]
    if collisions and not args.overwrite:
        raise RenderError(f'Tệp cảnh đã tồn tại: {collisions[0]}. Dùng --overwrite nếu muốn ghi đè.')
    input_paths = {p for _, v, a, _, _ in scenes for p in (v, a) if p is not None}
    if music:
        input_paths.add(music['file'])
    if any(p.resolve() in input_paths for p in generated_paths):
        raise RenderError('Tệp cảnh đầu ra trùng tư liệu đầu vào.')
    for label, visual, audio, sec, allow_trim in scenes:
        probe(visual, 'video', args.ffprobe)
        if audio:
            probe(audio, 'audio', args.ffprobe)
            measured = audio_duration(audio, args.ffprobe)
            if measured > sec + 0.001 and not allow_trim:
                raise RenderError(f'Âm thanh cảnh {label} dài {measured:.3f}s, vượt thời lượng cảnh {sec:.3f}s. '
                                  'Tăng thời lượng cảnh hoặc đặt allow_audio_trim: true để chủ động cắt.')
    if music:
        probe(music['file'], 'audio', args.ffprobe)
    output.parent.mkdir(parents=True, exist_ok=True)
    scene_dir.mkdir(parents=True, exist_ok=True)
    vf = (f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
          f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps},format=yuv420p')
    for i, ((label, visual, audio, seconds, _), scene_path) in enumerate(zip(scenes, scene_paths), 1):
        print(f'Đang dựng cảnh {i}/{len(scenes)}: {label}', flush=True)
        command = [args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y' if args.overwrite else '-n']
        if visual.suffix.lower() in IMAGE_EXTENSIONS:
            command += ['-loop', '1', '-framerate', str(fps), '-i', str(visual)]
        else:
            command += ['-stream_loop', '-1', '-i', str(visual)]
        if audio:
            command += ['-i', str(audio)]
        else:
            command += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']
        command += ['-map', '0:v:0', '-map', '1:a:0', '-vf', vf, '-af', 'apad', '-t', str(seconds),
                    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
                    '-r', str(fps), '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-movflags', '+faststart', str(scene_path)]
        run(command)
    # Relative numeric names contain no shell metacharacters, so concat paths need no escaping.
    list_path.write_text(''.join(f"file '{p.name}'\n" for p in scene_paths), encoding='utf-8')
    print('Đang ghép phim...', flush=True)
    run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y' if args.overwrite else '-n',
         '-f', 'concat', '-safe', '1', '-i', str(list_path), '-c', 'copy', '-movflags', '+faststart',
         str(joined_path if music else output)])
    if music:
        print('Đang trộn nhạc nền...', flush=True)
        filters = [f"volume={music['volume']}"]
        if music['fade_in']:
            filters.append(f"afade=t=in:st=0:d={music['fade_in']}")
        if music['fade_out']:
            filters.append(f"afade=t=out:st={total_duration - music['fade_out']}:d={music['fade_out']}")
        filters.append(f'atrim=duration={total_duration}')
        graph = (f"[1:a]{','.join(filters)}[music];"
                 '[0:a][music]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,'
                 'alimiter=limit=0.95[a]')
        run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y' if args.overwrite else '-n',
             '-i', str(joined_path), '-stream_loop', '-1', '-i', str(music['file']),
             '-filter_complex', graph, '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy',
             '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-movflags', '+faststart', str(output)])
    print(f'Đã tạo phim: {output}\nCác cảnh: {scene_dir}', flush=True)

if __name__ == '__main__':
    try:
        main()
    except RenderError as exc:
        print(f'Lỗi: {exc}', file=sys.stderr)
        sys.exit(1)

