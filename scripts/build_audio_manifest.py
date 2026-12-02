#!/usr/bin/env python3
"""Convert a PRANCI frame timeline and audio sources into a mix_master manifest.

A cue's duration_frames is the exact source segment length; trim_start_seconds
selects where that segment begins in the input file. No audio is rendered here.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path
from timeline_map import build_map, TimelineError

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')

class BridgeError(ValueError):
    pass

def finite_number(value, name, minimum, maximum):
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (int, float))
                 and math.isfinite(value) and minimum <= value <= maximum)
    except (OverflowError, ValueError):
        valid = False
    if not valid:
        raise BridgeError(f'{name} must be between {minimum} and {maximum}.')
    return float(value)

def convert(data, source_dir, dest_dir):
    mapped = build_map(data)
    if not mapped['audio_cues']:
        raise BridgeError('audio_cues must not be empty.')
    originals = {cue['id']: cue for cue in data['audio_cues']}
    fps = mapped['fps']
    result = {'duration_seconds':mapped['total_frames'] / fps, 'cues':[]}
    for cue in mapped['audio_cues']:
        original = originals[cue['id']]
        source = original.get('source')
        if not isinstance(source, str) or not source.strip():
            raise BridgeError(f"{cue['id']}: a source path is required.")
        absolute = Path(source).expanduser()
        absolute = ((source_dir / absolute) if not absolute.is_absolute() else absolute).resolve()
        if not absolute.is_file():
            raise BridgeError(f"{cue['id']}: source file not found: {absolute}")
        try:
            rel = os.path.relpath(absolute, dest_dir.resolve())
        except ValueError:
            # Different Windows volumes cannot have relative paths.
            rel = str(absolute)
        trim = finite_number(original.get('trim_start_seconds',0), f"{cue['id']}.trim_start_seconds",0,86400)
        gain = finite_number(original.get('gain',1), f"{cue['id']}.gain",0,4)
        length = (cue['end_frame'] - cue['start_frame']) / fps
        result['cues'].append({'source':rel,'start_seconds':cue['start_frame']/fps,
                               'trim_start_seconds':trim,'trim_end_seconds':trim+length,'gain':gain})
    return result

def main():
    parser=argparse.ArgumentParser(description='Convert frame-based cues to a master audio mix manifest.')
    parser.add_argument('timeline',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--overwrite',action='store_true')
    args=parser.parse_args()
    try:
        src=args.timeline.resolve(); dst=args.output.resolve()
        if dst.suffix.lower() != '.json': raise BridgeError('The output must be a .json file.')
        if dst == src: raise BridgeError('The output must not overwrite the input timeline.')
        if dst.exists() and not args.overwrite: raise BridgeError('The output already exists; use --overwrite to replace it.')
        data=json.loads(src.read_text(encoding='utf-8-sig'))
        result=convert(data,src.parent,dst.parent)
        if any((dst.parent / cue['source']).resolve() == dst for cue in result['cues']):
            raise BridgeError('The output must not overwrite the source audio file.')
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'Created audio manifest: {dst}')
    except (OSError,json.JSONDecodeError,TimelineError,BridgeError) as exc:
        print(f'Error: {exc}',file=sys.stderr); return 1
    return 0
if __name__ == '__main__': sys.exit(main())
