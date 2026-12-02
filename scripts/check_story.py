#!/usr/bin/env python3
"""Check declared scene timing and continuity in a PRANCI editorial manifest.
This does not inspect media or judge artistic quality. Usage: python check_story.py project.json
"""
import argparse, json, math, sys
from pathlib import Path
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')

def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def inspect(data):
    errors, warnings = [], []
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list) or not data['scenes']:
        return ['The project must have a nonempty scenes list.'], []
    characters = data.get('characters', [])
    if not isinstance(characters, list):
        errors.append('characters must be a list.'); characters = []
    ids = set()
    for c in characters:
        if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id']:
            errors.append('Each character needs an id.'); continue
        if c['id'] in ids: errors.append('Duplicate character: ' + c['id'])
        ids.add(c['id'])
        if not c.get('voice_id'): warnings.append('Character ' + c['id'] + ' has no voice_id.')
    seen = set(); previous = None
    for index, scene in enumerate(data['scenes'], 1):
        if not isinstance(scene, dict): errors.append(f'Scene {index} must be an object.'); previous=None; continue
        label = scene.get('id')
        if not isinstance(label, str) or not label.strip(): errors.append(f'Scene {index} needs an id.'); label=f'#{index}'
        elif label in seen: errors.append('Duplicate scene: '+label)
        seen.add(label)
        duration = scene.get('duration_seconds')
        if not number(duration) or duration <= 0:
            errors.append(f'{label}: duration_seconds must be positive and finite.'); duration=None
        if not scene.get('purpose'): warnings.append(f'{label}: no narrative purpose specified.')
        if not scene.get('bridge_to_next') and index < len(data['scenes']): warnings.append(f'{label}: no transition to the next scene specified.')
        speakers = scene.get('dialogue', [])
        if not isinstance(speakers, list): errors.append(f'{label}: dialogue must be a list.'); speakers=[]
        for j, line in enumerate(speakers, 1):
            if not isinstance(line, dict): errors.append(f'{label} dialogue line {j}: must be an object.'); continue
            speaker=line.get('speaker_id')
            if not isinstance(speaker, str) or speaker not in ids: errors.append(f'{label} dialogue line {j}: speaker_id is not in characters.')
            a, b = line.get('start'), line.get('end')
            if not number(a) or not number(b) or a < 0 or b <= a or (duration is not None and b > duration + 1e-6):
                errors.append(f'{label} dialogue line {j}: invalid timing or extends beyond the scene.')
            if not line.get('audio'): warnings.append(f'{label} dialogue line {j}: no audio file specified.')
            if not line.get('text'): warnings.append(f'{label} dialogue line {j}: no text specified.')
        shots=scene.get('shots', [])
        if not isinstance(shots, list): errors.append(f'{label}: shots must be a list.'); shots=[]
        if not shots: warnings.append(f'{label}: no shots defined.')
        intervals = []
        for j, shot in enumerate(shots,1):
            if not isinstance(shot, dict): errors.append(f'{label} shot {j}: must be an object.'); continue
            a,b=shot.get('start'),shot.get('end')
            if not number(a) or not number(b) or a < 0 or b <= a or (duration is not None and b > duration + 1e-6):
                errors.append(f'{label} shot {j}: invalid timing or extends beyond the scene.')
            else:
                intervals.append((a, b))
        # Check only the declared coverage, not whether the exported image is actually visible.
        # Sorted interval union permits overlaps, nesting and out-of-order shot records.
        if duration is not None and intervals:
            covered_end = 0.0
            for start, end in sorted(intervals):
                if start - covered_end > 0.05 + 1e-9:
                    warnings.append(f'{label}: no declared shot from {covered_end:.3f}s to {start:.3f}s; check the actual visuals.')
                covered_end = max(covered_end, end)
            if duration - covered_end > 0.05 + 1e-9:
                warnings.append(f'{label}: no declared shot from {covered_end:.3f}s to {duration:.3f}s; check the actual visuals.')
        entry=scene.get('state_in', {}); exit_=scene.get('state_out', {})
        if not isinstance(entry, dict) or not isinstance(exit_, dict): errors.append(f'{label}: state_in/state_out must be objects.'); previous=None; continue
        if previous is not None and not scene.get('intentional_state_change', False):
            for key in set(previous) & set(entry):
                if previous[key] != entry[key]: warnings.append(f'{label}: state {key} differs from the previous scene; check it or mark intentional_state_change.')
        previous=exit_
    return errors, warnings

def main():
    parser=argparse.ArgumentParser(description='Validate PRANCI story data. This does not review the actual video.')
    parser.add_argument('manifest', type=Path)
    args=parser.parse_args()
    try: data=json.loads(args.manifest.read_text(encoding='utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'Could not read JSON: {exc}',file=sys.stderr); return 2
    errors,warnings=inspect(data)
    for x in errors: print('LỖI: '+x)
    for x in warnings: print('CẦN XEM: '+x)
    print(f'{len(errors)} error(s); {len(warnings)} item(s) to review. This check does not replace watching and listening to the film.')
    return 1 if errors else 0
if __name__ == '__main__': sys.exit(main())
