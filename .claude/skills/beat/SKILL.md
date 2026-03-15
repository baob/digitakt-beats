---
name: beat
description: Create a Digitakt .syx pattern file from a natural language beat description. Use when the user asks to make, create, or generate a beat, drum pattern, rhythm, or groove — or mentions BPM, tempo, kick/snare/hihat patterns, or anything that should become a Digitakt pattern.
argument-hint: "[description of the beat you want]"
allowed-tools: Read, Write, Bash, Glob, Grep, Agent
---

# Digitakt .syx Pattern Generator

Create a .syx pattern file for an Elektron Digitakt (original, not II).

## Your task

Create a pattern for: $ARGUMENTS

## How to generate

```python
import sys
sys.path.insert(0, "PATTERN_BUILDER_PATH")  # UPDATE: absolute path to your clone of this repo
from pattern_builder import create_syx_file
```

## Output path

Save .syx files to: `OUTPUT_PATH`  <!-- UPDATE: your preferred output directory -->

## Sample mapping

**UPDATE THIS TABLE to match YOUR Digitakt's sample slots.**
Run the calibration step in the README to determine your mapping.

| Track | Sound         | Sample Slot |
|-------|---------------|-------------|
| 1     | Kick          | 1           |
| 2     | Snare         | 2           |
| 3     | Tom           | 3           |
| 4     | Clap          | 4           |
| 5     | Cowbell       | 5           |
| 6     | Closed Hi-hat | 6           |
| 7     | Open Hi-hat   | 7           |
| 8     | Cymbal        | 8           |

## Step grid

64 steps = 4 bars of 16th notes.

- Steps 1-16 = bar 1, 17-32 = bar 2, 33-48 = bar 3, 49-64 = bar 4
- Quarter notes per bar: 1, 5, 9, 13
- Eighth notes per bar: 1, 3, 5, 7, 9, 11, 13, 15
- Backbeats: 5, 13

## Minimal example

This is a simple house beat. Start here and only add complexity if the user asks for it.

```python
description = {
    "name": "HOUSE",
    "version": 9,                # Always 9 for firmware 1.50+
    "slot": 0,
    "length": 64,
    "tracks": [
        {
            "track": 1,
            "sample_slot": 1,
            "trigs": [1, 5, 9, 13, 17, 21, 25, 29, 33, 37, 41, 45, 49, 53, 57, 61],
            "velocity": 110,
            "note": 60,
            "length_default": 32,
        },
        {
            "track": 4,
            "sample_slot": 4,
            "trigs": [5, 13, 21, 29, 37, 45, 53, 61],
            "velocity": 100,
            "note": 60,
            "length_default": 14,
        },
        {
            "track": 6,
            "sample_slot": 6,
            "trigs": [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31,
                      33, 35, 37, 39, 41, 43, 45, 47, 49, 51, 53, 55, 57, 59, 61, 63],
            "velocity": 100,
            "note": 60,
            "length_default": 8,
        },
    ],
}

output_path = "OUTPUT_PATH/house.syx"  # UPDATE: your output directory
path = create_syx_file(description, output_path, version=9)
```

Notice: **no p-locks, no micro_timing, no trig_conditions, no per-step velocities.** That is intentional. Start clean. The Digitakt's sounds already sound good with their default parameters.

## Optional features

Only use these if the user specifically asks for swing, humanization, probability, or sound shaping.

**Per-step velocity** — add a `velocities` dict with step numbers as string keys:
```python
"velocities": {"1": 120, "3": 85, "5": 120, "7": 85}  # accent pattern
```

**Micro timing** — subtle swing. Values from -23 to +23. Keep it small (+2 to +5 for swing).
```python
"micro_timing": {"3": 4, "7": 4, "11": 4, "15": 4}  # swing the offbeats
```

**Trig conditions** — probability. Use on secondary hits only, never on the main groove.
```python
"trig_conditions": {"11": "1:2", "15": "3:4"}  # some hats drop out randomly
```
NEVER use "pre" or "not_pre" — these mute trigs during normal playback.

**P-locks** — per-step sound parameters. Only if user asks for sound design in the pattern.
```python
"plocks": {
    "reverb_send": {"5": 40, "13": 40},
    "delay_send": {"7": 30},
    "filter_freq": {"3": 90},
}
```

## Hard rules

1. **Keep every hit at full strength by default.** Velocity 100-120. Note 60. Length 14-32. Do not reduce velocity below 90 on any main hit (kick, snare, clap, hat). Only go lower if the user asks for ghost notes.
2. **No p-locks by default.** No filter, no reverb, no delay, no decay. The Digitakt's loaded sounds already have good settings. P-locks override those and usually make things worse.
3. **No micro timing by default.** Straight grid sounds good. Only add swing if the user asks.
4. **Kick: velocity 110-127, length 32-64.** Never p-lock filter or decay on kick.
5. **Use 2-4 tracks.** Kick + snare/clap + hat is enough for most beats.
6. **All 4 bars should be similar.** Bars 1-2 identical, bar 3 can drop one hit, bar 4 can add one fill hit. Subtle variation only.

## Genre starting points

- **House:** Kick every quarter note. Clap on 5,13. Hats on 8th notes. 120-128 BPM.
- **Techno:** Kick every quarter note. Sparse clap. Hats on 16ths or 8ths. 128-140 BPM.
- **Hip-hop:** Kick on 1,7,9 (syncopated). Snare on 5,13. Hats 16ths. 85-95 BPM.
- **Trap:** Kick on 1,11. Clap on 5,13. Rapid hat 16ths. 130-145 BPM (half-time).
- **Reggaeton:** Kick on 1,9. Clap on 4,7,12,15 (dembow). Hat 8ths. 85-100 BPM.
- **Funk:** Syncopated kick, snare on 5,13 with ghosts. Busy hats. 100-115 BPM.
- **Ambient/Dub:** Very sparse trigs across all bars. 90-110 BPM.

## Output checklist

After generating the .syx file, tell the user:

1. **File path** and which pattern slot it targets (default A01)
2. **Tracks used** and what sound is on each
3. **Recommended BPM** (not stored in the .syx file — user sets this on the Digitakt)
4. **Page reminder:** "This pattern is 64 steps (4 bars). Your Digitakt will show page 1 (16 steps) by default — press PAGE to see all 4 bars."
5. **Global FX reminder:** "If the pattern sounds too wet or muffled, check your Digitakt's global reverb, delay, and filter settings — these carry over from previous patterns and are not reset by loading a new .syx."
