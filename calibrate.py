#!/usr/bin/env python3
"""
Digitakt Calibration Tool

Helps you discover your Digitakt's MIDI channel, firmware version,
and sample mapping by listening to SysEx dumps from the device.

Usage:
  1. Connect your Digitakt via USB
  2. Run this script: python calibrate.py
  3. On your Digitakt: go to SysEx Dump mode and send a pattern
  4. The script will listen, decode, and show your config
"""

import os
import sys
import time

# Ensure pattern_builder can be imported regardless of working directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import mido
except ImportError:
    print("ERROR: mido is not installed. Run: pip install mido python-rtmidi")
    sys.exit(1)

from pattern_builder import parse_sysex_message, ELEKTRON_SYSEX_HEADER


def list_midi_ports():
    """List all available MIDI ports."""
    print("\n=== Available MIDI Ports ===\n")

    inputs = mido.get_input_names()
    outputs = mido.get_output_names()

    print("INPUT ports (for receiving from Digitakt):")
    if not inputs:
        print("  (none found)")
    for i, name in enumerate(inputs):
        print(f"  [{i}] {name}")

    print("\nOUTPUT ports (for sending to Digitakt):")
    if not outputs:
        print("  (none found)")
    for i, name in enumerate(outputs):
        print(f"  [{i}] {name}")

    return inputs, outputs


def find_digitakt_port(ports):
    """Try to auto-detect a Digitakt MIDI port."""
    for port in ports:
        lower = port.lower()
        if "digitakt" in lower or "elektron" in lower:
            return port
    return None


def listen_for_sysex(port_name, timeout=60):
    """Listen on a MIDI port for SysEx messages."""
    print(f"\nListening on: {port_name}")
    print(f"Timeout: {timeout} seconds")
    print("Waiting for SysEx data from your Digitakt...")
    print("(On your Digitakt: SETTINGS > SYSEX DUMP > SYSEX SEND > PATTERN > press Send)\n")

    try:
        with mido.open_input(port_name) as port:
            start_time = time.time()

            while time.time() - start_time < timeout:
                msg = port.receive(block=False)
                if msg is None:
                    time.sleep(0.01)
                    continue

                if msg.type == "sysex":
                    # mido strips F0/F7, we need to add them back
                    full_msg = bytes([0xF0]) + bytes(msg.data) + bytes([0xF7])
                    print(f"Received SysEx message: {len(full_msg)} bytes")

                    parsed = parse_sysex_message(full_msg)
                    if parsed:
                        print("\n=== Decoded SysEx ===")
                        print(f"  Type: {parsed.get('type', 'unknown')}")
                        print(f"  Index: {parsed.get('index', '?')}")
                        print(f"  Raw size: {parsed.get('raw_size', '?')} bytes")

                        if "pattern_version" in parsed:
                            print(f"\n  Pattern version: {parsed['pattern_version']}")
                            print(f"  Pattern name: '{parsed.get('name', '')}'")
                            print(f"  Kit index: {parsed.get('kit_index', '?')}")

                            if "sounds" in parsed:
                                print("\n  Sample mapping:")
                                for s in parsed["sounds"]:
                                    print(f"    Track {s['sound']}: sample slot {s['sample_slot']} (name: '{s['name']}')")

                            if "tracks" in parsed:
                                print("\n  Active tracks:")
                                for t in parsed["tracks"]:
                                    if t["trig_count"] > 0:
                                        print(f"    Track {t['track']}: {t['trig_count']} trigs")

                            v = parsed["pattern_version"]
                            print(f"\n  --- Calibration Result ---")
                            print(f"  Your Digitakt uses pattern version: {v}")
                            if v >= 7:
                                print(f"  Template-based creation (v9) is recommended.")
                            return parsed

                elif msg.type == "note_on":
                    channel = msg.channel + 1
                    print(f"  Note ON: note={msg.note}, vel={msg.velocity}, channel={channel}")

            print(f"\nTimeout after {timeout} seconds. No SysEx received.")
            print("Make sure:")
            print("  1. Digitakt is connected via USB")
            print("  2. You selected the correct MIDI port")
            print("  3. On Digitakt: SETTINGS > SYSEX DUMP > SYSEX SEND > PATTERN > Send")
            return None

    except Exception as e:
        print(f"Error: {e}")
        return None


def main():
    print("=" * 60)
    print("  Digitakt Calibration Tool")
    print("  Discover your Digitakt's config for the beat skill")
    print("=" * 60)

    inputs, outputs = list_midi_ports()

    if not inputs:
        print("\nNo MIDI input ports found!")
        print("Make sure your Digitakt is connected via USB.")
        sys.exit(1)

    # Try auto-detect
    auto_port = find_digitakt_port(inputs)
    if auto_port:
        print(f"\nAuto-detected Digitakt port: {auto_port}")
        choice = input("Use this port? [Y/n]: ").strip().lower()
        if choice in ("", "y", "yes"):
            port_name = auto_port
        else:
            idx = int(input("Enter port number: "))
            port_name = inputs[idx]
    else:
        print("\nCould not auto-detect Digitakt.")
        idx = int(input("Enter input port number: "))
        port_name = inputs[idx]

    result = listen_for_sysex(port_name)

    if result and "pattern_version" in result:
        print("\n" + "=" * 60)
        print("  Calibration complete!")
        print("=" * 60)
        print("\nRun the setup script next to configure the skill:")
        print("  python setup.py")
        print("\nIt will use your calibration results to generate")
        print("a ready-to-use Claude Code skill.")


if __name__ == "__main__":
    main()
