# Research and coherent production design

These are candidates for a project, not installed capabilities. Read the current project and model licenses, requirements, release and docs before use. Pin a chosen version and run a small end-to-end two-scene proof, including audio, rather than assuming components interoperate.

| Need | Candidates | What it supplies and the missing work |
|---|---|---|
| Code-driven scene animation | [Motion Canvas](https://github.com/motion-canvas/motion-canvas), [Remotion](https://github.com/remotion-dev/remotion) | Timeline/composition. Build the character rig and art separately. Remotion has its own license; check the applicable commercial terms. |
| Reusable cutout/skeletal characters | [DragonBonesJS](https://github.com/DragonBones/DragonBonesJS), [OpenToonz](https://github.com/opentoonz/opentoonz), [Synfig](https://github.com/synfig/synfig) | A rig runtime or authoring tools; confirm compatible exports, automation and renderer. A rig and expressive poses still need to be authored. |
| Vietnamese speech | [VieNeu-TTS](https://github.com/pnnbao97/VieNeu-TTS), [KorvaTTS](https://github.com/dogenthq/KorvaTTS), [Piper](https://github.com/OHF-Voice/piper1-gpl) | TTS candidates; test pronunciation, speed, emotional range and voice consistency on target hardware. Check each model, weight and voice license independently of code. |
| Mouth cues | [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) | Creates timestamped mouth shapes from recorded audio, not the recording or rig. The phonetic recognizer does not need a transcript but uses an English phone model; do not assume Vietnamese accuracy. Inspect and correct cues. |
| Timing and captions | [WhisperX](https://github.com/m-bain/whisperX), [manim-voiceover](https://github.com/ManimCommunity/manim-voiceover) | Word alignment or voiceover animation timing; verify Vietnamese alignment/model support and correct captions by listening. |
| Picture and sound finishing | [FFmpeg](https://ffmpeg.org/ffmpeg-filters.html) | Combine and mix media. `adelay`, `amix`, `sidechaincompress`, `acrossfade` and `loudnorm` are building blocks; meter and listen to results. |

## Plan for continuity

First write a story spine (hook, question, developments, payoff), then a beat sheet and a shot list. Each scene must change the story, answer a question, introduce a problem, or show a reaction. Connect scene exits to entrances using a clear visual, action, dialogue, sound, or causal bridge. Plan footage and inserts around a specific claim or beat, not as unrelated decoration. Vary shot scale and pace; reserve pauses for comprehension. Use cuts by default and transitions only when motivated.

Maintain one source of truth for character design, positions, screen direction, props, wardrobe, lighting, color palette, setting, voices and pronunciation. Track state at the end and beginning of adjoining scenes; explicitly mark intentional changes. Reuse actual rig files and voice configuration across scenes. Record voice line audio and word or cue timing, then use it as the master clock for action, lips and subtitles. Keep dialogue tracks, sound effects, room tone and music as separate stems until the final mix. Music or room tone can bridge scene boundaries without restarting at every scene; use fades or deliberate silence only when needed.

In the editable manifest record stable scene/shot/character IDs, purpose, predecessor/successor, scene-local timings, camera shot and direction, layered assets and animation cues, dialogue speaker/voice/audio and offsets, evidence source, transition intent, and the end state passed to the next scene. Map scene-local time to master timeline time and account for overlaps if a compositor uses them. Do not infer quality from the presence of fields alone.

Cut a rough assembly of at least two adjacent scenes early. View across the cut and listen to the actual soundtrack: check character/voice continuity, understandable causal flow, shot changes, pauses, clipping, abrupt room-tone/music changes and subtitle synchronization. Repair the measured or observed failures before producing the rest. Re-watch the finished film as a whole; metadata checks and isolated scene previews cannot establish editorial quality.
