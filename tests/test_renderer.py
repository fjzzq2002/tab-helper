import pytest
from tab_helper.guitar import Guitar, GuitarConfig
from tab_helper.midi_parser import Note, TempoMap
from tab_helper.solver import Assignment
from tab_helper.renderer import build_tab_grid, render_html, _quantize_tick, _build_measure_events, _render_row_svg


class TestQuantize:
    def test_on_grid(self):
        assert _quantize_tick(0, 480, 16) == 0
        assert _quantize_tick(480, 480, 16) == 16
        assert _quantize_tick(960, 480, 16) == 32

    def test_round_nearest(self):
        assert _quantize_tick(15, 480, 16) in (0, 1)
        assert _quantize_tick(29, 480, 16) == 1
        assert _quantize_tick(31, 480, 16) == 1


class TestBuildMeasureEvents:
    def test_single_note(self):
        assignments = [Assignment(note_id=0, pitch=40, string=0, fret=0,
                                  start_tick=0, end_tick=480)]
        result = _build_measure_events(assignments, 480, 4, 6)
        assert 0 in result
        assert len(result[0]) == 1  # one time column
        assert result[0][0][1] == [(5, '0')]  # display row 5, fret '0'

    def test_chord(self):
        assignments = [
            Assignment(note_id=0, pitch=40, string=0, fret=0, start_tick=0, end_tick=480),
            Assignment(note_id=1, pitch=45, string=1, fret=0, start_tick=0, end_tick=480),
        ]
        result = _build_measure_events(assignments, 480, 4, 6)
        assert len(result[0]) == 1  # same time -> one column
        assert len(result[0][0][1]) == 2  # two notes in the column

    def test_two_measures(self):
        assignments = [
            Assignment(note_id=0, pitch=40, string=0, fret=0,
                       start_tick=0, end_tick=480),
            Assignment(note_id=1, pitch=45, string=1, fret=0,
                       start_tick=1920, end_tick=2400),  # beat 4 = start of measure 2
        ]
        result = _build_measure_events(assignments, 480, 4, 6)
        assert 0 in result
        assert 1 in result


class TestBuildTabGrid:
    def setup_method(self):
        self.guitar = Guitar()

    def test_single_note(self):
        assignments = [Assignment(note_id=0, pitch=40, string=0, fret=0,
                                  start_tick=0, end_tick=480)]
        grid, num_cols, cols_per_measure = build_tab_grid(
            assignments, self.guitar, ticks_per_beat=480,
            quantize_div=16, beats_per_measure=4)
        assert num_cols == 64
        assert grid[5][0] == '0'

    def test_empty(self):
        grid, num_cols, _ = build_tab_grid([], self.guitar, 480)
        assert num_cols == 0


class TestRenderRowSvg:
    def test_empty_measure(self):
        labels = ['E', 'B', 'G', 'D', 'A', 'E']
        svg = _render_row_svg([(1, [])], labels, 6, 4)
        assert '<svg' in svg
        assert '</svg>' in svg
        # 6 string lines + left barline + 1 right barline
        assert svg.count('<line') == 6 + 2

    def test_single_note(self):
        columns = [(0.0, [(5, '0')])]
        labels = ['E', 'B', 'G', 'D', 'A', 'E']
        svg = _render_row_svg([(1, columns)], labels, 6, 4)
        assert '>0<' in svg
        assert '<rect' in svg

    def test_two_measures_continuous(self):
        cols1 = [(0.0, [(5, '0')])]
        cols2 = [(2.0, [(4, '2')])]
        labels = ['E', 'B', 'G', 'D', 'A', 'E']
        svg = _render_row_svg([(1, cols1), (2, cols2)], labels, 6, 4)
        assert '>0<' in svg
        assert '>2<' in svg
        # Labels appear only once (6 label texts)
        label_count = sum(1 for l in labels if f'>{l}<' in svg)
        assert label_count == 6


class TestRenderHtml:
    def test_basic_output(self):
        guitar = Guitar()
        tempo_map = TempoMap(ticks_per_beat=480, tempos=[(0, 500000)])
        notes = [Note(pitch=40, start_tick=0, end_tick=480, velocity=80, note_id=0)]
        assignments = [Assignment(note_id=0, pitch=40, string=0, fret=0,
                                  start_tick=0, end_tick=480)]
        html = render_html(assignments, notes, guitar, tempo_map, track_name="Test")
        assert "<!DOCTYPE html>" in html
        assert "Test" in html
        assert "E2" in html
        # JS-rendered: check embedded JSON data and renderer
        assert "tab-container" in html
        assert '"measures"' in html
        assert "createElementNS" in html

    def test_with_capo(self):
        guitar = Guitar(GuitarConfig(capo=2))
        tempo_map = TempoMap(ticks_per_beat=480, tempos=[(0, 500000)])
        notes = [Note(pitch=42, start_tick=0, end_tick=480, velocity=80, note_id=0)]
        assignments = [Assignment(note_id=0, pitch=42, string=0, fret=2,
                                  start_tick=0, end_tick=480)]
        html = render_html(assignments, notes, guitar, tempo_map)
        assert "capo 2" in html
