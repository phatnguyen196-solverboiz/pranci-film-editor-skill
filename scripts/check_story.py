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
        return ['Dự án phải có danh sách scenes không rỗng.'], []
    characters = data.get('characters', [])
    if not isinstance(characters, list):
        errors.append('characters phải là danh sách.'); characters = []
    ids = set()
    for c in characters:
        if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id']:
            errors.append('Mỗi nhân vật cần id.'); continue
        if c['id'] in ids: errors.append('Trùng nhân vật: ' + c['id'])
        ids.add(c['id'])
        if not c.get('voice_id'): warnings.append('Nhân vật ' + c['id'] + ' chưa ghi voice_id.')
    seen = set(); previous = None
    for index, scene in enumerate(data['scenes'], 1):
        if not isinstance(scene, dict): errors.append(f'Cảnh {index} phải là object.'); previous=None; continue
        label = scene.get('id')
        if not isinstance(label, str) or not label.strip(): errors.append(f'Cảnh {index} cần id.'); label=f'#{index}'
        elif label in seen: errors.append('Trùng cảnh: '+label)
        seen.add(label)
        duration = scene.get('duration_seconds')
        if not number(duration) or duration <= 0:
            errors.append(f'{label}: duration_seconds phải dương và hữu hạn.'); duration=None
        if not scene.get('purpose'): warnings.append(f'{label}: chưa ghi mục đích kể chuyện.')
        if not scene.get('bridge_to_next') and index < len(data['scenes']): warnings.append(f'{label}: chưa ghi cầu nối sang cảnh sau.')
        speakers = scene.get('dialogue', [])
        if not isinstance(speakers, list): errors.append(f'{label}: dialogue phải là danh sách.'); speakers=[]
        for j, line in enumerate(speakers, 1):
            if not isinstance(line, dict): errors.append(f'{label} thoại {j}: phải là object.'); continue
            speaker=line.get('speaker_id')
            if not isinstance(speaker, str) or speaker not in ids: errors.append(f'{label} thoại {j}: speaker_id không có trong characters.')
            a, b = line.get('start'), line.get('end')
            if not number(a) or not number(b) or a < 0 or b <= a or (duration is not None and b > duration + 1e-6):
                errors.append(f'{label} thoại {j}: thời điểm không hợp lệ hoặc vượt cảnh.')
            if not line.get('audio'): warnings.append(f'{label} thoại {j}: chưa ghi tệp audio.')
            if not line.get('text'): warnings.append(f'{label} thoại {j}: chưa ghi nội dung.')
        shots=scene.get('shots', [])
        if not isinstance(shots, list): errors.append(f'{label}: shots phải là danh sách.'); shots=[]
        if not shots: warnings.append(f'{label}: chưa khai báo shot.')
        intervals = []
        for j, shot in enumerate(shots,1):
            if not isinstance(shot, dict): errors.append(f'{label} shot {j}: phải là object.'); continue
            a,b=shot.get('start'),shot.get('end')
            if not number(a) or not number(b) or a < 0 or b <= a or (duration is not None and b > duration + 1e-6):
                errors.append(f'{label} shot {j}: thời điểm không hợp lệ hoặc vượt cảnh.')
            else:
                intervals.append((a, b))
        # Check only the declared coverage, not whether the exported image is actually visible.
        # Sorted interval union permits overlaps, nesting and out-of-order shot records.
        if duration is not None and intervals:
            covered_end = 0.0
            for start, end in sorted(intervals):
                if start - covered_end > 0.05 + 1e-9:
                    warnings.append(f'{label}: thiếu shot khai báo từ {covered_end:.3f}s đến {start:.3f}s; kiểm tra hình thực tế.')
                covered_end = max(covered_end, end)
            if duration - covered_end > 0.05 + 1e-9:
                warnings.append(f'{label}: thiếu shot khai báo từ {covered_end:.3f}s đến {duration:.3f}s; kiểm tra hình thực tế.')
        entry=scene.get('state_in', {}); exit_=scene.get('state_out', {})
        if not isinstance(entry, dict) or not isinstance(exit_, dict): errors.append(f'{label}: state_in/state_out phải là object.'); previous=None; continue
        if previous is not None and not scene.get('intentional_state_change', False):
            for key in set(previous) & set(entry):
                if previous[key] != entry[key]: warnings.append(f'{label}: state {key} khác cảnh trước; kiểm tra hoặc đánh dấu intentional_state_change.')
        previous=exit_
    return errors, warnings

def main():
    parser=argparse.ArgumentParser(description='Kiểm tra dữ liệu dựng chuyện PRANCI; không đánh giá video thực tế.')
    parser.add_argument('manifest', type=Path)
    args=parser.parse_args()
    try: data=json.loads(args.manifest.read_text(encoding='utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'Không đọc được JSON: {exc}',file=sys.stderr); return 2
    errors,warnings=inspect(data)
    for x in errors: print('LỖI: '+x)
    for x in warnings: print('CẦN XEM: '+x)
    print(f'{len(errors)} lỗi; {len(warnings)} mục cần xem. Kiểm tra này không thay thế xem và nghe phim.')
    return 1 if errors else 0
if __name__ == '__main__': sys.exit(main())
