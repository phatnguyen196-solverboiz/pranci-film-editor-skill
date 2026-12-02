# PRANCI Film Editor

PRANCI is an agent skill for turning a brief, script, or existing footage into a scene-based animated film. It guides the editor through scripting, character continuity, narration, sound mixing, and final assembly. The project keeps timing and source assets editable so a change to one scene can be made without rebuilding the whole film.

## Try the two-scene example

In the example, Linh spots a closed box in one shot and opens it in the next. The story manifest records the state of the box across the cut, who speaks, and when. The timeline example shows how a voice cue can start before the picture changes.

From the repository root, run these two checks with Python. They use the included JSON files and require no footage or audio recordings.

```sh
python scripts/check_story.py assets/story-example.json
python scripts/timeline_map.py assets/timeline-example.json
```

The first command checks the story manifest. The second maps scene-local frames and audio cues onto the film timeline. Open the [story manifest](assets/story-example.json) and [timeline example](assets/timeline-example.json) to follow the output.

## Make a film

1. Give your agent the [skill instructions](SKILL.md), a brief, the target duration and format, and any footage or recordings you want to use.
2. Produce two adjacent scenes first. Check character appearance, prop positions, and how the dialogue sounds across the cut. See the [production workflow](references/workflow.md) and [animation continuity guide](references/animation-continuity.md).
3. Assemble the prepared images or clips and recorded voices with the [FFmpeg render helper](scripts/render.py). For dialogue, ambience, or effects that overlap a cut, build a separate audio master and combine it with the picture. See the [render manifest format](references/production.md) and [audio mixing guide](references/master-audio.md).

Rendering requires FFmpeg and prepared media. Character animation and speech generation use the production tools available to your agent.
