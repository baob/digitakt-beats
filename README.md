# Digitakt Beats — Vibe Code Drum Patterns with Claude

Generate Elektron Digitakt patterns from natural language descriptions using Claude Code. Describe a beat in plain English, get a `.syx` file you can load directly onto your Digitakt.

```
> /beat deep minimal techno with swung hats

Created: output/deep_minimal.syx
Recommended BPM: 126
Tracks: Kick (1), Clap (4), Closed Hat (6), Open Hat (7)
```

No DAW needed. No manual step programming. Just describe the vibe and load it.

> **This project is experimental.** The real breakthrough here is the **workflow** — the pipeline from natural language to a `.syx` file your Digitakt can ingest. The included `/beat` skill is a starting point, not a finished product. It generates clean, basic patterns out of the box, but **you should customize it to your taste.** Open `.claude/skills/beat/SKILL.md` and make it yours — change the genre conventions, add style rules you care about, tweak velocity ranges, tell it to use p-locks and micro timing the way you like. The skill is just a prompt. The more you shape it, the better your beats will sound.

## How It Works

1. You describe a beat to Claude Code using the `/beat` skill
2. Claude generates a pattern description with per-step velocity, micro timing, p-locks, and trig conditions
3. `pattern_builder.py` encodes it into a binary `.syx` file matching the Digitakt's SysEx format
4. You transfer the `.syx` to your Digitakt using Elektron Transfer (or any SysEx transfer tool)
5. The pattern appears on your Digitakt ready to play — set the BPM and go

BPM is not stored in `.syx` files, so Claude will always tell you the recommended tempo.

## Requirements

- **Elektron Digitakt** (original, not Digitakt II) — tested on firmware 1.52A
- **Claude Code** (Anthropic's CLI) — [install instructions](https://docs.anthropic.com/en/docs/claude-code/overview)
- **Python 3.9+**
- **USB connection** between your computer and Digitakt
- **Elektron Transfer** app (or any SysEx transfer tool like SysEx Librarian)

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/msenejoa/digitakt-beats.git
cd digitakt-beats
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Quick smoke test (no hardware needed)

Verify the pattern builder works before connecting anything:

```bash
python pattern_builder.py demo output/test_pattern.syx
```

You should see:
```
Created demo pattern: output/test_pattern.syx
Verification: 1 message(s)
  Type: PatternKit, Index: 0, Raw: 27648 bytes
    Track 1: 4 trigs at steps [1, 5, 9, 13]
    Track 2: 2 trigs at steps [5, 13]
    Track 3: 16 trigs at steps [1, 2, 3, ...]
    Track 4: 4 trigs at steps [3, 7, 11, 15]
```

If this works, your Python environment is good. You can also verify any `.syx` file later:

```bash
python pattern_builder.py verify output/test_pattern.syx
```

### 3. Calibrate your Digitakt (CRITICAL)

Every Digitakt has a different sample layout, firmware version, and MIDI channel configuration. The calibration step discovers yours by listening to a SysEx dump from your device.

**First, prep your Digitakt:**
1. Connect via USB
2. Navigate to **SETTINGS > SYSEX DUMP > SYSEX SEND**
3. Select **PATTERN** as the type to send
4. Choose a pattern that has your drum kit loaded (don't send yet — wait for the script)

**Then run the calibration script:**
```bash
python calibrate.py
```

Once the script says "Waiting for SysEx data...", go back to your Digitakt and **press Send**.

The script will decode the dump and show you:
- Your **pattern version** (determines binary format — firmware-dependent)
- Your **sample slot mapping** (which sample is on which track)
- Which **tracks have triggers**

**Why this step exists:** During development, we discovered that the pattern version and MIDI channel are firmware-dependent. The original codebase had the MIDI channel hardcoded to 5, but the actual Digitakt was on channel 9. Without calibration, patterns will silently fail — everything *looks* right but produces no sound. This step catches those mismatches up front.

### 4. Run setup

The setup script uses your calibration results to configure the skill with the correct paths, version, and sample mapping:

```bash
python setup.py
```

It will:
1. Detect the absolute path to `pattern_builder.py` automatically
2. Ask you to confirm or customize the output directory
3. Ask for your pattern version (from calibration)
4. Walk through your sample mapping — just the sound name on each track (from calibration)
5. Write the configured skill to `.claude/skills/beat/SKILL.md` inside the repo

**No manual file editing required.** The setup script handles all the substitutions. Just run Claude Code from the repo directory and `/beat` will work:

```bash
cd digitakt-beats
claude
```

### 5. Transfer workflow

Once you have a `.syx` file:

1. Open **Elektron Transfer** (download from [Elektron's website](https://www.elektron.se/support/transfer))
2. Go to the **SysEx Transfer** tab
3. On your Digitakt: enter **SysEx Receive** mode
   - **SETTINGS > SYSEX DUMP > SYSEX RECEIVE**
4. In Transfer: load your `.syx` file and click **Send**
5. The pattern will appear in the slot specified in the file (default: A01)
6. Set the BPM that Claude recommended

**Verify before transferring** (optional but recommended for new users):
```bash
python pattern_builder.py verify output/my_beat.syx
```

This will show you the track layout and trig count so you know what to expect.

## Usage

Once set up, just use the `/beat` command in Claude Code:

```
/beat four-on-the-floor house beat with shuffled hats
/beat slow reggaeton dembow
/beat breakbeat with heavy swing
/beat ambient dub with lots of space and reverb
/beat trap beat with hi-hat rolls
/beat bossa nova rhythm
/beat afrobeat polyrhythmic groove
```

Claude will generate a `.syx` file and tell you:
- The output file path
- Which tracks are used and what's on them
- The recommended BPM

## What Makes This Special

The skill doesn't just place triggers on a grid. It uses the Digitakt's full feature set:

- **Per-step velocity** — every hit has unique dynamics
- **Micro timing** — subtle timing offsets that make patterns feel human (not quantized)
- **Parameter locks (p-locks)** — per-step filter, decay, reverb, delay values
- **Trig conditions** — probability-based triggers so the pattern evolves every loop
- **64-step patterns** — 4 bars of variation, not just 1 bar repeated

The result sounds like something a human programmed by hand on the Digitakt, not a computer-generated sequence.

## The JSON Pattern Format

Under the hood, beats are described as a simple JSON structure that `pattern_builder.py` converts into the Digitakt's binary SysEx format. This is what Claude actually generates when you use `/beat`:

```json
{
    "name": "MY BEAT",
    "version": 9,
    "slot": 0,
    "length": 64,
    "tracks": [
        {
            "track": 1,
            "sample_slot": 1,
            "trigs": [1, 5, 9, 13, 17, 21, 25, 29, 33, 37, 41, 45, 49, 53, 57, 61],
            "velocity": 110,
            "note": 60,
            "length_default": 32
        },
        {
            "track": 6,
            "sample_slot": 6,
            "trigs": [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31,
                      33, 35, 37, 39, 41, 43, 45, 47, 49, 51, 53, 55, 57, 59, 61, 63],
            "velocity": 100,
            "note": 60,
            "length_default": 8,
            "velocities": {"1": 120, "5": 120, "9": 120, "13": 120},
            "micro_timing": {"3": 4, "7": 4, "11": 4, "15": 4},
            "trig_conditions": {"11": "1:2", "15": "3:4"}
        }
    ]
}
```

Each track maps to a Digitakt audio track (1-8). `trigs` is an array of step numbers (1-64) where triggers are placed. Everything else is optional — you can add per-step `velocities`, `micro_timing`, `trig_conditions`, and `plocks` (parameter locks for filter, reverb, delay, etc.) to shape individual hits.

The beauty of this format is that it's readable and hackable. You don't need Claude to write it — you could hand-write a JSON file and run `python pattern_builder.py create my_beat.json output.syx` directly. Claude just makes it faster to go from "I want a techno beat" to a complete 64-step pattern with all the details filled in.

## Project Structure

```
digitakt-beats/
├── pattern_builder.py       # Core engine: generates .syx binary files
├── calibrate.py             # First-run: discover your Digitakt's config
├── setup.py                 # Configures the skill for your machine
├── requirements.txt         # Python dependencies
├── .claude/
│   └── skills/
│       └── beat/
│           └── SKILL.md     # Claude Code skill (setup.py configures this)
├── output/                  # Generated .syx files go here
├── LICENSE
└── README.md
```

## Troubleshooting

### Smoke test fails (`python pattern_builder.py demo ...`)
- Make sure you're in the virtual environment (`source venv/bin/activate`)
- Check Python version (`python3 --version` — needs 3.9+)

### Calibration can't find MIDI port
- Make sure Digitakt is connected via USB
- On macOS: check Audio MIDI Setup to verify the device appears
- Try unplugging and reconnecting
- If using Overbridge, make sure it's not claiming the port exclusively

### Pattern loads but no sound
- **Most common cause:** wrong pattern version for your firmware
- Run `calibrate.py` again and check the version number
- Verify your sample mapping matches what's actually loaded on your Digitakt
- Make sure you're on the right pattern slot (default is A01)
- Check that the pattern has samples loaded — an empty kit with correct trigs will be silent

### Pattern has triggers but some are silent
- Check that filter_freq p-locks aren't too low (below 50 = nearly silent on hardware)
- Kick specifically: should NEVER have filter or decay p-locks (see skill docs)
- Verify with `python pattern_builder.py verify output/file.syx` — look for unexpected track/trig counts

### Wrong MIDI channel
- This was a real issue during development — the code had channel 5 hardcoded but the Digitakt was on channel 9
- Run `calibrate.py` to detect your actual channel
- Check **SETTINGS > MIDI CONFIG > CHANNELS** on your Digitakt

### Firmware version matters
- Tested on firmware **1.52A** (pattern version 9)
- Older firmware may use different pattern versions (the builder supports v0-v9)
- The calibration step will tell you which version your firmware uses
- If you're on very old firmware, the template-based approach (v9) won't work — the builder will fall back to JSON-based construction

### `/beat` command not found in Claude Code
- Make sure you're running Claude Code **from the repo directory** (`cd digitakt-beats && claude`)
- Make sure `setup.py` ran successfully — check that `.claude/skills/beat/SKILL.md` exists in the repo
- Restart Claude Code after running setup

## How It Was Built

This project combines work from multiple sources:

### Pattern Builder
The binary `.syx` format was reverse-engineered from the **[elk-herd](https://github.com/mzero/elk-herd)** project by [@mzero](https://github.com/mzero) — an Elm-based tool for managing Elektron devices. The Elm source code defined the Digitakt's binary structure (pattern storage, track layout, p-lock format, kit structure), which was translated into Python for `pattern_builder.py`.

### MCP Server Foundation
The MIDI control layer builds on the **[digitakt-midi-mcp](https://github.com/feamster/digitakt-midi-mcp)** project by [@feamster](https://github.com/feamster) — an MCP server for controlling the Digitakt via MIDI. This project provided the MIDI infrastructure, parameter mappings, and the initial SysEx send/receive capabilities.

### The Glue: Calibration + Skill
The calibration workflow and Claude Code skill were developed through hands-on debugging with a real Digitakt. Key discoveries:
- Pattern version must match firmware (v9 for 1.50+, earlier versions for older firmware)
- A blank template captured from the real device is more reliable than building from scratch
- The `0x0010` flag on even steps in blank patterns shows as "PRE" and must be cleared
- MIDI channel, sample slots, and trig condition values all needed real-hardware validation

## Contributing

PRs welcome! Some ideas:
- **Digitakt II support** — the binary format is different, but the approach is the same
- **More genre presets** in the skill
- **Batch generation** — create multiple pattern variations at once
- **Pattern chaining** hints in the skill output
- **Sample pack recommendations** per genre
- Better calibration that can auto-detect firmware version without a SysEx dump

## License

MIT — see [LICENSE](LICENSE)

## Credits

- **[elk-herd](https://github.com/mzero/elk-herd)** by [@mzero](https://github.com/mzero) — Elektron device management tool (Elm). The binary format knowledge that makes this possible.
- **[digitakt-midi-mcp](https://github.com/feamster/digitakt-midi-mcp)** by [@feamster](https://github.com/feamster) — Digitakt MIDI MCP server. The MIDI infrastructure and initial SysEx research.
- **[Elektron](https://www.elektron.se/)** — for making the Digitakt and the Transfer app.
- **[Claude Code](https://docs.anthropic.com/en/docs/claude-code/overview)** by Anthropic — the AI coding tool that runs the skill.
