# Plan: Digitakt II Support

## Background

The project was built for the original Digitakt (DT1). A user attempted to run
`calibrate.py` against a Digitakt II (DT2) by manually patching the device byte
constant in `pattern_builder.py`. The SysEx dump was received successfully
(127,577 bytes), confirming the MIDI connection works, but the script crashed
with `Error: 4294967295`. The root cause is that `pattern_builder.py` only knows
DT1 binary structure offsets and sizes. When it reads the DT2 payload, it
encounters a version number it does not recognise and crashes with a `KeyError`.

The binary format for DT2 is thoroughly documented in the open-source
[elk-herd](https://github.com/mzero/elk-herd) project. All the DT2 struct sizes
and offsets needed are present in `src/Elektron/Digitakt/CppStructs.elm`.

---

## Approach

### Phase 1 — Write DT1 unit tests

Before changing any production code, write a test suite that characterises and
locks down the existing DT1 behaviour. This follows the "legacy code change
algorithm": tests come first, then the refactor happens under their safety net.

The tests will live in a new file `tests/test_pattern_builder.py` and will cover:

- **7-bit codec** — `seven_bit_encode` / `seven_bit_decode` round-trips and edge cases
- **SysEx framing** — `wrap_sysex`: correct header, device byte, checksum, 7-bit payload
- **Struct builders** — `build_sound`, `build_kit`, `build_track`, `build_pattern`, `build_pattern_kit`: verify output sizes match the version tables, and that key fields land at the correct offsets
- **High-level creation** — `create_pattern_from_json` and `create_pattern_from_template`: verify trig flags, velocity, and p-lock entries appear at the right byte positions for known inputs
- **Round-trip parsing** — build a pattern, parse it back with `parse_pattern_kit_binary`, assert the recovered fields match the inputs
- **Golden file** — parse the existing `output/test_pattern.syx` fixture and assert the known track layout

No production code changes in this phase. All tests must pass against the
current codebase before Phase 2 begins.

### Phase 2 — Extend to DT2

With the DT1 tests green, refactor `pattern_builder.py` and `calibrate.py` to
support both devices.

**Version tables** — The current lookup tables use a plain integer version as
the key. DT1 and DT2 reuse the same small integers (0, 3, 4…) for completely
different structure sizes, so the key must become a `(device, version)` pair.
Small helper functions will be added so call sites remain readable.

**Device detection** — `parse_sysex_message` currently hard-codes a check
against a single device byte. It will instead map `0x0A` → DT1 and `0x14` → DT2
and carry the device identity through all subsequent lookups. This matches the
mapping in elk-herd's `SysEx/SysEx.elm`.

**Struct builders** — All `build_*` functions will accept an optional `device`
parameter (defaulting to DT1 for backwards compatibility) and route through the
device-aware tables.

**Pattern generation** — `create_pattern_from_template` currently works by
cloning a real blank DT1 v9 binary captured from hardware. A DT2 equivalent
will work the same way. The blank DT2 template will be captured from the user's
device during an updated calibration run (see below) rather than embedded from
elk-herd, because this ensures the template matches the user's exact firmware
version.

**`calibrate.py`** — Will detect whether the connected device is a DT1 or DT2
from the SysEx device byte, display the correct version information for each,
and — for DT2 — save the decoded blank pattern payload as a local template file
for use by the pattern generator.

**`create_syx_file`** — Will accept a `device` field in the JSON description and
route to the correct creation path.

The DT1 code path will remain identical in behaviour. The DT1 tests from Phase 1
must still pass after Phase 2 is complete.

---

## Alternatives Considered

### Keep DT1 code paths entirely untouched

The simplest approach to avoiding DT1 regressions is to add DT2 as a completely
parallel code path — duplicate tables, separate functions — leaving every
existing line of DT1 code unchanged.

**Why not chosen:** This produces two copies of essentially the same logic that
will diverge over time. Adding a third device or a new firmware version later
requires changes in two places. It is harder for contributors to understand.
Tests are the better mechanism for regression safety.

### Tests without refactoring

Write tests first, then add DT2 support purely as new code alongside the existing
DT1 code, without restructuring the version tables.

**Why not chosen:** Same duplication problem as above. Once the tests exist and
are green, the cost of doing the clean unified refactor is low, and the benefit
(a single coherent model of the format) is high.

### Use elk-herd's `BlankDataDigitakt2.elm` as the DT2 template

elk-herd contains a 234KB Elm source file encoding a blank DT2 pattern as raw
byte arrays. This could be extracted and embedded in `pattern_builder.py` the
same way the DT1 blank is.

**Why not chosen (as primary approach):** Extracting and validating the data from
Elm source adds conversion work and the result is tied to whichever firmware
version elk-herd was last updated for. Capturing the blank from the user's own
device is simpler and guarantees firmware compatibility. The elk-herd data
remains a useful fallback if calibration is not available.

### Wait for hardware-independent testing to be possible

Sonic correctness — whether the Digitakt actually plays the pattern as intended —
cannot be tested without hardware. One could argue that without hardware tests,
the test suite is incomplete and not worth writing.

**Why not chosen:** Structural correctness (correct sizes, offsets, flags) catches
the vast majority of bugs. The history of this project (where the original MIDI
channel was hardcoded wrongly) shows that structural bugs are the common failure
mode, not subtle sonic ones. Hardware acceptance testing remains a final manual
step regardless of the test suite.

---

## Device byte reference

| Device | SysEx byte | Product ID |
|---|---|---|
| Digitakt (DT1) | `0x0A` | 12 |
| Digitakt II (DT2) | `0x14` | 42 |

Source: `elk-herd/src/Elektron/Instrument.elm` and `src/SysEx/SysEx.elm`.

---

## DT2 struct sizes (from elk-herd `CppStructs.elm`)

Shown for the two firmware versions seen in the wild. DT2 firmware 1.10+ uses
pattern version 3; firmware 1.15+ uses version 4 (same sizes as v3).

| Structure | DT1 v9 | DT2 v3/v4 |
|---|---|---|
| Pattern storage size | 25,088 | 89,088 |
| P-locks index | 14,580 | 68,100 |
| Kit index offset | 25,008 | 88,768 |
| Track storage size | 911 | 1,184 |
| Kit storage size | 2,560 | 22,528 |
| Kit track sounds offset | 36 | 60 |
| Sound storage size | 160 | 1,109 |
| Sound sample slot offset | 68 | 100 |

---

## Implementation notes

These details are not obvious from reading the plan above but are needed to
implement correctly without re-researching elk-herd.

### Starting state of the repo

`pattern_builder.py` currently has `DIGITAKT_DEVICE_ID = 0x14` as an
uncommitted local hack made to test DT2 connectivity. The original value is
`0x0A` (DT1). Phase 2 should start from the original value and introduce both
device bytes explicitly.

### DT2 track version mappings

The `PATTERN_TO_TRACK_VERSION` table maps a pattern storage version to the
track storage version used inside it. The DT2 equivalents, from
`elk-herd/src/Elektron/Digitakt/Dump.elm` (`mapPatternVersionToTracks`):

| DT2 pattern version | Track child version |
|---|---|
| 0 | 0 |
| 3 | 2 |
| 4 | 2 |

Versions 1 and 2 were never released in DT2 firmware and can be ignored.

### DT2 sound version mappings

From elk-herd `CppStructs.elm`, the sound struct sizes per DT2 version are:
v0 → 299 bytes, v2 → 341 bytes, v3 → 1109 bytes. The kit-to-sound child
version mapping for DT2 is not listed explicitly in elk-herd as a single table
— it must be inferred from `kitStorage_sizeof` and `soundStorage_sizeof` entries
paired by device+version. The safest approach is to test with the calibration
dump: the kit version is the integer at offset 0 of the kit section (immediately
after the pattern section), and the sound version is the integer at offset 4 of
each sound struct within the kit.

### Blank template mechanism

The DT1 blank pattern is stored in `pattern_builder.py` as a zlib-compressed,
base64-encoded bytearray in the constant `_V9_BLANK_TEMPLATE_B64`, loaded by
`_get_v9_blank_template()`. The template is a real pattern binary dumped from a
DT1 running firmware 1.52A (pattern version 9).

The DT2 equivalent should be captured the same way: an updated `calibrate.py`
should save the raw decoded PatternKit payload from the user's device to a local
file (e.g. `calibration/dt2_blank.bin`), which `pattern_builder.py` then reads
at runtime. Embedding it as base64 in source (as with DT1) is also fine once a
real dump is available.

### Test framework

`pytest` is not currently in `requirements.txt` (which only lists `mido` and
`python-rtmidi`). Add `pytest` to `requirements.txt` as part of Phase 1. Tests
live in `tests/test_pattern_builder.py`. No hardware or MIDI connection is
needed to run the tests.

---

## File changes summary

| File | Phase | Nature of change |
|---|---|---|
| `tests/test_pattern_builder.py` | 1 | New file |
| `pattern_builder.py` | 2 | Refactor version tables; add device param to builders and parsers |
| `calibrate.py` | 2 | Detect DT1/DT2; save DT2 blank template |
| `doc/digitakt2-support-plan.md` | — | This document |
