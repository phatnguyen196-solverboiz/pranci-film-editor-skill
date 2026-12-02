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
        raise RenderError(f'Program not found: {args[0]}') from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or '').strip()
        raise RenderError(f'Processing command failed ({args[0]}):\n{detail[-5000:]}') from exc

def probe(path: Path, kind: str, executable: str) -> None:
    result = run([executable, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', str(path)])
    try:
        streams = json.loads(result.stdout).get('streams', [])
    except json.JSONDecodeError as exc:
        raise RenderError(f'Could not read file information: {path}') from exc
    if not any(stream.get('codec_type') == kind for stream in streams):
        raise RenderError(f'File has no {kind} stream: {path}')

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
        raise RenderError(f'Could not read audio duration: {path}') from exc
    raise RenderError(f'Could not determine audio duration: {path}')

def number(value: object, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise RenderError(f'{name} must be a number between {minimum} and {maximum}.')
    return float(value)

def path_from(base: Path, value: object, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise RenderError(f'{label} must be a nonempty path.')
    p = Path(value).expanduser()
    if not p.is_absolute():
        p = base / p
    p = p.resolve()
    if not p.is_file():
        raise RenderError(f'{label} not found: {p}')
    return p

def integer(value: object, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise RenderError(f'{name} must be an integer between {minimum} and {maximum}.')
    return value

def main() -> None:
    parser = argparse.ArgumentParser(description='Assemble PRANCI scenes into an MP4 with FFmpeg.')
    parser.add_argument('manifest', type=Path, help='JSON scene manifest')
    parser.add_argument('output', type=Path, help='Output MP4 path')
    parser.add_argument('--ffmpeg', default='ffmpeg', help='Path to ffmpeg')
    parser.add_argument('--ffprobe', default='ffprobe', help='Path to ffprobe')
    parser.add_argument('--overwrite', action='store_true', help='Allow overwriting the output and existing scene files with the same names')
    args = parser.parse_args()
    manifest = args.manifest.resolve()
    output = args.output.resolve()
    if output.suffix.lower() != '.mp4':
        raise RenderError('The output file must use the .mp4 extension.')
    if output == manifest:
        raise RenderError('The output must not overwrite the manifest.')
    try:
        data = json.loads(manifest.read_text(encoding='utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f'Could not read the manifest: {exc}') from exc
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list) or not data['scenes']:
        raise RenderError('The manifest needs a nonempty scenes list.')
    settings = data.get('output', {})
    if not isinstance(settings, dict):
        raise RenderError('output must be a JSON object.')
    width = integer(settings.get('width', 1280), 'width', 2, 7680)
    height = integer(settings.get('height', 720), 'height', 2, 7680)
    fps = integer(settings.get('fps', 30), 'fps', 1, 120)
    if width % 2 or height % 2:
        raise RenderError('width and height must be even for H.264 video.')
    music = None
    if 'music' in settings:
        spec = settings['music']
        if not isinstance(spec, dict):
            raise RenderError('output.music must be a JSON object.')
        music = {
            'file': path_from(manifest.parent, spec.get('file'), 'background music'),
            'volume': number(spec.get('volume', 0.15), 'music.volume', 0, 1),
            'fade_in': number(spec.get('fade_in_seconds', 1), 'music.fade_in_seconds', 0, 3600),
            'fade_out': number(spec.get('fade_out_seconds', 1), 'music.fade_out_seconds', 0, 3600),
        }
        if output == music['file']:
            raise RenderError('The output file must not overwrite the background music.')
    scenes = []
    for index, scene in enumerate(data['scenes'], 1):
        if not isinstance(scene, dict):
            raise RenderError(f'Scene {index} must be a JSON object.')
        label = str(scene.get('id', index))
        visual = path_from(manifest.parent, scene.get('visual'), f'image or video for scene {label}')
        audio = path_from(manifest.parent, scene['narration_audio'], f'audio for scene {label}') if scene.get('narration_audio') else None
        sec = scene.get('duration_seconds')
        if isinstance(sec, bool) or not isinstance(sec, (int, float)) or not math.isfinite(sec) or sec <= 0:
            raise RenderError(f'duration_seconds for scene {label} must be positive and finite.')
        if output == visual or output == audio:
            raise RenderError('The output file must not overwrite an input asset.')
        allow_trim = scene.get('allow_audio_trim', False)
        if not isinstance(allow_trim, bool):
            raise RenderError(f'allow_audio_trim for scene {label} must be true or false.')
        scenes.append((label, visual, audio, sec, allow_trim))
    total_duration = sum(s[3] for s in scenes)
    if music and (music['fade_in'] > total_duration or music['fade_out'] > total_duration):
        raise RenderError('The music fade must not be longer than the film.')
    if output.exists() and not args.overwrite:
        raise RenderError(f'Output already exists: {output}. Use --overwrite to replace it.')
    scene_dir = output.parent / (output.stem + '_scenes')
    if scene_dir.exists() and not scene_dir.is_dir():
        raise RenderError(f'Could not create the scene directory: {scene_dir}')
    scene_paths = [scene_dir / f'scene_{i:04d}.mp4' for i in range(1, len(scenes) + 1)]
    list_path = scene_dir / 'concat.txt'
    joined_path = scene_dir / 'joined.mp4'
    generated_paths = [*scene_paths, list_path] + ([joined_path] if music else [])
    collisions = [p for p in generated_paths if p.exists()]
    if collisions and not args.overwrite:
        raise RenderError(f'Scene file already exists: {collisions[0]}. Use --overwrite to replace it.')
    input_paths = {p for _, v, a, _, _ in scenes for p in (v, a) if p is not None}
    if music:
        input_paths.add(music['file'])
    if any(p.resolve() in input_paths for p in generated_paths):
        raise RenderError('A scene output file would overwrite an input asset.')
    for label, visual, audio, sec, allow_trim in scenes:
        probe(visual, 'video', args.ffprobe)
        if audio:
            probe(audio, 'audio', args.ffprobe)
            measured = audio_duration(audio, args.ffprobe)
            if measured > sec + 0.001 and not allow_trim:
                raise RenderError(f'Audio for scene {label} lasts {measured:.3f}s, longer than the {sec:.3f}s scene. '
                                  'Extend the scene or set allow_audio_trim: true to trim the audio deliberately.')
    if music:
        probe(music['file'], 'audio', args.ffprobe)
    output.parent.mkdir(parents=True, exist_ok=True)
    scene_dir.mkdir(parents=True, exist_ok=True)
    vf = (f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
          f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps},format=yuv420p')
    for i, ((label, visual, audio, seconds, _), scene_path) in enumerate(zip(scenes, scene_paths), 1):
        print(f'Rendering scene {i}/{len(scenes)}: {label}', flush=True)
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
    print('Assembling film...', flush=True)
    run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y' if args.overwrite else '-n',
         '-f', 'concat', '-safe', '1', '-i', str(list_path), '-c', 'copy', '-movflags', '+faststart',
         str(joined_path if music else output)])
    if music:
        print('Mixing background music...', flush=True)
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
    print(f'Created film: {output}\nScenes: {scene_dir}', flush=True)

if __name__ == '__main__':
    try:
        main()
    except RenderError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        sys.exit(1)

