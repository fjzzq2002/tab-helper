"""Guitar model: tuning, capo, pitch-to-(string, fret) mapping, position validation."""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# Standard tuning MIDI pitches: E2 A2 D3 G3 B3 E4
STANDARD_TUNING = (40, 45, 50, 55, 59, 64)

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def parse_note(s: str) -> int:
    """Parse a note name like 'E2' or 'C#4' to MIDI pitch."""
    s = s.strip()
    if s[1] == '#' or s[1] == 'b':
        name = s[:2]
        octave = int(s[2:])
    else:
        name = s[:1]
        octave = int(s[1:])
    if 'b' in name:
        # Convert flat to sharp equivalent
        idx = NOTE_NAMES.index(name[0])
        idx = (idx - 1) % 12
        name = NOTE_NAMES[idx]
    pitch = NOTE_NAMES.index(name) + (octave + 1) * 12
    return pitch


def pitch_to_name(pitch: int) -> str:
    """Convert MIDI pitch to note name like 'E2'."""
    return f"{NOTE_NAMES[pitch % 12]}{pitch // 12 - 1}"


@dataclass(frozen=True)
class StringFret:
    """A playable (string, fret) pair."""
    string: int      # 0-indexed, 0 = lowest/thickest
    fret: int        # absolute fret number on neck
    is_open: bool    # True if this is an open string (fret == capo)


@dataclass(frozen=True)
class GuitarConfig:
    tuning: Tuple[int, ...] = STANDARD_TUNING
    capo: int = 0
    max_fret: int = 24
    window: int = 5       # hand position covers window frets
    max_span: int = 4     # max distance between simultaneous fretted notes

    @property
    def num_strings(self) -> int:
        return len(self.tuning)

    def open_pitch(self, string: int) -> int:
        """Pitch of open string (with capo)."""
        return self.tuning[string] + self.capo


class Guitar:
    """Guitar model for pitch-to-fret computations."""

    def __init__(self, config: GuitarConfig = GuitarConfig()):
        self.config = config

    @property
    def num_strings(self) -> int:
        return self.config.num_strings

    def pitch_options(self, pitch: int) -> List[StringFret]:
        """Return all (string, fret) pairs that produce the given MIDI pitch."""
        results = []
        for s in range(self.config.num_strings):
            fret = pitch - self.config.tuning[s]
            if fret < self.config.capo or fret > self.config.max_fret:
                continue
            is_open = (fret == self.config.capo)
            results.append(StringFret(string=s, fret=fret, is_open=is_open))
        return results

    def string_pitch(self, string: int, fret: int) -> int:
        """Pitch produced by (string, fret)."""
        return self.config.tuning[string] + fret

    def validate_span(self, frets: List[int]) -> bool:
        """Check that a set of absolute frets fits within max_span."""
        if not frets:
            return True
        return max(frets) - min(frets) <= self.config.max_span

    def valid_base_positions(self, frets: List[int]) -> List[int]:
        """Return all valid base positions that cover all given frets.

        Each fret must be in [base, base + window - 1].
        Base must be >= capo + 1.
        """
        if not frets:
            return [0]  # no position needed (all open)
        min_f = min(frets)
        max_f = max(frets)
        if max_f - min_f >= self.config.window:
            return []  # can't fit in any single window
        lo = max(self.config.capo + 1, max_f - self.config.window + 1)
        hi = min_f
        if lo > hi:
            return []
        return list(range(lo, hi + 1))

    def string_label(self, string: int) -> str:
        """Human-readable string label (e.g., 'E' for low E)."""
        return NOTE_NAMES[self.config.tuning[string] % 12]

    def string_labels(self) -> List[str]:
        """Labels for all strings, thinnest first (for tab display)."""
        return [self.string_label(s) for s in reversed(range(self.num_strings))]
