import pytest
from tab_helper.guitar import (
    Guitar, GuitarConfig, StringFret, STANDARD_TUNING,
    parse_note, pitch_to_name,
)


class TestParseNote:
    def test_e2(self):
        assert parse_note("E2") == 40

    def test_a2(self):
        assert parse_note("A2") == 45

    def test_c_sharp_4(self):
        assert parse_note("C#4") == 61

    def test_middle_c(self):
        assert parse_note("C4") == 60

    def test_roundtrip(self):
        for p in range(36, 85):
            assert parse_note(pitch_to_name(p)) == p


class TestGuitarPitchOptions:
    def setup_method(self):
        self.guitar = Guitar()

    def test_open_low_e(self):
        # MIDI 40 = E2 = open 6th string
        opts = self.guitar.pitch_options(40)
        assert any(o.string == 0 and o.fret == 0 and o.is_open for o in opts)

    def test_open_high_e(self):
        # MIDI 64 = E4 = open 1st string
        opts = self.guitar.pitch_options(64)
        assert any(o.string == 5 and o.fret == 0 and o.is_open for o in opts)

    def test_fret_5_low_e(self):
        # MIDI 45 = A2 = fret 5 on low E, or open A string
        opts = self.guitar.pitch_options(45)
        assert any(o.string == 0 and o.fret == 5 and not o.is_open for o in opts)
        assert any(o.string == 1 and o.fret == 0 and o.is_open for o in opts)

    def test_unplayable_too_low(self):
        # MIDI 39 = D#2, below lowest string
        opts = self.guitar.pitch_options(39)
        assert opts == []

    def test_unplayable_too_high(self):
        # MIDI 89 = F6, above max fret on high E (64 + 24 = 88)
        opts = self.guitar.pitch_options(89)
        assert opts == []

    def test_multiple_strings(self):
        # MIDI 60 = C4, playable on multiple strings
        opts = self.guitar.pitch_options(60)
        strings = {o.string for o in opts}
        assert len(strings) >= 2


class TestGuitarWithCapo:
    def setup_method(self):
        self.guitar = Guitar(GuitarConfig(capo=1))

    def test_open_string_shifted(self):
        assert self.guitar.config.open_pitch(0) == 41  # F2

    def test_open_is_capo_fret(self):
        # MIDI 41 = F2 = open 6th string with capo 1
        opts = self.guitar.pitch_options(41)
        assert any(o.string == 0 and o.fret == 1 and o.is_open for o in opts)

    def test_below_capo_not_playable(self):
        # MIDI 40 = E2, below capo on string 0
        opts = self.guitar.pitch_options(40)
        # Should not include string 0 at fret 0 (below capo)
        assert not any(o.string == 0 and o.fret == 0 for o in opts)


class TestValidateSpan:
    def setup_method(self):
        self.guitar = Guitar(GuitarConfig(max_span=3))

    def test_empty(self):
        assert self.guitar.validate_span([])

    def test_single(self):
        assert self.guitar.validate_span([5])

    def test_within_span(self):
        assert self.guitar.validate_span([5, 7, 8])

    def test_exceeds_span(self):
        assert not self.guitar.validate_span([5, 9])

    def test_exact_span(self):
        assert self.guitar.validate_span([5, 8])


class TestValidBasePositions:
    def setup_method(self):
        self.guitar = Guitar(GuitarConfig(window=5, capo=0))

    def test_no_frets(self):
        assert self.guitar.valid_base_positions([]) == [0]

    def test_single_fret(self):
        bases = self.guitar.valid_base_positions([7])
        assert 7 in bases
        assert all(b >= 1 for b in bases)  # above capo
        assert all(7 - b < 5 for b in bases)  # within window

    def test_wide_spread(self):
        # Frets 3 and 8 span 5, which equals window — just barely fits
        bases = self.guitar.valid_base_positions([3, 8])
        # Need base where 3 >= base and 8 <= base+4
        # base <= 3 and base >= 4 -> impossible
        assert bases == []

    def test_with_capo(self):
        guitar = Guitar(GuitarConfig(window=5, capo=2))
        bases = guitar.valid_base_positions([5])
        assert all(b >= 3 for b in bases)  # above capo+1
