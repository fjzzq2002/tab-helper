#!/usr/bin/env python3
"""MIDI-to-Guitar-Tab converter CLI.

Usage:
    python midi_to_tab.py input.mid --track 11 --capo 1 -o tab.html
"""

import argparse
import sys
import time

from tab_helper.guitar import Guitar, GuitarConfig, parse_note, STANDARD_TUNING
from tab_helper.midi_parser import parse_midi_track
from tab_helper.solver import solve
from tab_helper.renderer import render_html


def parse_tuning(s: str) -> tuple:
    """Parse tuning string like 'E2,A2,D3,G3,B3,E4' to MIDI pitches."""
    return tuple(parse_note(n) for n in s.split(','))


def main():
    parser = argparse.ArgumentParser(
        description='Convert MIDI guitar tracks to HTML tablature.')
    parser.add_argument('input', help='Input MIDI file')
    parser.add_argument('--track', type=int, action='append', required=True,
                        help='Track index (repeatable)')
    parser.add_argument('--capo', type=int, default=0,
                        help='Capo fret (default: 0)')
    parser.add_argument('--tuning', type=str, default=None,
                        help='Tuning as note names, e.g. E2,A2,D3,G3,B3,E4')
    parser.add_argument('--max-span', type=int, default=4,
                        help='Max fret span for simultaneous notes (default: 4)')
    parser.add_argument('--window', type=int, default=5,
                        help='Hand position window in frets (default: 5)')
    parser.add_argument('--max-fret', type=int, default=24,
                        help='Highest fret (default: 24)')
    parser.add_argument('--overlap-ms', type=float, default=50.0,
                        help='Overlap threshold in ms for same-pitch notes (default: 50)')
    parser.add_argument('-o', '--output', type=str, default=None,
                        help='Output HTML file (default: <input>.html)')
    parser.add_argument('--quantize', type=int, default=16,
                        help='Quantization subdivisions per beat (default: 16)')
    parser.add_argument('--beats', type=int, default=4,
                        help='Beats per measure (default: 4)')
    parser.add_argument('--hand-pos', type=str, default=None,
                        help='Hand position: omit for free movement, '
                             '"fixed" to auto-pick a locked position, '
                             'or a fret number (e.g. 9) to lock to that position')

    args = parser.parse_args()

    # Parse --hand-pos
    hand_pos = None
    if args.hand_pos is not None:
        if args.hand_pos.lower() == 'fixed':
            hand_pos = 0  # auto-pick
        else:
            hand_pos = int(args.hand_pos)

    tuning = parse_tuning(args.tuning) if args.tuning else STANDARD_TUNING
    config = GuitarConfig(
        tuning=tuning,
        capo=args.capo,
        max_fret=args.max_fret,
        window=args.window,
        max_span=args.max_span,
    )
    guitar = Guitar(config)

    output_path = args.output or args.input.rsplit('.', 1)[0] + '.html'

    all_html_parts = []

    for track_idx in args.track:
        print(f"Processing track {track_idx}...", file=sys.stderr)
        t0 = time.time()

        notes, tempo_map = parse_midi_track(
            args.input, track_idx, overlap_threshold_ms=args.overlap_ms)
        print(f"  Parsed {len(notes)} notes", file=sys.stderr)

        # Get track name from MIDI
        import mido
        mid = mido.MidiFile(args.input)
        track_name = mid.tracks[track_idx].name or f"Track {track_idx}"

        t1 = time.time()
        assignments = solve(notes, guitar, hand_pos=hand_pos)
        t2 = time.time()
        print(f"  Solved in {t2-t1:.2f}s -> {len(assignments)} assignments", file=sys.stderr)

        html = render_html(
            assignments, notes, guitar, tempo_map,
            track_name=track_name,
            quantize_div=args.quantize,
            beats_per_measure=args.beats,
        )
        all_html_parts.append(html)

    # If multiple tracks, combine (simple concatenation for now)
    if len(all_html_parts) == 1:
        final_html = all_html_parts[0]
    else:
        # Extract body content from each and combine
        bodies = []
        for h in all_html_parts:
            start = h.find('<body>') + 6
            end = h.find('</body>')
            bodies.append(h[start:end])
        final_html = all_html_parts[0][:all_html_parts[0].find('<body>') + 6]
        final_html += '<hr style="margin:30px 0">'.join(bodies)
        final_html += '</body></html>'

    with open(output_path, 'w') as f:
        f.write(final_html)
    print(f"Wrote {output_path}", file=sys.stderr)


if __name__ == '__main__':
    main()
