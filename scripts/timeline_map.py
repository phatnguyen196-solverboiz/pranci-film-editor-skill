#!/usr/bin/env python3
"""Map scene-relative frame cues to a project timeline with optional overlaps.

Reads JSON from a file and writes a JSON map on stdout. A transition is represented
as an overlap on the incoming scene; this is a simple sequence model, not OTIO.
Time is integer frames throughout. No media, animation or sound is produced.
"""
import argparse
import json
import sys
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')

class TimelineError(ValueError):
    pass

def as_integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise TimelineError(f'{name} must be an integer >= {minimum}.')
    return value

def build_map(data):
    if not isinstance(data, dict):
        raise TimelineError('The project must be a JSON object.')
    fps = as_integer(data.get('fps'), 'fps', 1)
    scenes = data.get('scenes')
    if not isinstance(scenes, list) or not scenes:
        raise TimelineError('scenes must be a nonempty list.')
    mapped = []
    seen = set()
    for i, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise TimelineError(f'Scene {i+1} must be an object.')
        sid = scene.get('id')
        if not isinstance(sid, str) or not sid.strip() or sid in seen:
            raise TimelineError(f'Scene {i+1} needs a unique string id.')
        seen.add(sid)
        duration = as_integer(scene.get('duration_frames'), f'{sid}.duration_frames', 1)
        overlap = as_integer(scene.get('overlap_in_frames', 0), f'{sid}.overlap_in_frames')
        if i == 0 and overlap:
            raise TimelineError('The first scene cannot have overlap_in.')
        if overlap >= duration:
            raise TimelineError(f'{sid}: the overlap must be shorter than the incoming scene.')
        if i and overlap >= mapped[-1]['duration_frames']:
            raise TimelineError(f'{sid}: the overlap must be shorter than the previous scene.')
        if i and mapped[-1]['overlap_in_frames'] + overlap > mapped[-1]['duration_frames']:
            raise TimelineError(f'{sid}: the overlap would put three scenes on screen at once; use a multilayer timeline.')
        start = 0 if i == 0 else mapped[-1]['end_frame'] - overlap
        mapped.append({'id':sid,'start_frame':start,'end_frame':start+duration,
                       'duration_frames':duration,'overlap_in_frames':overlap})
    total = mapped[-1]['end_frame']
    by_id = {x['id']:x for x in mapped}
    cues = data.get('audio_cues', [])
    if not isinstance(cues, list):
        raise TimelineError('audio_cues must be a list.')
    mapped_cues = []
    cue_ids = set()
    for i, cue in enumerate(cues):
        if not isinstance(cue, dict):
            raise TimelineError(f'Audio cue {i+1} must be an object.')
        cid, sid = cue.get('id'), cue.get('scene_id')
        if not isinstance(cid, str) or not cid.strip() or cid in cue_ids:
            raise TimelineError(f'Audio cue {i+1} needs a unique string id.')
        cue_ids.add(cid)
        if not isinstance(sid, str) or sid not in by_id:
            raise TimelineError(f'{cid}: scene_id does not exist.')
        local = cue.get('local_start_frame')
        if isinstance(local, bool) or not isinstance(local, int):
            raise TimelineError(f'{cid}.local_start_frame must be an integer.')
        length = as_integer(cue.get('duration_frames'), f'{cid}.duration_frames', 1)
        start = by_id[sid]['start_frame'] + local
        end = start + length
        if start < 0 or end > total:
            raise TimelineError(f'{cid}: audio extends beyond the film.')
        mapped_cues.append({'id':cid,'scene_id':sid,'start_frame':start,'end_frame':end,
                            'crosses_scene_start':start < by_id[sid]['start_frame'],
                            'crosses_scene_end':end > by_id[sid]['end_frame']})
    return {'fps':fps,'total_frames':total,'scenes':mapped,'audio_cues':mapped_cues}

def main():
    parser = argparse.ArgumentParser(description='Map scene-local frames onto the master timeline without rendering.')
    parser.add_argument('project',type=Path)
    args=parser.parse_args()
    try:
        data=json.loads(args.project.read_text(encoding='utf-8-sig'))
        print(json.dumps(build_map(data),ensure_ascii=False,indent=2))
    except (OSError,json.JSONDecodeError,TimelineError) as exc:
        print(f'Error: {exc}',file=sys.stderr)
        return 1
    return 0
if __name__ == '__main__':
    sys.exit(main())
