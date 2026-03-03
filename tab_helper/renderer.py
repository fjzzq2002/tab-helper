"""HTML tab renderer: convert solver assignments to responsive HTML guitar tablature."""

from typing import List, Optional, Tuple, Dict
from .guitar import Guitar, pitch_to_name
from .midi_parser import Note, TempoMap
from .solver import Assignment


def _quantize_tick(tick: int, ticks_per_beat: int, quantize_div: int = 16) -> int:
    """Quantize a tick to the nearest grid position.

    quantize_div: subdivisions per beat (16 = 16th notes).
    Returns the grid index.
    """
    ticks_per_div = ticks_per_beat / quantize_div
    return round(tick / ticks_per_div)


def _build_measure_events(
    assignments: List[Assignment],
    ticks_per_beat: int,
    beats_per_measure: int,
    num_strings: int,
) -> Dict[int, List[Tuple[int, List[Tuple[int, str]]]]]:
    """Group assignments into measures, then into time-sorted note columns.

    Returns {measure_num: [(beat_position, [(display_row, fret_str), ...]), ...]}
    where beat_position is a float (0.0 = start of measure, 1.0 = beat 2, etc.)
    """
    ticks_per_measure = ticks_per_beat * beats_per_measure

    if not assignments:
        return {}

    min_tick = min(a.start_tick for a in assignments)
    # Snap to measure boundary
    measure_offset = (min_tick // ticks_per_measure) * ticks_per_measure

    measures: Dict[int, List[Tuple[float, int, str]]] = {}
    for a in assignments:
        rel_tick = a.start_tick - measure_offset
        meas_idx = int(rel_tick // ticks_per_measure)
        beat_pos = (rel_tick % ticks_per_measure) / ticks_per_beat
        display_row = num_strings - 1 - a.string
        measures.setdefault(meas_idx, []).append((beat_pos, display_row, str(a.fret)))

    # Group by time position within each measure
    result = {}
    for meas_idx, events in measures.items():
        # Group events at the same beat_pos (within small tolerance)
        events.sort(key=lambda e: e[0])
        columns = []
        i = 0
        while i < len(events):
            pos = events[i][0]
            group = []
            while i < len(events) and abs(events[i][0] - pos) < 0.01:
                group.append((events[i][1], events[i][2]))
                i += 1
            columns.append((pos, group))
        result[meas_idx] = columns

    return result


def _render_measure_compact(
    columns: List[Tuple[float, List[Tuple[int, str]]]],
    string_labels: List[str],
    num_strings: int,
    beats_per_measure: int,
    dash_gap: int = 3,
) -> str:
    """Render one measure compactly: only place columns where notes exist,
    with proportional dash spacing between them."""
    if not columns:
        # Empty measure: short placeholder
        lines = []
        width = dash_gap * 2
        for label in string_labels:
            lines.append(f"{label}|{'-' * width}|")
        return '\n'.join(lines)

    # Build the text for each string line
    # Strategy: place note columns left-to-right with spacing proportional
    # to their time distance, but with a minimum gap.
    min_gap = dash_gap  # min dashes between note columns
    # Normalize positions to [0, beats_per_measure)
    positions = [col[0] for col in columns]

    # Compute character offsets: proportional to beat position
    # with minimum gap enforcement
    # First pass: ideal positions
    chars_per_beat = max(min_gap + 2, 6)  # target chars per beat
    ideal_offsets = [int(pos * chars_per_beat) for pos in positions]

    # Second pass: enforce minimum gap and space for fret numbers
    offsets = []
    cursor = 0
    for i, ideal in enumerate(ideal_offsets):
        # Width needed for this column (max fret string width across strings)
        col_notes = columns[i][1]
        col_width = max((len(fret_str) for _, fret_str in col_notes), default=1)
        offset = max(ideal, cursor)
        offsets.append(offset)
        cursor = offset + col_width + 1  # at least 1 dash after

    total_width = cursor + min_gap  # trailing dashes

    # Build each string line
    lines = []
    for row_idx, label in enumerate(string_labels):
        chars = ['-'] * total_width
        for col_idx, (pos, notes) in enumerate(columns):
            offset = offsets[col_idx]
            # Find if this string has a note in this column
            fret_str = None
            for r, f in notes:
                if r == row_idx:
                    fret_str = f
                    break
            if fret_str is not None:
                for ci, ch in enumerate(fret_str):
                    if offset + ci < total_width:
                        chars[offset + ci] = ch
        lines.append(f"{label}|{''.join(chars)}|")
    return '\n'.join(lines)


def build_tab_grid(
    assignments: List[Assignment],
    guitar: Guitar,
    ticks_per_beat: int,
    quantize_div: int = 16,
    beats_per_measure: int = 4,
) -> Tuple[List[List[Optional[str]]], int, int]:
    """Build a 2D grid (strings × time columns) of fret numbers.

    Returns (grid, num_cols, cols_per_measure) where:
      grid[string_idx][col] = fret string or None
      string_idx 0 = highest string (thinnest), for tab display order
    """
    if not assignments:
        return [[] for _ in range(guitar.num_strings)], 0, 0

    cols_per_beat = quantize_div
    cols_per_measure = cols_per_beat * beats_per_measure

    min_tick = min(a.start_tick for a in assignments)
    max_tick = max(a.start_tick for a in assignments)
    min_col = _quantize_tick(min_tick, ticks_per_beat, quantize_div)
    max_col = _quantize_tick(max_tick, ticks_per_beat, quantize_div)

    min_col = (min_col // cols_per_measure) * cols_per_measure
    num_cols = ((max_col - min_col) // cols_per_measure + 1) * cols_per_measure

    num_strings = guitar.num_strings
    grid = [[None] * num_cols for _ in range(num_strings)]

    for a in assignments:
        col = _quantize_tick(a.start_tick, ticks_per_beat, quantize_div) - min_col
        if 0 <= col < num_cols:
            display_row = num_strings - 1 - a.string
            grid[display_row][col] = str(a.fret)

    return grid, num_cols, cols_per_measure


def _render_row_svg(
    row_measures: List[Tuple[int, List[Tuple[float, List[Tuple[int, str]]]]]],
    string_labels: List[str],
    num_strings: int,
    beats_per_measure: int,
    px_per_beat: int = 36,
) -> str:
    """Render a row of measures as one continuous SVG staff."""
    string_gap = 14
    label_width = 26
    pad_left = 6
    pad_right = 2
    pad_top = 16  # room for measure numbers
    pad_bottom = 4
    note_inset = 8  # left inset for first note within a measure

    meas_width = beats_per_measure * px_per_beat
    num_measures = len(row_measures)
    staff_width = meas_width * num_measures
    staff_height = (num_strings - 1) * string_gap
    staff_left = label_width + pad_left
    staff_top = pad_top

    total_width = staff_left + staff_width + pad_right
    total_height = pad_top + staff_height + pad_bottom

    parts = [
        f'<svg width="100%" style="max-width:{total_width}px" '
        f'viewBox="0 0 {total_width} {total_height}" '
        f'xmlns="http://www.w3.org/2000/svg">'
    ]

    # String labels
    for i, label in enumerate(string_labels):
        y = staff_top + i * string_gap
        parts.append(
            f'<text x="{label_width - 2}" y="{y + 4}" '
            f'text-anchor="end" font-size="11" '
            f'font-family="system-ui,-apple-system,sans-serif" '
            f'fill="#999" font-weight="500">{label}</text>'
        )

    # Continuous string lines
    for i in range(num_strings):
        y = staff_top + i * string_gap
        parts.append(
            f'<line x1="{staff_left}" y1="{y}" '
            f'x2="{staff_left + staff_width}" y2="{y}" '
            f'stroke="#ccc" stroke-width="1"/>'
        )

    # Bar lines and measure numbers
    # Left edge barline
    parts.append(
        f'<line x1="{staff_left}" y1="{staff_top}" '
        f'x2="{staff_left}" y2="{staff_top + staff_height}" '
        f'stroke="#aaa" stroke-width="1.5"/>'
    )
    for m_idx, (meas_num, columns) in enumerate(row_measures):
        x_offset = staff_left + m_idx * meas_width
        # Right barline for this measure
        parts.append(
            f'<line x1="{x_offset + meas_width}" y1="{staff_top}" '
            f'x2="{x_offset + meas_width}" y2="{staff_top + staff_height}" '
            f'stroke="#aaa" stroke-width="1.5"/>'
        )
        # Measure number
        parts.append(
            f'<text x="{x_offset + 4}" y="{staff_top - 4}" '
            f'font-size="10" font-family="system-ui,-apple-system,sans-serif" '
            f'fill="#bbb">{meas_num}</text>'
        )

        # Notes
        for pos, notes in columns:
            nx = x_offset + note_inset + pos * px_per_beat
            for row_idx, fret_str in notes:
                y = staff_top + row_idx * string_gap
                char_w = 7.2
                text_w = len(fret_str) * char_w + 6
                parts.append(
                    f'<rect x="{nx - text_w / 2:.1f}" y="{y - 7}" '
                    f'width="{text_w:.1f}" height="14" '
                    f'fill="white" rx="2"/>'
                )
                parts.append(
                    f'<text x="{nx:.1f}" y="{y + 4}" '
                    f'text-anchor="middle" font-size="12" font-weight="700" '
                    f'font-family="\'Courier New\',Courier,monospace" '
                    f'fill="#333">{fret_str}</text>'
                )

    parts.append('</svg>')
    return '\n'.join(parts)


def render_html(
    assignments: List[Assignment],
    notes: List[Note],
    guitar: Guitar,
    tempo_map: TempoMap,
    track_name: str = "",
    quantize_div: int = 16,
    beats_per_measure: int = 4,
    px_per_beat: int = 36,
) -> str:
    """Render assignments as a responsive HTML guitar tab.

    Embeds measure data as JSON and uses client-side JS to render
    continuous SVG rows that reflow on viewport resize.
    """
    if not assignments:
        return "<html><body><p>No notes to display.</p></body></html>"

    num_strings = guitar.num_strings
    labels = list(reversed([guitar.string_label(s) for s in range(num_strings)]))
    ticks_per_beat = tempo_map.ticks_per_beat

    measure_events = _build_measure_events(
        assignments, ticks_per_beat, beats_per_measure, num_strings)

    if not measure_events:
        return "<html><body><p>No notes to display.</p></body></html>"

    min_meas = min(measure_events.keys())
    max_meas = max(measure_events.keys())

    # Serialize measure data to JSON for client-side rendering
    import json
    measures_json = []
    for meas_idx in range(min_meas, max_meas + 1):
        columns = measure_events.get(meas_idx, [])
        # columns: [(beat_pos, [(display_row, fret_str), ...]), ...]
        col_data = []
        for pos, notes_list in columns:
            col_data.append([pos, [[r, f] for r, f in notes_list]])
        measures_json.append({"num": meas_idx + 1, "cols": col_data})

    capo_info = f" (capo {guitar.config.capo})" if guitar.config.capo > 0 else ""
    tuning_str = ' '.join(pitch_to_name(p) for p in guitar.config.tuning)
    title = track_name or "Guitar Tab"

    data_json = json.dumps({
        "measures": measures_json,
        "labels": labels,
        "numStrings": num_strings,
        "beatsPerMeasure": beats_per_measure,
        "pxPerBeat": px_per_beat,
    })

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    background: #fafaf8;
    color: #333;
    padding: 24px 28px;
  }}
  h1 {{
    font-size: 1.3em;
    font-weight: 600;
    color: #222;
    margin-bottom: 4px;
  }}
  .info {{
    font-size: 0.82em;
    color: #888;
    margin-bottom: 20px;
    letter-spacing: 0.02em;
  }}
  .row {{
    margin-bottom: 18px;
  }}
  .row svg {{
    display: block;
  }}
  @media print {{
    body {{ background: white; padding: 12px; }}
  }}
</style>
</head>
<body>
<h1>{title}</h1>
<div class="info">
  Tuning: {tuning_str}{capo_info} &middot;
  {len(notes)} notes &middot;
  {len(assignments)} assigned
</div>
<div id="tab-container"></div>
<script>
(function() {{
  const D = {data_json};
  const SG = 14;          // string gap px
  const LW = 26;          // label width px
  const PL = 6;           // pad left
  const PR = 2;           // pad right
  const PT = 16;          // pad top (room for measure numbers)
  const PB = 4;           // pad bottom
  const NI = 8;           // note inset within measure

  const NS = "http://www.w3.org/2000/svg";
  const staffH = (D.numStrings - 1) * SG;
  const measW = D.beatsPerMeasure * D.pxPerBeat;

  function render() {{
    const container = document.getElementById('tab-container');
    const avail = container.clientWidth;
    const staffLeft = LW + PL;
    const overhead = staffLeft + PR;
    const mpr = Math.max(1, Math.floor((avail - overhead) / measW));

    container.innerHTML = '';
    for (let i = 0; i < D.measures.length; i += mpr) {{
      const chunk = D.measures.slice(i, i + mpr);
      const n = chunk.length;
      const totalStaffW = measW * n;
      const totalW = staffLeft + totalStaffW + PR;
      const totalH = PT + staffH + PB;

      const svg = document.createElementNS(NS, 'svg');
      svg.setAttribute('width', totalW);
      svg.setAttribute('height', totalH);
      svg.setAttribute('viewBox', '0 0 ' + totalW + ' ' + totalH);

      // String labels
      D.labels.forEach(function(label, si) {{
        const t = document.createElementNS(NS, 'text');
        t.setAttribute('x', LW - 2);
        t.setAttribute('y', PT + si * SG + 4);
        t.setAttribute('text-anchor', 'end');
        t.setAttribute('font-size', '11');
        t.setAttribute('font-family', 'system-ui,-apple-system,sans-serif');
        t.setAttribute('fill', '#999');
        t.setAttribute('font-weight', '500');
        t.textContent = label;
        svg.appendChild(t);
      }});

      // Continuous string lines
      for (let si = 0; si < D.numStrings; si++) {{
        const y = PT + si * SG;
        const ln = document.createElementNS(NS, 'line');
        ln.setAttribute('x1', staffLeft);
        ln.setAttribute('y1', y);
        ln.setAttribute('x2', staffLeft + totalStaffW);
        ln.setAttribute('y2', y);
        ln.setAttribute('stroke', '#ccc');
        ln.setAttribute('stroke-width', '1');
        svg.appendChild(ln);
      }}

      // Left barline
      addBar(svg, staffLeft);

      chunk.forEach(function(m, mi) {{
        const xOff = staffLeft + mi * measW;

        // Right barline
        addBar(svg, xOff + measW);

        // Measure number
        const mt = document.createElementNS(NS, 'text');
        mt.setAttribute('x', xOff + 4);
        mt.setAttribute('y', PT - 4);
        mt.setAttribute('font-size', '10');
        mt.setAttribute('font-family', 'system-ui,-apple-system,sans-serif');
        mt.setAttribute('fill', '#bbb');
        mt.textContent = m.num;
        svg.appendChild(mt);

        // Notes
        m.cols.forEach(function(col) {{
          const pos = col[0];
          const notes = col[1];
          const nx = xOff + NI + pos * D.pxPerBeat;
          notes.forEach(function(note) {{
            const ri = note[0], fs = String(note[1]);
            const y = PT + ri * SG;
            const tw = fs.length * 7.2 + 6;

            const rect = document.createElementNS(NS, 'rect');
            rect.setAttribute('x', nx - tw / 2);
            rect.setAttribute('y', y - 7);
            rect.setAttribute('width', tw);
            rect.setAttribute('height', 14);
            rect.setAttribute('fill', 'white');
            rect.setAttribute('rx', '2');
            svg.appendChild(rect);

            const txt = document.createElementNS(NS, 'text');
            txt.setAttribute('x', nx);
            txt.setAttribute('y', y + 4);
            txt.setAttribute('text-anchor', 'middle');
            txt.setAttribute('font-size', '12');
            txt.setAttribute('font-weight', '700');
            txt.setAttribute('font-family', "'Courier New',Courier,monospace");
            txt.setAttribute('fill', '#333');
            txt.textContent = fs;
            svg.appendChild(txt);
          }});
        }});
      }});

      const row = document.createElement('div');
      row.className = 'row';
      row.appendChild(svg);
      container.appendChild(row);
    }}
  }}

  function addBar(svg, x) {{
    const ln = document.createElementNS(NS, 'line');
    ln.setAttribute('x1', x);
    ln.setAttribute('y1', PT);
    ln.setAttribute('x2', x);
    ln.setAttribute('y2', PT + staffH);
    ln.setAttribute('stroke', '#aaa');
    ln.setAttribute('stroke-width', '1.5');
    svg.appendChild(ln);
  }}

  render();
  let resizeTimer;
  window.addEventListener('resize', function() {{
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(render, 100);
  }});
}})();
</script>
</body>
</html>"""
    return html
