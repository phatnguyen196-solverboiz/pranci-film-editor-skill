# Master audio mixer

`scripts/mix_master.py` combines audio cues on one master timeline into a 48 kHz stereo 24-bit PCM WAV. Times are in seconds. Cue start is absolute in the film; audio may cross a picture cut. Each source is required, paths are relative to the manifest; missing or overlong inputs fail instead of becoming silence. Optional `allow_truncate: true` explicitly permits cutting at the end of the film. `gain` is a linear multiplier, not dB. PCM WAV duration can be measured with Python; other inputs require ffprobe.

```json
{
  "duration_seconds": 10,
  "cues": [
    {"source": "audio/voice-a.wav", "start_seconds": 3.9, "gain": 1.0},
    {"source": "audio/voice-b.wav", "start_seconds": 5.5, "gain": 1.0},
    {"source": "audio/ambience.wav", "start_seconds": 0, "trim_start_seconds": 1, "trim_end_seconds": 9, "gain": 0.15}
  ]
}
```

Run `python scripts/mix_master.py manifest.json master.wav --ffmpeg PATH_TO_FFMPEG --ffprobe PATH_TO_FFPROBE`. Pass `--overwrite` only when intentionally replacing the output. The default PATH names are used if paths are omitted. No voice synthesis or source audio extraction is performed. Inputs are mixed with FFmpeg `adelay` and `amix` over a silent full-length timeline. Levels are not automatically normalized or limited; overlaps can clip. Meter and listen to the mix. Preserve original stems and keep project source footage audio explicitly as another cue if wanted.

This helper creates an audio master only; `render.py` currently does not automatically mux it into video. Use a compatible compositor/muxer to replace the final picture track's audio with the master and verify durations and sync. Do not mix the same bed twice. A real two-tone overlap was checked with FFmpeg on the development machine; no Vietnamese speech or video sync was tested.

## From scene frames to the master

Use `scripts/timeline_map.py` for integer-FPS frame mapping with explicit incoming overlaps. It is a compact sequence model, not an OTIO adapter; rational rates such as 30000/1001 are not supported. Audio cues can begin before a scene or finish after it as long as they stay within the film. For mixing, add `source` to each cue, and optionally `trim_start_seconds` and `gain`.

```json
{
  "fps": 30,
  "scenes": [
    {"id":"s01","duration_frames":150},
    {"id":"s02","duration_frames":120,"overlap_in_frames":15}
  ],
  "audio_cues": [
    {"id":"a","scene_id":"s01","local_start_frame":120,"duration_frames":40,"source":"audio/a.wav"},
    {"id":"b","scene_id":"s02","local_start_frame":-10,"duration_frames":45,"source":"audio/b.wav"}
  ]
}
```

1. Run `python scripts/timeline_map.py timeline.json` to inspect scene and cue frames.
2. Run `python scripts/build_audio_manifest.py timeline.json mix.json` to convert frame cues into the mixer manifest, preserving source references relative to the new manifest. The exact cue length determines the source trim; source audio must be at least that long. Cross-volume Windows paths may be absolute, so check before sharing. No files are synthesized.
3. Run `python scripts/mix_master.py mix.json master.wav --ffmpeg PATH_TO_FFMPEG`. PCM WAV source duration is read by Python; ffprobe is required for other formats. A too-long Windows command reports an error; split a large project into stems rather than losing cues. Verify the finished picture/audio sync after muxing.
