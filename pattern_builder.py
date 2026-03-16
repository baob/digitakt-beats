"""
Digitakt Pattern Builder — Create .syx pattern files for Elektron Digitakt (original).

Binary format reverse-engineered from the Elk-Herd Elm source code.
Supports pattern versions 0-9 (all known Digitakt OS releases).

The SysEx wire format is:
  F0 00 20 3C 0A  00 50 01 01 <index>  <7bit-encoded PatternKit>  <chk14> <len14>  F7

The PatternKit storage is the concatenation of:
  - Pattern storage (version-dependent size, e.g. 25088 for v1-v9)
  - Kit storage (always 2560 for DT1)
"""

import struct
import json
import base64
import zlib
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


# ──────────────────────────────────────────────────────────────────────
# Version tables (derived from Elektron.Digitakt.CppStructs)
# ──────────────────────────────────────────────────────────────────────

PATTERN_SIZEOF        = {0:23040, 1:25088, 2:25088, 3:25088, 4:25088, 5:25088, 6:25088, 7:25088, 8:25088, 9:25088}
PATTERN_PLOCKS_INDEX  = {0:12468, 1:14516, 2:14516, 3:14548, 4:14548, 5:14548, 6:14548, 7:14564, 8:14564, 9:14580}
PATTERN_KIT_INDEX     = {0:22896, 1:24944, 2:24944, 3:24976, 4:24976, 5:24976, 6:24976, 7:24992, 8:24992, 9:25008}

TRACK_SIZEOF              = {0:779, 1:907, 2:909, 3:909, 4:910, 5:911}
TRACK_SOUND_SLOT_LOCKS    = {1:832, 2:832, 3:832, 4:832, 5:832}  # v0 has none

KIT_SIZEOF         = {i: 2560 for i in range(10)}
KIT_TRACK_SOUNDS   = {i: 36   for i in range(10)}
KIT_MIDI_PARAMS    = {i: 1424 for i in range(10)}

MIDI_SETUP_SIZEOF      = {0: 108, 1: 108}
MIDI_SETUP_ENABLE_MASK = {0: 100, 1: 100}

SOUND_SIZEOF       = {0: 160, 1: 160, 2: 160}
SOUND_SAMPLE_SLOT  = {0: 52,  1: 68,  2: 68}
SOUND_SAMPLE_FILE  = {0: 132, 1: 132, 2: 132}
SOUND_SAMPLE_PARAM_ID = {0: 12, 1: 20, 2: 20}

# Pattern version -> track child version
PATTERN_TO_TRACK_VERSION = {
    0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 4, 8: 4, 9: 5,
}

# Kit version -> sound child version
KIT_TO_SOUND_VERSION = {
    0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 1, 7: 1, 8: 2, 9: 2,
}

# Kit version -> midiSetup child version
KIT_TO_MIDI_VERSION = {
    0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 1, 7: 1, 8: 1, 9: 1,
}

NUM_TRACKS    = 16
NUM_STEPS     = 64
NUM_PLOCKS    = 80
NUM_SOUNDS    = 8
NUM_MIDI_SETUPS = 8
NUM_SAMPLES   = 128

MAGIC_HEAD = 0xBEEFBACE
EMPTY_SAMPLE_INODE = 0xFFFFFFFF

# Real blank pattern dumped from a Digitakt running firmware 1.52A (pattern version 9).
# Used as a template for clone-and-modify pattern creation — ensures all default flags
# and offsets match what the Digitakt expects.
_V9_BLANK_TEMPLATE_B64 = (
    "eNrt2jtOw0AYReHrOAlEQigdCBqvAIl3CgoXiPAGCdFTuLYo6cy6UrCEbAV2AIOdGIgx0mhgopDz"
    "jyyRBzOfBaezpI6k7jSv1xkfOY7r+RuO03Gcad//rM9Bstx+jOPY1NBIWiJHciRHciRHciRHciRH"
    "ciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRHciRH"
    "ciRHciRHcpzbHN3/odz/IAgQIECAAAECBAgQIECAAAECBAgQIECAAAECBAgQIECAAAECBAgQIECA"
    "AAGC/yWoTu/90cVAahjer29eebw0mVhPz4Oh8sOlm6vby8No89O3781qmhWbVUxQfhbnKxy995Dv"
    "HSjLP/m4stG3s3KHWKm+bvbNY8BrWpcGw5elqm/L2tfw6tu29oVefTvWvqZX3661r+XVt2fta3v1"
    "7Vv7Frz6eta+xT/0Ffmt5L8XmXVnfkrNid3ydWq2ibRqrkJzXZ46NkzKf5iguOfQrLp7Hk9Us8WR"
    "+jrWiU51pnNdcBZncVZd53M9b5bmZHk="
)

def _get_v9_blank_template() -> bytearray:
    return bytearray(zlib.decompress(base64.b64decode(_V9_BLANK_TEMPLATE_B64)))


# ──────────────────────────────────────────────────────────────────────
# Per-trig data offsets within a track (track_v5, used by pattern v9)
# ──────────────────────────────────────────────────────────────────────

TRIG_NOTE_OFFSET    = 128   # 64 × uint8, 0xFF = use track default
TRIG_VEL_OFFSET     = 192   # 64 × uint8, 0xFF = use track default
TRIG_LEN_OFFSET     = 256   # 64 × uint8, 0xFF = use track default
TRIG_COND_OFFSET    = 320   # 64 × uint8, 0 = always play
TRIG_UTIME_OFFSET   = 384   # 64 × uint8, 0xFF = on grid (no micro timing)
TRIG_RETRIG_RATE    = 448   # 64 × uint8, default = 46 (unverified — likely retrig rate)
TRIG_RETRIG_VEL     = 512   # 64 × uint8, default = 9 (unverified — likely retrig velocity curve)
TRIG_RETRIG_FLAGS   = 576   # 64 × uint8, default = 0 (unverified — likely filter/LFO trig flags)
# Offsets 640, 704, 768: 3 more per-step uint8 arrays, all 0xFF default (unknown)
TRACK_DEFAULT_NOTE  = 896   # uint8, default = 60 (C4)
TRACK_DEFAULT_VEL   = 897   # uint8, default = 100
TRACK_DEFAULT_LEN   = 898   # uint8, default = 14
TRACK_PATTERN_LEN   = 905   # uint8, default = 16

# Trig condition values (for conditional trigs)
TRIG_CONDITIONS = {
    "always": 0, "fill": 1, "not_fill": 2,
    "pre": 3, "not_pre": 4, "nei": 5, "not_nei": 6,
    "1st": 7, "not_1st": 8,
    "1:2": 9, "2:2": 10, "1:3": 11, "2:3": 12, "3:3": 13,
    "1:4": 14, "2:4": 15, "3:4": 16, "4:4": 17,
    "1:5": 18, "2:5": 19, "3:5": 20, "4:5": 21, "5:5": 22,
    "1:6": 23, "2:6": 24, "3:6": 25, "4:6": 26, "5:6": 27, "6:6": 28,
    "1:7": 29, "2:7": 30, "3:7": 31, "4:7": 32, "5:7": 33, "6:7": 34, "7:7": 35,
    "1:8": 36, "2:8": 37, "3:8": 38, "4:8": 39, "5:8": 40, "6:8": 41, "7:8": 42, "8:8": 43,
}

# P-lock parameter IDs for sound_v2 (pattern v9, kit v9)
# The paramId maps to the sequential parameter index in the sound structure.
# Values are stored as uint16be with the actual value in the high byte (value << 8).
# 0xFF00 = no lock for this step.
PLOCK_PARAMS = {
    # SRC page
    "tune": 0,              # default 0 (center)
    "fine_tune": 1,         # default 112 (estimated)
    "play_mode": 3,         # default 4
    "sample_start": 5,      # default 64
    "sample_end": 6,        # default 64
    "sample_loop": 7,       # default 0 (estimated)
    "bit_reduction": 8,     # default 0
    # FLTR page
    "filter_freq": 15,      # default 64 (center)
    "filter_resonance": 16, # default 64
    "filter_type": 18,      # default 3
    "sample_slot": 20,      # default 1 (CONFIRMED)
    "sample_length": 22,    # default 120
    "volume": 24,           # default 100
    "sample_level": 26,     # default 127
    "pan": 28,              # default 64 (center)
    "filter_attack": 30,    # default 64
    "filter_decay": 31,     # default 0
    "filter_sustain": 32,   # default 64
    "filter_release": 33,   # default 0
    "filter_env_depth": 34, # default 127
    # AMP page
    "amp_attack": 36,       # default 0
    "amp_hold": 37,         # default 0
    "amp_decay": 38,        # default 127
    "overdrive": 39,        # default 64
    "delay_send": 40,       # default 0
    "reverb_send": 41,      # default 0
    "amp_volume": 42,       # default 0
    "amp_pan": 43,          # default 64 (center)
    # LFO page
    "lfo_speed": 44,        # default 110
    "lfo_multiplier": 45,   # default 0
    "lfo_fade": 46,         # default 0
    "lfo_destination": 47,  # default 0
    "lfo_waveform": 48,     # default 0
    "lfo_start_phase": 49,  # default 0
    "lfo_trig_mode": 50,    # default 0
    "lfo_depth": 51,        # default 0
}


# ──────────────────────────────────────────────────────────────────────
# 7-bit encoding (Elektron SysEx transport)
# ──────────────────────────────────────────────────────────────────────

def seven_bit_encode(data: bytes) -> bytes:
    """Encode raw bytes to 7-bit clean format for SysEx transport.

    Every 7 input bytes become 8 output bytes:
      byte 0: high bits of the next 7 bytes (MSB-first)
      bytes 1-7: the 7 input bytes with bit 7 cleared
    """
    out = bytearray()
    i = 0
    length = len(data)
    while i < length:
        group = data[i : i + 7]
        hi = 0
        for b in group:
            hi = (hi << 1) | (b >> 7)
        # Pad hi bits if group is short
        hi <<= (7 - len(group))
        out.append(hi & 0x7F)
        for b in group:
            out.append(b & 0x7F)
        i += 7
    return bytes(out)


def seven_bit_decode(data: bytes) -> bytes:
    """Decode 7-bit encoded data back to raw bytes."""
    out = bytearray()
    i = 0
    length = len(data)
    while i < length:
        if i + 1 > length:
            break
        hi_byte = data[i]
        group_size = min(7, length - i - 1)
        for k in range(group_size):
            bit_pos = 6 - k  # MSB first
            hi_bit = ((hi_byte >> bit_pos) & 1) << 7
            lo = data[i + 1 + k] & 0x7F
            out.append(hi_bit | lo)
        i += 1 + group_size
    return bytes(out)


# ──────────────────────────────────────────────────────────────────────
# SysEx framing
# ──────────────────────────────────────────────────────────────────────

ELEKTRON_SYSEX_HEADER = bytes([0xF0, 0x00, 0x20, 0x3C])
DIGITAKT_DEVICE_ID = 0x14
PATTERN_KIT_RESPONSE = 0x50


def build_uint14be(v: int) -> bytes:
    return bytes([(v >> 7) & 0x7F, v & 0x7F])


def wrap_sysex(pattern_kit_binary: bytes, slot_index: int = 0) -> bytes:
    """Wrap a raw PatternKit binary in a complete SysEx message.

    The result is a complete .syx file ready to send to the Digitakt.
    """
    encoded = seven_bit_encode(pattern_kit_binary)
    checksum = sum(encoded) & 0x3FFF
    count = (len(encoded) + 5) & 0x3FFF

    msg = bytearray()
    msg += ELEKTRON_SYSEX_HEADER
    msg.append(DIGITAKT_DEVICE_ID)
    # Inner dump envelope: 00 <type> 01 01 <index>
    msg.append(0x00)
    msg.append(PATTERN_KIT_RESPONSE)
    msg.append(0x01)
    msg.append(0x01)
    msg.append(slot_index & 0x7F)
    msg += encoded
    msg += build_uint14be(checksum)
    msg += build_uint14be(count)
    msg.append(0xF7)
    return bytes(msg)


# ──────────────────────────────────────────────────────────────────────
# Binary structure builders
# ──────────────────────────────────────────────────────────────────────

def encode_chars(s: str, length: int) -> bytes:
    """Encode a string to fixed-length Windows-1252 bytes, null-padded."""
    encoded = s.encode('latin-1', errors='replace')[:length]
    return encoded.ljust(length, b'\x00')


def build_sample(inode=EMPTY_SAMPLE_INODE, hash_=0, filesize=0, seqnr=0) -> bytes:
    return struct.pack('>IIII', inode, hash_, filesize, seqnr)


EMPTY_SAMPLE = build_sample()


def build_sound(version: int, name: str = "", sample_slot: int = 0,
                sample: Optional[bytes] = None) -> bytes:
    """Build a Sound storage structure."""
    sizeof = SOUND_SIZEOF[version]
    slot_offset = SOUND_SAMPLE_SLOT[version]
    file_offset = SOUND_SAMPLE_FILE[version]
    if sample is None:
        sample = EMPTY_SAMPLE

    buf = bytearray(sizeof)
    # magicHead
    struct.pack_into('>I', buf, 0, MAGIC_HEAD)
    # version
    struct.pack_into('>I', buf, 4, version)
    # tagMask
    struct.pack_into('>I', buf, 8, 0)
    # name (16 chars at offset 12)
    buf[12:28] = encode_chars(name, 16)
    # sampleSlot
    buf[slot_offset] = sample_slot & 0xFF
    # sample file (16 bytes)
    buf[file_offset:file_offset + 16] = sample
    return bytes(buf)


def build_midi_setup(version: int, enabled: bool = False) -> bytes:
    """Build a MidiSetup storage structure."""
    sizeof = MIDI_SETUP_SIZEOF[version]
    enable_offset = MIDI_SETUP_ENABLE_MASK[version]

    buf = bytearray(sizeof)
    # No magicHead for DT1 midiSetup
    # version
    struct.pack_into('>I', buf, 0, version)
    # enableMask
    mask = 0x0001 if enabled else 0x0000
    struct.pack_into('>H', buf, enable_offset, mask)
    return bytes(buf)


def build_kit(version: int, name: str = "",
              sounds: Optional[list[bytes]] = None,
              midi_setups: Optional[list[bytes]] = None) -> bytes:
    """Build a Kit storage structure."""
    sizeof = KIT_SIZEOF[version]
    sounds_offset = KIT_TRACK_SOUNDS[version]
    midi_offset = KIT_MIDI_PARAMS[version]

    sound_v = KIT_TO_SOUND_VERSION[version]
    midi_v = KIT_TO_MIDI_VERSION[version]

    if sounds is None:
        sounds = [build_sound(sound_v, sample_slot=i + 1) for i in range(NUM_SOUNDS)]
    if midi_setups is None:
        midi_setups = [build_midi_setup(midi_v) for _ in range(NUM_MIDI_SETUPS)]

    buf = bytearray(sizeof)
    # No magicHead for DT1
    # version
    struct.pack_into('>I', buf, 0, version)
    # name (16 chars at offset 4)
    buf[4:20] = encode_chars(name, 16)
    # sounds
    offset = sounds_offset
    for s in sounds:
        buf[offset:offset + len(s)] = s
        offset += len(s)
    # midi setups
    offset = midi_offset
    for m in midi_setups:
        buf[offset:offset + len(m)] = m
        offset += len(m)
    return bytes(buf)


@dataclass
class Trig:
    """A single sequencer trig (step)."""
    step: int               # 0-63
    note: int = 60          # MIDI note (not used in audio tracks, but stored)
    velocity: int = 100     # 0-127
    length: int = 0         # 0 = default
    sound_lock: int = 0xFF  # 0xFF = no lock, else sound pool index


@dataclass
class PLockEntry:
    """A parameter lock: one parameter value for each of 64 steps on one track."""
    param_id: int
    track: int   # 0-15
    steps: list[int] = field(default_factory=lambda: [0] * NUM_STEPS)
    # For sample plocks (DT1): high byte = sample slot, 0xFF00 = no lock


def build_track(track_version: int, trigs: Optional[list[Trig]] = None,
                sound_plocks: Optional[list[int]] = None) -> bytes:
    """Build a Track storage structure.

    trigs: list of Trig objects for steps that should trigger.
    sound_plocks: 64 uint8 values (0xFF = no lock).
    """
    sizeof = TRACK_SIZEOF[track_version]
    has_sound_locks = track_version in TRACK_SOUND_SLOT_LOCKS
    sound_locks_offset = TRACK_SOUND_SLOT_LOCKS.get(track_version)

    buf = bytearray(sizeof)
    # No version field (external)

    # Steps: 64 x uint16be starting at offset 0
    steps = [0x0000] * NUM_STEPS
    if trigs:
        for t in trigs:
            if 0 <= t.step < NUM_STEPS:
                # Bit 0 = trig flag
                steps[t.step] = 0x0001  # Just the trig flag
    for i, step_val in enumerate(steps):
        struct.pack_into('>H', buf, i * 2, step_val)

    # Sound slot locks
    if has_sound_locks and sound_locks_offset is not None:
        if sound_plocks is None:
            sound_plocks = [0xFF] * NUM_STEPS
        for i, val in enumerate(sound_plocks[:NUM_STEPS]):
            buf[sound_locks_offset + i] = val & 0xFF

    return bytes(buf)


def build_plock(param_id: int, track: int,
                steps: Optional[list[int]] = None) -> bytes:
    """Build a PLock storage structure (patternParamLocksStorage_v0_t).

    No version field in binary (external, always v0).
    Layout: paramId(1) + track(1) + 64 steps(128) = 130 bytes.
    """
    buf = bytearray(130)
    buf[0] = param_id & 0xFF
    buf[1] = track & 0xFF
    if steps is None:
        steps = [0] * NUM_STEPS
    for i, val in enumerate(steps[:NUM_STEPS]):
        struct.pack_into('>H', buf, 2 + i * 2, val & 0xFFFF)
    return bytes(buf)


def build_pattern(version: int, name: str = "",
                  tracks: Optional[list[bytes]] = None,
                  plocks: Optional[list[bytes]] = None,
                  kit_index: int = 0) -> bytes:
    """Build a Pattern storage structure."""
    sizeof = PATTERN_SIZEOF[version]
    plocks_offset = PATTERN_PLOCKS_INDEX[version]
    kit_idx_offset = PATTERN_KIT_INDEX[version]
    track_v = PATTERN_TO_TRACK_VERSION[version]

    if tracks is None:
        tracks = [build_track(track_v) for _ in range(NUM_TRACKS)]
    if plocks is None:
        plocks = [build_plock(0, 0) for _ in range(NUM_PLOCKS)]

    buf = bytearray(sizeof)
    # version
    struct.pack_into('>I', buf, 0, version)
    # tracks
    offset = 4
    for t in tracks:
        buf[offset:offset + len(t)] = t
        offset += len(t)
    # plocks at known offset
    offset = plocks_offset
    for p in plocks:
        buf[offset:offset + len(p)] = p
        offset += len(p)
    # name (16 chars right after plocks)
    name_offset = plocks_offset + NUM_PLOCKS * 130
    buf[name_offset:name_offset + 16] = encode_chars(name, 16)
    # kitIndex
    buf[kit_idx_offset] = kit_index & 0xFF
    return bytes(buf)


def build_pattern_kit(version: int, name: str = "",
                      tracks: Optional[list[bytes]] = None,
                      plocks: Optional[list[bytes]] = None,
                      kit_index: int = 0,
                      sounds: Optional[list[bytes]] = None,
                      midi_setups: Optional[list[bytes]] = None) -> bytes:
    """Build a complete PatternKit binary (pattern + kit concatenated)."""
    pattern = build_pattern(version, name, tracks, plocks, kit_index)
    kit = build_kit(version, name, sounds, midi_setups)
    return pattern + kit


# ──────────────────────────────────────────────────────────────────────
# High-level pattern creation from JSON description
# ──────────────────────────────────────────────────────────────────────

def create_pattern_from_json(description: dict, version: int = 9) -> bytes:
    """Create a PatternKit binary from a JSON description.

    Expected JSON schema:
    {
        "name": "MY PATTERN",       // up to 16 chars
        "version": 5,               // pattern version (0-9), default 5
        "slot": 0,                  // pattern slot index (0-127)
        "tracks": [
            {
                "track": 1,          // 1-16 (1-8 = audio, 9-16 = MIDI)
                "sample_slot": 3,    // sample slot (1-128) for audio tracks
                "trigs": [1, 5, 9, 13],     // step numbers (1-64) with triggers
                "velocity": 100,             // default velocity for all trigs
                "sound_locks": {             // optional per-step sound locks
                    "3": 5,                  // step 3 -> sound pool slot 5
                    "7": 12
                },
                "sample_locks": {            // optional per-step sample locks
                    "5": 42                  // step 5 -> sample 42
                }
            }
        ],
        "midi_tracks": [
            {
                "track": 9,          // 9-16 (MIDI tracks)
                "channel": 1,        // MIDI channel (1-16)
                "enabled": true
            }
        ]
    }

    Returns the raw PatternKit binary (not SysEx-wrapped).
    """
    v = description.get("version", version)
    name = description.get("name", "")[:16]
    slot = description.get("slot", 0)

    track_v = PATTERN_TO_TRACK_VERSION[v]
    sound_v = KIT_TO_SOUND_VERSION[v]
    midi_v = KIT_TO_MIDI_VERSION[v]

    # Build tracks
    track_bins = []
    track_sample_slots = [i + 1 for i in range(NUM_SOUNDS)]  # Default: 1-8
    plock_entries = []

    # Parse track descriptions
    track_descs = {t.get("track", 0): t for t in description.get("tracks", [])}

    for track_idx in range(NUM_TRACKS):
        track_num = track_idx + 1
        desc = track_descs.get(track_num, {})

        # Build trigs
        trig_steps = desc.get("trigs", [])
        default_vel = desc.get("velocity", 100)
        trigs = []
        for s in trig_steps:
            step = s - 1  # Convert 1-indexed to 0-indexed
            if 0 <= step < NUM_STEPS:
                trigs.append(Trig(step=step, velocity=default_vel))

        # Sound locks
        sound_lock_map = desc.get("sound_locks", {})
        sound_plocks = [0xFF] * NUM_STEPS
        for step_str, lock_val in sound_lock_map.items():
            step = int(step_str) - 1  # 1-indexed
            if 0 <= step < NUM_STEPS:
                sound_plocks[step] = lock_val & 0xFF

        track_bins.append(build_track(track_v, trigs, sound_plocks))

        # Sample slot for this track's sound (audio tracks only)
        if track_idx < NUM_SOUNDS:
            sample_slot = desc.get("sample_slot", track_idx + 1)
            track_sample_slots[track_idx] = sample_slot

        # Sample locks (parameter locks for the sample parameter)
        sample_locks = desc.get("sample_locks", {})
        if sample_locks:
            param_id = SOUND_SAMPLE_PARAM_ID[sound_v]
            steps = [0xFF00] * NUM_STEPS  # 0xFF00 = no lock for DT1
            for step_str, slot_val in sample_locks.items():
                step = int(step_str) - 1
                if 0 <= step < NUM_STEPS:
                    steps[step] = (slot_val & 0xFF) << 8
            plock_entries.append(PLockEntry(param_id=param_id, track=track_idx, steps=steps))

    # Build PLocks (pad to 80)
    plock_bins = []
    for entry in plock_entries[:NUM_PLOCKS]:
        plock_bins.append(build_plock(entry.param_id, entry.track, entry.steps))
    while len(plock_bins) < NUM_PLOCKS:
        plock_bins.append(build_plock(0, 0))

    # Build sounds
    sounds = []
    for i in range(NUM_SOUNDS):
        sounds.append(build_sound(sound_v, sample_slot=track_sample_slots[i]))

    # Build MIDI setups
    midi_descs = {t.get("track", 0): t for t in description.get("midi_tracks", [])}
    midi_setups = []
    for i in range(NUM_MIDI_SETUPS):
        midi_track_num = i + 9  # MIDI tracks are 9-16
        md = midi_descs.get(midi_track_num, {})
        enabled = md.get("enabled", False)
        midi_setups.append(build_midi_setup(midi_v, enabled=enabled))

    return build_pattern_kit(
        version=v,
        name=name,
        tracks=track_bins,
        plocks=plock_bins,
        kit_index=slot,
        sounds=sounds,
        midi_setups=midi_setups,
    )


def create_pattern_from_template(description: dict) -> bytes:
    """Create a v9 PatternKit by cloning the real Digitakt blank template.

    This is the most reliable approach — the template contains all the correct
    default flags and offsets that the Digitakt firmware expects.

    Supports per-trig note, velocity, length, trig conditions, and parameter locks.

    Track description format:
    {
        "track": 1,
        "trigs": [1, 5, 9, 13],          # Steps with triggers (1-indexed)
        "sample_slot": 1,                 # Sample assignment
        "velocity": 100,                  # Default velocity for this track
        "note": 60,                       # Default note for this track (MIDI note)
        "notes": {"1": 60, "5": 62},     # Per-step note overrides
        "velocities": {"1": 127, "5": 80},  # Per-step velocity overrides
        "lengths": {"1": 64, "5": 32},   # Per-step length overrides (0-127)
        "trig_conditions": {"5": "fill", "13": "2:3"},  # Per-step conditions
        "plocks": {                       # Parameter locks per step
            "filter_freq": {"1": 100, "5": 30},
            "delay_send": {"1": 0, "9": 80},
            "amp_decay": {"1": 127, "5": 40}
        },
        "sound_locks": {"3": 5},
        "sample_locks": {"5": 42}
    }
    """
    buf = _get_v9_blank_template()
    v = 9
    track_v = PATTERN_TO_TRACK_VERSION[v]  # 5
    track_size = TRACK_SIZEOF[track_v]     # 911
    sound_v = KIT_TO_SOUND_VERSION[v]      # 2

    name = description.get("name", "")[:16]
    slot = description.get("slot", 0)
    pattern_length = description.get("length", 16)

    # Set pattern name
    plocks_offset = PATTERN_PLOCKS_INDEX[v]
    name_offset = plocks_offset + NUM_PLOCKS * 130
    buf[name_offset:name_offset + 16] = encode_chars(name, 16)

    # Set kit index
    kit_idx_offset = PATTERN_KIT_INDEX[v]
    buf[kit_idx_offset] = slot & 0xFF

    # Set kit name (at pattern_sizeof + 4)
    kit_start = PATTERN_SIZEOF[v]
    buf[kit_start + 4:kit_start + 20] = encode_chars(name, 16)

    # Process track descriptions
    track_descs = {t.get("track", 0): t for t in description.get("tracks", [])}
    plock_entries = []

    for track_idx in range(NUM_TRACKS):
        track_num = track_idx + 1
        desc = track_descs.get(track_num, {})
        track_offset = 4 + track_idx * track_size

        # Set pattern length for this track
        buf[track_offset + TRACK_PATTERN_LEN] = pattern_length & 0xFF

        # Set track defaults
        default_note = desc.get("note", 60)
        default_vel = desc.get("velocity", 100)
        default_len = desc.get("length_default", 14)
        buf[track_offset + TRACK_DEFAULT_NOTE] = default_note & 0x7F
        buf[track_offset + TRACK_DEFAULT_VEL] = default_vel & 0x7F
        buf[track_offset + TRACK_DEFAULT_LEN] = default_len & 0x7F

        # Clear all trig flags for this track first — the blank template has 0x0010
        # on even-numbered steps which shows as "PRE" on the Digitakt display.
        for step in range(NUM_STEPS):
            off = track_offset + step * 2
            struct.pack_into('>H', buf, off, 0x0000)

        # Set trigs: write 0x0001 on specified steps (clean, no inherited flags)
        trig_steps = desc.get("trigs", [])
        for s in trig_steps:
            step = s - 1  # 1-indexed to 0-indexed
            if 0 <= step < NUM_STEPS:
                off = track_offset + step * 2
                struct.pack_into('>H', buf, off, 0x0001)

        # Per-step note overrides
        notes_map = desc.get("notes", {})
        for step_str, note_val in notes_map.items():
            step = int(step_str) - 1
            if 0 <= step < NUM_STEPS:
                buf[track_offset + TRIG_NOTE_OFFSET + step] = note_val & 0x7F

        # Per-step velocity overrides
        vel_map = desc.get("velocities", {})
        for step_str, vel_val in vel_map.items():
            step = int(step_str) - 1
            if 0 <= step < NUM_STEPS:
                buf[track_offset + TRIG_VEL_OFFSET + step] = vel_val & 0x7F

        # Per-step length overrides
        len_map = desc.get("lengths", {})
        for step_str, len_val in len_map.items():
            step = int(step_str) - 1
            if 0 <= step < NUM_STEPS:
                buf[track_offset + TRIG_LEN_OFFSET + step] = len_val & 0x7F

        # Per-step trig conditions
        cond_map = desc.get("trig_conditions", {})
        for step_str, cond_val in cond_map.items():
            step = int(step_str) - 1
            if 0 <= step < NUM_STEPS:
                if isinstance(cond_val, str):
                    cond_val = TRIG_CONDITIONS.get(cond_val.lower(), 0)
                buf[track_offset + TRIG_COND_OFFSET + step] = cond_val & 0xFF

        # Micro timing (-23 to +23, shifts trig in 1/384 note increments)
        utime_map = desc.get("micro_timing", {})
        for step_str, utime_val in utime_map.items():
            step = int(step_str) - 1
            if 0 <= step < NUM_STEPS:
                # Store as unsigned: value + 24 maps -23..+23 to 1..47, 0xFF = no lock
                clamped = max(-23, min(23, int(utime_val)))
                buf[track_offset + TRIG_UTIME_OFFSET + step] = (clamped + 24) & 0xFF

        # Sound slot locks
        sound_lock_map = desc.get("sound_locks", {})
        if sound_lock_map and track_v in TRACK_SOUND_SLOT_LOCKS:
            locks_offset = track_offset + TRACK_SOUND_SLOT_LOCKS[track_v]
            for step_str, lock_val in sound_lock_map.items():
                step = int(step_str) - 1
                if 0 <= step < NUM_STEPS:
                    buf[locks_offset + step] = lock_val & 0xFF

        # Sample locks (parameter locks for sample slot)
        sample_locks = desc.get("sample_locks", {})
        if sample_locks:
            param_id = SOUND_SAMPLE_PARAM_ID[sound_v]
            steps = [0xFF00] * NUM_STEPS
            for step_str, slot_val in sample_locks.items():
                step = int(step_str) - 1
                if 0 <= step < NUM_STEPS:
                    steps[step] = (slot_val & 0xFF) << 8
            plock_entries.append((param_id, track_idx, steps))

        # Parameter locks (filter, effects, ADSR, etc.)
        plocks_desc = desc.get("plocks", {})
        for param_name, step_values in plocks_desc.items():
            if param_name in PLOCK_PARAMS:
                param_id = PLOCK_PARAMS[param_name]
            elif param_name.isdigit():
                param_id = int(param_name)
            else:
                continue  # unknown parameter, skip
            steps = [0xFF00] * NUM_STEPS
            for step_str, val in step_values.items():
                step = int(step_str) - 1
                if 0 <= step < NUM_STEPS:
                    steps[step] = (val & 0xFF) << 8
            plock_entries.append((param_id, track_idx, steps))

    # Write all parameter locks
    for i, (param_id, track, steps) in enumerate(plock_entries[:NUM_PLOCKS]):
        plock_offset = plocks_offset + i * 130
        buf[plock_offset] = param_id & 0xFF
        buf[plock_offset + 1] = track & 0xFF
        for s, val in enumerate(steps[:NUM_STEPS]):
            struct.pack_into('>H', buf, plock_offset + 2 + s * 2, val & 0xFFFF)

    # Set sample slots in kit sounds
    sounds_offset = kit_start + KIT_TRACK_SOUNDS[v]
    sound_size = SOUND_SIZEOF[sound_v]
    slot_off_in_sound = SOUND_SAMPLE_SLOT[sound_v]

    for track_idx in range(NUM_SOUNDS):
        track_num = track_idx + 1
        desc = track_descs.get(track_num, {})
        sample_slot = desc.get("sample_slot", track_idx + 1)
        sound_start = sounds_offset + track_idx * sound_size
        buf[sound_start + slot_off_in_sound] = sample_slot & 0xFF

    return bytes(buf)


def create_syx_file(description: dict, output_path: str,
                    version: int = 9) -> str:
    """Create a .syx file from a JSON pattern description.

    Returns the path to the created file.
    """
    slot = description.get("slot", 0)
    v = description.get("version", version)
    if v == 9:
        pk_binary = create_pattern_from_template(description)
    else:
        pk_binary = create_pattern_from_json(description, v)
    syx_data = wrap_sysex(pk_binary, slot_index=slot)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(syx_data)
    return str(path)


# ──────────────────────────────────────────────────────────────────────
# SysEx parser (for reading .syx files back)
# ──────────────────────────────────────────────────────────────────────

def parse_syx_file(path: str) -> list[dict]:
    """Parse a .syx file and return a list of decoded messages."""
    data = Path(path).read_bytes()
    messages = []
    i = 0
    while i < len(data):
        if data[i] == 0xF0:
            try:
                j = data.index(0xF7, i + 1) + 1
            except ValueError:
                break
            msg = data[i:j]
            parsed = parse_sysex_message(msg)
            if parsed:
                messages.append(parsed)
            i = j
        else:
            i += 1
    return messages


def parse_sysex_message(msg: bytes) -> Optional[dict]:
    """Parse a single SysEx message."""
    if len(msg) < 14:
        return None
    if msg[:4] != ELEKTRON_SYSEX_HEADER:
        return None

    device = msg[4]
    if device != DIGITAKT_DEVICE_ID:
        return {"type": "unknown_device", "device": device}

    # Inner: 00 <type> 01 01 <index> <payload...> <chk14> <len14>
    type_byte = msg[6]
    index = msg[9]

    # Payload is everything between index and the last 5 bytes (chk + len + F7)
    payload_7bit = msg[10:-5]
    raw = seven_bit_decode(payload_7bit)

    type_names = {
        0x50: "PatternKit", 0x51: "Pattern", 0x52: "Kit",
        0x53: "Sound", 0x54: "ProjectSettings",
    }
    type_name = type_names.get(type_byte, f"Unknown(0x{type_byte:02x})")

    result = {
        "type": type_name,
        "index": index,
        "raw_size": len(raw),
    }

    if type_byte == 0x50:
        result.update(parse_pattern_kit_binary(raw))

    return result


def parse_pattern_kit_binary(data: bytes) -> dict:
    """Parse a raw PatternKit binary into structured data."""
    if len(data) < 8:
        return {"error": "too short"}

    pattern_version = struct.unpack_from('>I', data, 0)[0]
    if pattern_version not in PATTERN_SIZEOF:
        return {"error": f"unknown pattern version {pattern_version}"}

    v = pattern_version
    pattern_size = PATTERN_SIZEOF[v]
    track_v = PATTERN_TO_TRACK_VERSION[v]
    track_size = TRACK_SIZEOF[track_v]
    sound_v = KIT_TO_SOUND_VERSION[v]

    result = {
        "pattern_version": v,
        "tracks": [],
        "plocks_used": 0,
        "name": "",
        "kit_index": 0,
    }

    # Parse tracks
    for t in range(NUM_TRACKS):
        track_offset = 4 + t * track_size
        trigs = []
        for step in range(NUM_STEPS):
            step_val = struct.unpack_from('>H', data, track_offset + step * 2)[0]
            if step_val & 0x0001:
                trigs.append(step + 1)  # 1-indexed
        result["tracks"].append({
            "track": t + 1,
            "trigs": trigs,
            "trig_count": len(trigs),
        })

    # Count active plocks
    plocks_offset = PATTERN_PLOCKS_INDEX[v]
    active_plocks = 0
    for p in range(NUM_PLOCKS):
        plock_offset = plocks_offset + p * 130
        param_id = data[plock_offset]
        track = data[plock_offset + 1]
        if param_id != 0 or track != 0:
            # Check if any step has a non-zero value
            has_data = False
            for step in range(NUM_STEPS):
                val = struct.unpack_from('>H', data, plock_offset + 2 + step * 2)[0]
                if val != 0:
                    has_data = True
                    break
            if has_data:
                active_plocks += 1
    result["plocks_used"] = active_plocks

    # Name
    name_offset = plocks_offset + NUM_PLOCKS * 130
    name_bytes = data[name_offset:name_offset + 16]
    result["name"] = name_bytes.rstrip(b'\x00').decode('latin-1', errors='replace')

    # Kit index
    kit_idx_offset = PATTERN_KIT_INDEX[v]
    result["kit_index"] = data[kit_idx_offset]

    # Parse Kit (follows pattern)
    kit_offset = pattern_size
    if kit_offset + 36 < len(data):
        kit_v = struct.unpack_from('>I', data, kit_offset)[0]
        kit_name = data[kit_offset + 4:kit_offset + 20].rstrip(b'\x00').decode('latin-1', errors='replace')
        result["kit_version"] = kit_v
        result["kit_name"] = kit_name

        # Parse sounds
        sounds_offset = kit_offset + KIT_TRACK_SOUNDS[kit_v]
        s_v = KIT_TO_SOUND_VERSION.get(kit_v, 0)
        s_size = SOUND_SIZEOF[s_v]
        sounds = []
        for i in range(NUM_SOUNDS):
            so = sounds_offset + i * s_size
            if so + s_size <= len(data):
                slot_off = SOUND_SAMPLE_SLOT[s_v]
                sample_slot = data[so + slot_off]
                snd_name = data[so + 12:so + 28].rstrip(b'\x00').decode('latin-1', errors='replace')
                sounds.append({"sound": i + 1, "name": snd_name, "sample_slot": sample_slot})
        result["sounds"] = sounds

    return result


# ──────────────────────────────────────────────────────────────────────
# .dtprj parser (Elektron Transfer format)
# ──────────────────────────────────────────────────────────────────────

def parse_dtprj_file(path: str) -> dict:
    """Parse a .dtprj project file and return structured information.

    The .dtprj is a ZIP archive containing:
    - manifest.json: project metadata
    - Samples/: WAV files
    - <project name>: binary payload (Elektron internal format)
    """
    import zipfile

    path = Path(path)
    result = {"file": str(path), "format": "dtprj"}

    with zipfile.ZipFile(path) as zf:
        # Read manifest
        manifest = json.loads(zf.read("manifest.json"))
        result["manifest"] = manifest
        result["firmware"] = manifest.get("FirmwareVersion", "unknown")
        result["product_type"] = manifest.get("ProductType", [])

        # List samples
        samples = []
        for s in manifest.get("Samples", []):
            samples.append({
                "filename": s["FileName"],
                "size": s["FileSize"],
                "hash": s["Hash"],
            })
        result["samples"] = samples

        # Read binary payload
        payload_name = manifest.get("Payload", "")
        if payload_name:
            payload = zf.read(payload_name)
            result["payload_size"] = len(payload)
            result["payload_name"] = payload_name
            # Note: The internal binary format is Elektron's proprietary
            # project format, distinct from SysEx. Full parsing would
            # require understanding the complete project container format.

    return result


# ──────────────────────────────────────────────────────────────────────
# Verification
# ──────────────────────────────────────────────────────────────────────

def verify_syx(path: str) -> dict:
    """Verify a .syx file by parsing it and checking structure."""
    messages = parse_syx_file(path)
    return {
        "file": path,
        "message_count": len(messages),
        "messages": messages,
    }


# ──────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python pattern_builder.py create <json_file> <output.syx>")
        print("  python pattern_builder.py verify <file.syx>")
        print("  python pattern_builder.py parse-dtprj <file.dtprj>")
        print("  python pattern_builder.py demo <output.syx>")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "demo":
        output = sys.argv[2] if len(sys.argv) > 2 else "demo_pattern.syx"
        desc = {
            "name": "DEMO PATTERN",
            "version": 9,
            "slot": 0,
            "tracks": [
                {"track": 1, "trigs": [1, 5, 9, 13], "sample_slot": 1},
                {"track": 2, "trigs": [5, 13], "sample_slot": 2},
                {"track": 3, "trigs": list(range(1, 17)), "sample_slot": 3},
                {"track": 4, "trigs": [3, 7, 11, 15], "sample_slot": 4},
            ],
        }
        path = create_syx_file(desc, output)
        print(f"Created demo pattern: {path}")

        # Verify
        info = verify_syx(path)
        print(f"Verification: {info['message_count']} message(s)")
        for msg in info["messages"]:
            print(f"  Type: {msg['type']}, Index: {msg['index']}, Raw: {msg['raw_size']} bytes")
            if "tracks" in msg:
                for t in msg["tracks"]:
                    if t["trig_count"] > 0:
                        print(f"    Track {t['track']}: {t['trig_count']} trigs at steps {t['trigs']}")

    elif cmd == "create":
        if len(sys.argv) < 4:
            print("Usage: python pattern_builder.py create <json_file> <output.syx>")
            sys.exit(1)
        desc = json.loads(Path(sys.argv[2]).read_text())
        path = create_syx_file(desc, sys.argv[3])
        print(f"Created: {path}")

    elif cmd == "verify":
        info = verify_syx(sys.argv[2])
        print(json.dumps(info, indent=2))

    elif cmd == "parse-dtprj":
        info = parse_dtprj_file(sys.argv[2])
        print(json.dumps(info, indent=2))

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
