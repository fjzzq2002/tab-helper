import pytest
from tab_helper.midi_parser import Note, TempoMap, fix_overlaps


class TestTempoMap:
    def test_simple_conversion(self):
        # 480 ticks/beat, 500000 us/beat (120 BPM)
        # 1 beat = 0.5 seconds = 480 ticks
        tm = TempoMap(ticks_per_beat=480, tempos=[(0, 500000)])
        assert tm.tick_to_seconds(0) == 0.0
        assert abs(tm.tick_to_seconds(480) - 0.5) < 1e-9
        assert abs(tm.tick_to_seconds(960) - 1.0) < 1e-9

    def test_160bpm(self):
        # 480 ticks/beat, 375000 us/beat (160 BPM)
        tm = TempoMap(ticks_per_beat=480, tempos=[(0, 375000)])
        assert abs(tm.tick_to_seconds(480) - 0.375) < 1e-9

    def test_tempo_change(self):
        # Start at 120 BPM, change to 60 BPM at tick 480
        tm = TempoMap(ticks_per_beat=480, tempos=[(0, 500000), (480, 1000000)])
        # First 480 ticks at 120 BPM = 0.5s
        assert abs(tm.tick_to_seconds(480) - 0.5) < 1e-9
        # Next 480 ticks at 60 BPM = 1.0s
        assert abs(tm.tick_to_seconds(960) - 1.5) < 1e-9

    def test_ticks_for_ms(self):
        tm = TempoMap(ticks_per_beat=480, tempos=[(0, 375000)])
        # At 160 BPM: 1 beat = 0.375s = 375ms = 480 ticks
        # 50ms = 50/375 * 480 = 64 ticks
        assert abs(tm.ticks_for_ms(50.0) - 64.0) < 1.0


class TestFixOverlaps:
    def _make_notes(self, specs):
        """Helper: specs = [(pitch, start, end), ...]"""
        return [Note(pitch=p, start_tick=s, end_tick=e, velocity=80, note_id=i)
                for i, (p, s, e) in enumerate(specs)]

    def test_no_overlap(self):
        notes = self._make_notes([(60, 0, 100), (60, 200, 300)])
        result = fix_overlaps(notes, threshold_ticks=50)
        assert len(result) == 2
        assert result[0].end_tick == 100
        assert result[1].start_tick == 200

    def test_large_overlap_merges(self):
        # Overlap = 80 ticks, threshold = 50 -> merge
        notes = self._make_notes([(60, 0, 100), (60, 20, 150)])
        result = fix_overlaps(notes, threshold_ticks=50)
        assert len(result) == 1
        assert result[0].start_tick == 0
        assert result[0].end_tick == 150

    def test_small_overlap_trims_to_midpoint(self):
        # Overlap = 20 ticks, threshold = 50 -> trim
        # note1 ends at 100, note2 starts at 80 -> overlap = 20
        # midpoint = (100 + 80) // 2 = 90
        notes = self._make_notes([(60, 0, 100), (60, 80, 200)])
        result = fix_overlaps(notes, threshold_ticks=50)
        assert len(result) == 2
        assert result[0].end_tick == 90
        assert result[1].start_tick == 90

    def test_different_pitches_independent(self):
        # Different pitches don't affect each other
        notes = self._make_notes([(60, 0, 100), (64, 50, 150)])
        result = fix_overlaps(notes, threshold_ticks=50)
        assert len(result) == 2

    def test_three_notes_chain_merge(self):
        # Three overlapping notes: A(0-100), B(30-130), C(60-160)
        # A+B overlap=70, B+C overlap=70 -> merge all
        notes = self._make_notes([(60, 0, 100), (60, 30, 130), (60, 60, 160)])
        result = fix_overlaps(notes, threshold_ticks=50)
        assert len(result) == 1
        assert result[0].start_tick == 0
        assert result[0].end_tick == 160

    def test_ids_reassigned(self):
        notes = self._make_notes([(60, 0, 100), (64, 50, 150), (67, 80, 200)])
        result = fix_overlaps(notes, threshold_ticks=50)
        ids = [n.note_id for n in result]
        assert ids == [0, 1, 2]


class TestParseMidiTrack:
    def test_real_file(self):
        """Smoke test on the actual MIDI file."""
        import os
        midi_path = os.path.join(os.path.dirname(__file__), '..', 'the-stars.mid')
        if not os.path.exists(midi_path):
            pytest.skip("MIDI file not available")

        from tab_helper.midi_parser import parse_midi_track
        notes, tempo_map = parse_midi_track(midi_path, track_idx=11)
        assert len(notes) > 0
        assert tempo_map.ticks_per_beat == 480
        # All notes should have positive duration
        for n in notes:
            assert n.end_tick > n.start_tick, f"Note {n.note_id} has non-positive duration"
        # Check no same-pitch overlaps remain
        by_pitch = {}
        for n in notes:
            by_pitch.setdefault(n.pitch, []).append(n)
        for pitch, group in by_pitch.items():
            group.sort(key=lambda n: n.start_tick)
            for i in range(len(group) - 1):
                assert group[i].end_tick <= group[i + 1].start_tick, \
                    f"Overlap remains for pitch {pitch}: {group[i]} and {group[i+1]}"
