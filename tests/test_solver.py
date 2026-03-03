import pytest
from tab_helper.guitar import Guitar, GuitarConfig
from tab_helper.midi_parser import Note
from tab_helper.solver import (
    solve, _build_events, _state_pitch, _apply_note_off,
    NONE, OPEN, Assignment,
)


def make_note(pitch, start, end, note_id=0):
    return Note(pitch=pitch, start_tick=start, end_tick=end, velocity=80, note_id=note_id)


class TestBuildEvents:
    def test_single_note(self):
        notes = [make_note(60, 0, 100)]
        events = _build_events(notes)
        assert len(events) == 2
        assert events[0].is_on and events[0].tick == 0
        assert not events[1].is_on and events[1].tick == 100

    def test_off_before_on_at_same_tick(self):
        notes = [make_note(60, 0, 100, 0), make_note(64, 100, 200, 1)]
        events = _build_events(notes)
        # At tick 100: note_off for 60 should come before note_on for 64
        at_100 = [e for e in events if e.tick == 100]
        assert len(at_100) == 2
        assert not at_100[0].is_on  # off first
        assert at_100[1].is_on     # on second


class TestStatePitch:
    def setup_method(self):
        self.guitar = Guitar()  # standard tuning, no capo

    def test_none(self):
        state = (0, NONE, NONE, NONE, NONE, NONE, NONE)
        assert _state_pitch(state, 0, self.guitar) is None

    def test_open(self):
        state = (0, OPEN, NONE, NONE, NONE, NONE, NONE)
        assert _state_pitch(state, 0, self.guitar) == 40  # E2

    def test_fretted(self):
        # base_pos=5, string 0 has rel=1 -> fret=5+0=5 -> E2+5 = A2 = 45
        state = (5, 1, NONE, NONE, NONE, NONE, NONE)
        assert _state_pitch(state, 0, self.guitar) == 45


class TestApplyNoteOff:
    def setup_method(self):
        self.guitar = Guitar()

    def test_free_string(self):
        state = (5, 1, NONE, NONE, NONE, NONE, NONE)
        # Note off for A2 (45) which is on string 0
        new = _apply_note_off(state, 45, self.guitar)
        assert new[1] == NONE  # string 0 freed
        assert new[0] == 0     # no more fretted notes, base_pos reset

    def test_pitch_not_found(self):
        state = (5, 1, NONE, NONE, NONE, NONE, NONE)
        # Note off for a pitch not on any string
        new = _apply_note_off(state, 60, self.guitar)
        assert new == state  # unchanged


class TestSolveSingleNote:
    def test_single_open_string(self):
        guitar = Guitar()
        notes = [make_note(40, 0, 100)]  # E2 = open low E
        result = solve(notes, guitar)
        assert len(result) == 1
        assert result[0].string == 0
        assert result[0].fret == 0

    def test_single_fretted(self):
        guitar = Guitar()
        notes = [make_note(43, 0, 100)]  # G2 = fret 3 on low E
        result = solve(notes, guitar)
        assert len(result) == 1
        assert result[0].pitch == 43


class TestSolveChordOnDifferentStrings:
    def test_two_notes_different_strings(self):
        """Two notes that can each go on multiple strings should end up on different strings."""
        guitar = Guitar()
        # E2 (40) and A2 (45) - classic open E and A strings
        notes = [
            make_note(40, 0, 200, 0),  # E2
            make_note(45, 0, 200, 1),  # A2
        ]
        result = solve(notes, guitar)
        assert len(result) == 2
        strings = {r.string for r in result}
        assert len(strings) == 2  # different strings

    def test_arpeggiated_chord_rings_together(self):
        """Arpeggiated notes that overlap should land on different strings."""
        guitar = Guitar()
        # Arpeggiated Am chord: A2(45), E3(52), A3(57), C4(60)
        notes = [
            make_note(45, 0, 400, 0),    # A2 - starts first, rings through
            make_note(52, 100, 400, 1),   # E3
            make_note(57, 200, 400, 2),   # A3
            make_note(60, 300, 400, 3),   # C4
        ]
        result = solve(notes, guitar)
        assert len(result) == 4
        strings = {r.string for r in result}
        assert len(strings) == 4  # all on different strings


class TestSolvePreferRinging:
    def test_avoids_cutting_when_possible(self):
        """If a note can go on a free string, it should prefer that over cutting."""
        guitar = Guitar()
        # Note A on string 0, then note B can go on string 0 or 1
        # A = E2 (40), ringing until tick 200
        # B = A2 (45), starts at tick 100, can go on string 0 (fret 5) or string 1 (open)
        notes = [
            make_note(40, 0, 200, 0),    # E2 open
            make_note(45, 100, 300, 1),   # A2 - should go on string 1, not cut E2
        ]
        result = solve(notes, guitar)
        assert len(result) == 2
        # E2 should be on string 0, A2 on string 1
        e2 = [r for r in result if r.pitch == 40][0]
        a2 = [r for r in result if r.pitch == 45][0]
        assert e2.string == 0
        assert a2.string == 1


class TestSolveWithCapo:
    def test_capo_open_strings(self):
        """With capo on fret 1, open strings are shifted up by 1."""
        guitar = Guitar(GuitarConfig(capo=1))
        # F2 (41) = open low E with capo 1
        notes = [make_note(41, 0, 100)]
        result = solve(notes, guitar)
        assert len(result) == 1
        assert result[0].fret == 1  # capo fret
        assert result[0].string == 0


class TestSolvePositionConstraint:
    def test_notes_within_position(self):
        """Notes within a hand position should all be assigned."""
        guitar = Guitar(GuitarConfig(max_span=4, window=5))
        # Frets 5,6,7 on different strings — all within position 5
        notes = [
            make_note(45, 0, 200, 0),    # A2 = fret 5 on E (or open A)
            make_note(51, 100, 200, 1),   # D#3 = fret 6 on A
            make_note(57, 150, 200, 2),   # A3 = fret 7 on D (or fret 2 on G)
        ]
        result = solve(notes, guitar)
        assert len(result) == 3
        strings = {r.string for r in result}
        assert len(strings) == 3


class TestSolveSpanConstraint:
    def test_respects_max_span(self):
        """All simultaneously ringing fretted notes should respect max_span."""
        guitar = Guitar(GuitarConfig(max_span=3, window=5))
        # Create notes that would span > 3 frets if on the "wrong" strings
        # but can fit within span on the right strings
        notes = [
            make_note(45, 0, 200, 0),    # A2 = open A string (best: open)
            make_note(50, 0, 200, 1),    # D3 = open D string (best: open)
            make_note(55, 0, 200, 2),    # G3 = open G string (best: open)
        ]
        result = solve(notes, guitar)
        assert len(result) == 3
        # All should be assigned to open strings (no fret span issue)
        fretted = [r for r in result if r.fret > 0]
        if fretted:
            frets = [r.fret for r in fretted]
            assert max(frets) - min(frets) <= 3


class TestSolveRealWorldChord:
    def test_d_major_arpeggio(self):
        """D major arpeggio: D3(50), A3(57), D4(62), F#4(66)"""
        guitar = Guitar(GuitarConfig(max_span=3))
        notes = [
            make_note(50, 0, 400, 0),    # D3 = open D
            make_note(57, 100, 400, 1),   # A3 = fret 2 on G (or fret 7 on D)
            make_note(62, 200, 400, 2),   # D4 = fret 3 on B
            make_note(66, 300, 400, 3),   # F#4 = fret 2 on E4
        ]
        result = solve(notes, guitar)
        assert len(result) == 4
        strings = {r.string for r in result}
        assert len(strings) == 4  # all different strings
        # Check all fretted notes respect span
        fretted = [r for r in result if r.fret > 0]
        if len(fretted) >= 2:
            frets = [r.fret for r in fretted]
            assert max(frets) - min(frets) <= 3


class TestSolveHandPos:
    def test_fixed_auto_stays_in_position(self):
        """With hand_pos=0 (auto-fixed), all fretted notes should share a position."""
        guitar = Guitar(GuitarConfig(window=5))
        # Sequence of notes that could be played in different positions
        notes = [
            make_note(45, 0, 200, 0),    # A2 = open A or fret 5 on E
            make_note(50, 100, 200, 1),   # D3 = open D or fret 5 on A
            make_note(55, 150, 200, 2),   # G3 = open G or fret 5 on D
        ]
        result = solve(notes, guitar, hand_pos=0)
        assert len(result) == 3
        # All fretted notes must be within one position window
        fretted = [r for r in result if r.fret > 0]
        if len(fretted) >= 2:
            frets = [r.fret for r in fretted]
            assert max(frets) - min(frets) < guitar.config.window

    def test_locked_to_fret(self):
        """With hand_pos=7, only frets 7-11 (and open strings) should be used."""
        guitar = Guitar(GuitarConfig(window=5))
        # E3 (52) = fret 7 on A string
        notes = [make_note(52, 0, 200, 0)]
        result = solve(notes, guitar, hand_pos=7)
        assert len(result) == 1
        assert result[0].fret == 7 or result[0].fret == 0  # fret 7 or open

    def test_locked_rejects_out_of_range(self):
        """Notes that can't be played in the locked position are dropped."""
        guitar = Guitar(GuitarConfig(window=5))
        # Lock to position 10. F2 (41) = fret 1 on E — outside [10,14],
        # no open string option either, so it can't be assigned.
        notes = [make_note(41, 0, 200, 0)]
        result = solve(notes, guitar, hand_pos=10)
        assert len(result) == 0  # unplayable in this position

    def test_locked_open_string_always_works(self):
        """Open strings are always available regardless of locked position."""
        guitar = Guitar(GuitarConfig(window=5))
        # Lock to position 10. E2 (40) = open low E, always playable.
        notes = [make_note(40, 0, 200, 0)]
        result = solve(notes, guitar, hand_pos=10)
        assert len(result) == 1
        assert result[0].fret == 0


class TestSolveEmpty:
    def test_empty_notes(self):
        guitar = Guitar()
        result = solve([], guitar)
        assert result == []
