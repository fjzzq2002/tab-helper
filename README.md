# tab-helper

MIDI-to-guitar-tab converter. Reads MIDI tracks and produces optimized HTML guitar tablature using dynamic programming to maximize note ringing time while respecting physical hand constraints.

Works best for **quantized strumming patterns** (e.g., from DAW guitar VSTs like Ample Guitar).

> **Disclaimer:** This project is 100% vibe-coded. No code has been manually reviewed.

## Usage

```bash
pip install mido

python midi_to_tab.py input.mid --track 1 --capo 1 --beats 8 --hand-pos 10 -o tab.html
```

Open the output HTML in a browser. The tab is fully responsive — rows reflow on window resize.

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `--track N` | Track index (repeatable for multiple tracks) | required |
| `--capo N` | Capo fret | 0 |
| `--tuning` | Open string pitches, e.g. `E2,A2,D3,G3,B3,E4` | standard |
| `--hand-pos` | `fixed` (auto-pick locked position), or a fret number (e.g. `10`) | free movement |
| `--max-span N` | Max fret span for simultaneous notes | 4 |
| `--window N` | Hand position window in frets | 5 |
| `--max-fret N` | Highest fret | 24 |
| `--beats N` | Beats per measure | 4 |
| `--quantize N` | Subdivisions per beat | 16 |
| `--overlap-ms N` | Overlap threshold for same-pitch note merging (ms) | 50 |
| `-o FILE` | Output HTML path | `<input>.html` |

## Hand position modes

- **Free** (default): hand moves freely up and down the neck
- **Fixed** (`--hand-pos fixed`): solver auto-picks the best position and locks to it
- **Locked** (`--hand-pos 10`): locked to a specific fret (frets 10–14 with default window=5)

Note: fret numbers are absolute. With a capo, a VST's "position 9" typically means absolute fret 10 (capo + 9).

## Example

```bash
python midi_to_tab.py example.mid --track 1 --capo 1 --beats 8 --hand-pos 10 -o example-tab.html
```

See `example.mid` and `example-tab.html` in this repo.

## How it works

1. **MIDI parsing** — extracts notes from the selected track, builds a tempo map, handles overlapping same-pitch notes (merge or trim)
2. **DP solver** — scanline over note-on/note-off events with memoized state `(base_pos, s0..s5)`. Minimizes `(ringing_time_lost, cumulative_hand_span)` as a lexicographic tuple — ringing time is prioritized, hand span breaks ties
3. **SVG renderer** — produces responsive HTML with continuous SVG staff lines, client-side JavaScript reflows rows on resize

## Tests

```bash
pip install pytest
python -m pytest tests/ -v
```
