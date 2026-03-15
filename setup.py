#!/usr/bin/env python3
"""
Digitakt Beats — Setup Script

Generates a personalized Claude Code skill configured for YOUR machine:
  - Absolute path to pattern_builder.py
  - Output directory for .syx files
  - Pattern version for your firmware
  - Sample mapping from your Digitakt

Run this after calibrate.py, or standalone if you already know your config.

The skill is installed into the repo at .claude/skills/beat/SKILL.md.
Just run Claude Code from this directory and /beat will work.
"""

import os
import sys
from pathlib import Path

REPO_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
SKILL_TEMPLATE = REPO_DIR / ".claude" / "skills" / "beat" / "SKILL.md"
OUTPUT_DIR = REPO_DIR / "output"


def main():
    print("=" * 60)
    print("  Digitakt Beats — Setup")
    print("  Configure the /beat skill for your machine")
    print("=" * 60)

    # 1. Confirm paths
    print(f"\nRepo directory: {REPO_DIR}")
    print(f"Pattern builder: {REPO_DIR / 'pattern_builder.py'}")
    print(f"Default output:  {OUTPUT_DIR}")

    # Let user override output dir
    custom_output = input(f"\nOutput directory for .syx files [{OUTPUT_DIR}]: ").strip()
    if custom_output:
        output_dir = Path(custom_output).expanduser().resolve()
    else:
        output_dir = OUTPUT_DIR

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"  -> {output_dir}")

    # 2. Pattern version
    print("\nPattern version determines the binary format.")
    print("If you ran calibrate.py, it told you your version.")
    print("Firmware 1.50+ uses version 9. Older firmware uses lower.")
    version_input = input("Pattern version [9]: ").strip()
    version = int(version_input) if version_input else 9

    # 3. Sample mapping
    print("\n--- Sample mapping ---")
    print("What sound is loaded on each track of your Digitakt?")
    print("If you ran calibrate.py, it showed your mapping.")
    print("Press Enter to keep each default.\n")

    defaults = [
        "Kick",
        "Snare",
        "Tom",
        "Clap",
        "Cowbell",
        "Closed Hi-hat",
        "Open Hi-hat",
        "Cymbal",
    ]

    sample_map = []
    for i, default_name in enumerate(defaults):
        track_num = i + 1
        name = input(f"  Track {track_num} [{default_name}]: ").strip()
        if not name:
            name = default_name
        sample_map.append((track_num, name))

    # 4. Read template and substitute
    template = SKILL_TEMPLATE.read_text()

    # Replace PATTERN_BUILDER_PATH
    template = template.replace(
        'sys.path.insert(0, "PATTERN_BUILDER_PATH")  # UPDATE: absolute path to your clone of this repo',
        f'sys.path.insert(0, "{REPO_DIR}")'
    )

    # Replace OUTPUT_PATH references
    template = template.replace(
        'Save .syx files to: `OUTPUT_PATH`  <!-- UPDATE: your preferred output directory -->',
        f'Save .syx files to: `{output_dir}/`'
    )
    template = template.replace(
        'output_path = "OUTPUT_PATH/my_beat.syx"  # UPDATE: your output directory',
        f'output_path = "{output_dir}/my_beat.syx"'
    )

    # Replace version
    template = template.replace(
        '"version": 9,                # Always 9 for firmware 1.50+',
        f'"version": {version},                # Set by setup.py for your firmware'
    )

    # Replace sample mapping table
    old_table = """| Track | Sound         | Sample Slot |
|-------|---------------|-------------|
| 1     | Kick          | 1           |
| 2     | Snare         | 2           |
| 3     | Tom           | 3           |
| 4     | Clap          | 4           |
| 5     | Cowbell       | 5           |
| 6     | Closed Hi-hat | 6           |
| 7     | Open Hi-hat   | 7           |
| 8     | Cymbal        | 8           |"""

    new_rows = ["| Track | Sound         | Sample Slot |",
                "|-------|---------------|-------------|"]
    for track_num, name in sample_map:
        # Sample slot matches track number (standard Digitakt layout)
        new_rows.append(f"| {track_num}     | {name:<13} | {track_num:<11} |")
    new_table = "\n".join(new_rows)

    template = template.replace(old_table, new_table)

    # Remove the "UPDATE THIS TABLE" warning since it's now configured
    template = template.replace(
        "**UPDATE THIS TABLE to match YOUR Digitakt's sample slots.**\nRun the calibration step in the README to determine your mapping.\n\n",
        ""
    )

    # 5. Write the configured skill back to the repo
    SKILL_TEMPLATE.write_text(template)
    print(f"\nSkill configured at: {SKILL_TEMPLATE}")
    print("Run Claude Code from this repo directory and /beat will work.")

    # 6. Summary
    print("\n" + "=" * 60)
    print("  Setup complete!")
    print("=" * 60)
    print(f"\nYour config:")
    print(f"  Pattern version: {version}")
    print(f"  Output dir:      {output_dir}")
    print(f"  Tracks:")
    for track_num, name in sample_map:
        print(f"    {track_num}: {name}")
    print(f"\nTest it:")
    print(f"  python pattern_builder.py demo {output_dir}/test_pattern.syx")
    print(f"\nThen open Claude Code from this directory:")
    print(f"  cd {REPO_DIR}")
    print(f"  claude")
    print(f"  /beat four-on-the-floor house beat")


if __name__ == "__main__":
    main()
