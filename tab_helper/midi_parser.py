"""MIDI parsing: extract notes from tracks with tempo map and overlap handling."""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import warnings


@dataclass
class Note:
    """A single MIDI note with absolute timing in ticks."""
    pitch: int          # MIDI pitch (0-127)
    start_tick: int     # absolute start tick
    end_tick: int       # absolute end tick
    velocity: int       # 0-127
    note_id: int        # unique ID


@dataclass
class TempoMap:
    """Tempo map for tick-to-seconds conversion."""
    ticks_per_beat: int
    # List of (tick, tempo_us_per_beat) sorted by tick
    tempos: List[Tuple[int, int]] = field(default_factory=lambda: [(0, 500000)])

    def tick_to_seconds(self, tick: int) -> float:
        """Convert absolute tick to seconds using the tempo map."""
        seconds = 0.0
        prev_tick = 0
        prev_tempo = self.tempos[0][1]
        for t, tempo in self.tempos:
            if t >= tick:
                break
            if t > prev_tick:
                seconds += (t - prev_tick) * prev_tempo / 1_000_000 / self.ticks_per_beat
                prev_tick = t
            prev_tempo = tempo
        seconds += (tick - prev_tick) * prev_tempo / 1_000_000 / self.ticks_per_beat
        return seconds

    def ticks_for_ms(self, ms: float) -> float:
        """Approximate number of ticks for a given number of milliseconds,
        using the initial tempo."""
        tempo_us = self.tempos[0][1]
        seconds_per_tick = tempo_us / 1_000_000 / self.ticks_per_beat
        return (ms / 1000.0) / seconds_per_tick


def build_tempo_map(midi_file) -> TempoMap:
    """Build a TempoMap from a mido MidiFile's track 0."""
    tmap = TempoMap(ticks_per_beat=midi_file.ticks_per_beat)
    tmap.tempos = []
    # Scan all tracks for tempo events (they're typically in track 0)
    abs_tick = 0
    for msg in midi_file.tracks[0]:
        abs_tick += msg.time
        if msg.type == 'set_tempo':
            tmap.tempos.append((abs_tick, msg.tempo))
    if not tmap.tempos:
        tmap.tempos = [(0, 500000)]  # default 120 BPM
    return tmap


def _extract_raw_notes(track, track_idx: int) -> List[Note]:
    """Extract raw notes from a MIDI track, pairing note_on/off events."""
    # Per-pitch stack for matching note_on to note_off
    active: dict[int, List[Tuple[int, int]]] = {}  # pitch -> [(start_tick, velocity)]
    notes = []
    abs_tick = 0
    note_id = 0

    for msg in track:
        abs_tick += msg.time
        if msg.type == 'note_on' and msg.velocity > 0:
            active.setdefault(msg.note, []).append((abs_tick, msg.velocity))
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            stack = active.get(msg.note, [])
            if stack:
                start_tick, velocity = stack.pop(0)  # FIFO matching
                notes.append(Note(
                    pitch=msg.note,
                    start_tick=start_tick,
                    end_tick=abs_tick,
                    velocity=velocity,
                    note_id=note_id,
                ))
                note_id += 1

    # Close any unclosed notes at the last event tick
    for pitch, stack in active.items():
        for start_tick, velocity in stack:
            notes.append(Note(
                pitch=pitch,
                start_tick=start_tick,
                end_tick=abs_tick,
                velocity=velocity,
                note_id=note_id,
            ))
            note_id += 1

    return notes


def fix_overlaps(notes: List[Note], threshold_ticks: float) -> List[Note]:
    """Handle overlapping same-pitch notes.

    - If overlap >= threshold_ticks: merge into one note (with warning)
    - If overlap < threshold_ticks: trim so note1.end = note2.start = midpoint
    """
    # Group by pitch
    by_pitch: dict[int, List[Note]] = {}
    for n in notes:
        by_pitch.setdefault(n.pitch, []).append(n)

    result = []
    for pitch, group in by_pitch.items():
        group.sort(key=lambda n: n.start_tick)
        merged = [group[0]]
        for n in group[1:]:
            prev = merged[-1]
            overlap = prev.end_tick - n.start_tick
            if overlap <= 0:
                # No overlap
                merged.append(n)
            elif overlap >= threshold_ticks:
                # Large overlap: merge
                warnings.warn(
                    f"Merging overlapping same-pitch notes: pitch={pitch}, "
                    f"ticks {prev.start_tick}-{prev.end_tick} and {n.start_tick}-{n.end_tick} "
                    f"(overlap={overlap} ticks)"
                )
                prev_end = max(prev.end_tick, n.end_tick)
                merged[-1] = Note(
                    pitch=prev.pitch,
                    start_tick=prev.start_tick,
                    end_tick=prev_end,
                    velocity=max(prev.velocity, n.velocity),
                    note_id=prev.note_id,
                )
            else:
                # Small overlap: trim to midpoint (repeated strum)
                mid = (prev.end_tick + n.start_tick) // 2
                merged[-1] = Note(
                    pitch=prev.pitch,
                    start_tick=prev.start_tick,
                    end_tick=mid,
                    velocity=prev.velocity,
                    note_id=prev.note_id,
                )
                merged.append(Note(
                    pitch=n.pitch,
                    start_tick=mid,
                    end_tick=n.end_tick,
                    velocity=n.velocity,
                    note_id=n.note_id,
                ))
        result.extend(merged)

    # Re-sort by start_tick and reassign IDs
    result.sort(key=lambda n: (n.start_tick, n.pitch))
    for i, n in enumerate(result):
        n.note_id = i
    return result


def parse_midi_track(
    midi_path: str,
    track_idx: int,
    overlap_threshold_ms: float = 50.0,
) -> Tuple[List[Note], TempoMap]:
    """Parse a MIDI file, extract notes from the given track.

    Returns (notes, tempo_map).
    """
    import mido
    mid = mido.MidiFile(midi_path)
    tempo_map = build_tempo_map(mid)

    if track_idx < 0 or track_idx >= len(mid.tracks):
        raise ValueError(f"Track index {track_idx} out of range (file has {len(mid.tracks)} tracks)")

    raw_notes = _extract_raw_notes(mid.tracks[track_idx], track_idx)
    threshold_ticks = tempo_map.ticks_for_ms(overlap_threshold_ms)
    notes = fix_overlaps(raw_notes, threshold_ticks)
    return notes, tempo_map
