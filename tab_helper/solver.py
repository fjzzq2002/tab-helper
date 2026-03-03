"""DP solver: assign notes to guitar strings, maximizing total ringing time.

State = (base_pos, s0, s1, ..., s_{n-1}) where each si is:
  NONE  = -1: string is free
  OPEN  =  0: open string ringing
  1..window: fretted at base_pos + (si - 1)

Scanline over events (note_on / note_off) with memoization dict.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from .guitar import Guitar, StringFret
from .midi_parser import Note

NONE = -1
OPEN = 0
# Fretted values: 1..window (representing base_pos + 0 .. base_pos + window - 1)

State = tuple  # (base_pos, s0, s1, ..., s_{n-1})


@dataclass
class Assignment:
    """Result for one note: which string and fret it's assigned to."""
    note_id: int
    pitch: int
    string: int       # 0-indexed
    fret: int         # absolute fret number
    start_tick: int
    end_tick: int


@dataclass
class _Event:
    tick: int
    is_on: bool       # True = note_on, False = note_off
    note_id: int
    pitch: int
    end_tick: int     # when the note is supposed to end (for penalty calc)


def _build_events(notes: List[Note]) -> List[_Event]:
    """Build sorted event list from notes."""
    events = []
    for n in notes:
        events.append(_Event(tick=n.start_tick, is_on=True,
                             note_id=n.note_id, pitch=n.pitch, end_tick=n.end_tick))
        events.append(_Event(tick=n.end_tick, is_on=False,
                             note_id=n.note_id, pitch=n.pitch, end_tick=n.end_tick))
    # Sort: by tick, then note_off before note_on at same tick
    events.sort(key=lambda e: (e.tick, e.is_on, e.note_id))
    return events


def _state_pitch(state: State, string: int, guitar: Guitar) -> Optional[int]:
    """What pitch is ringing on this string? None if NONE."""
    val = state[1 + string]
    if val == NONE:
        return None
    base_pos = state[0]
    if val == OPEN:
        return guitar.config.open_pitch(string)
    # Fretted: absolute fret = base_pos + (val - 1)
    fret = base_pos + (val - 1)
    return guitar.string_pitch(string, fret)


def _state_fret(state: State, string: int) -> Optional[int]:
    """What absolute fret is on this string? None if NONE."""
    val = state[1 + string]
    if val == NONE:
        return None
    if val == OPEN:
        return None  # open strings don't count as fretted
    return state[0] + (val - 1)


def _fretted_frets(state: State, guitar: Guitar) -> List[int]:
    """List of absolute frets for all fretted (non-open, non-none) strings."""
    frets = []
    for s in range(guitar.num_strings):
        f = _state_fret(state, s)
        if f is not None:
            frets.append(f)
    return frets


def _apply_note_off(state: State, pitch: int, guitar: Guitar,
                    lock_position: bool = False) -> State:
    """Process a note_off: find the string ringing this pitch, set to NONE."""
    lst = list(state)
    for s in range(guitar.num_strings):
        if _state_pitch(state, s, guitar) == pitch:
            lst[1 + s] = NONE
            # If no more fretted notes, reset base_pos to 0
            # (but not when position is locked)
            if not lock_position:
                temp = tuple(lst)
                if not _fretted_frets(temp, guitar):
                    lst[0] = 0
            return tuple(lst)
    # Pitch not found on any string (was already cut) — no change
    return state


def _try_assign(
    state: State,
    string: int,
    sf: StringFret,
    guitar: Guitar,
    tick: int,
    active_notes: Dict[int, Note],  # pitch -> Note currently ringing
    lock_position: bool = False,
) -> List[Tuple[State, float]]:
    """Try assigning a note to (string, fret). Returns list of (new_state, penalty).

    May return multiple states if a position change is needed (different base options).
    If lock_position is True, position changes are forbidden once base_pos > 0.
    """
    results = []
    num_s = guitar.num_strings
    window = guitar.config.window
    lst = list(state)
    base_pos = lst[0]

    # Penalty for displacing an existing note on this string
    penalty = 0.0
    existing_pitch = _state_pitch(state, string, guitar)
    if existing_pitch is not None:
        existing_note = active_notes.get(existing_pitch)
        if existing_note is not None:
            penalty = existing_note.end_tick - tick

    if sf.is_open:
        # Open string: no position constraints
        lst[1 + string] = OPEN
        # Check if we still need a base_pos (other fretted notes)
        # Don't reset when position is locked
        if not lock_position:
            temp = tuple(lst)
            if not _fretted_frets(temp, guitar):
                lst[0] = 0
        results.append((tuple(lst), penalty))
    else:
        # Fretted: need to fit in position
        fret = sf.fret
        # Check if it fits current position
        if base_pos > 0 and base_pos <= fret and fret <= base_pos + window - 1:
            # Fits current position
            rel = fret - base_pos + 1  # 1-based
            new_lst = list(lst)
            new_lst[1 + string] = rel
            new_state = tuple(new_lst)
            # Check span constraint
            ff = _fretted_frets(new_state, guitar)
            if guitar.validate_span(ff):
                results.append((new_state, penalty))
        # Also try new positions (needed if current pos doesn't work, or could be better)
        # Skip if position is locked and already established
        if not lock_position or base_pos == 0:
            surviving_frets = []
            for s2 in range(num_s):
                if s2 == string:
                    continue
                f2 = _state_fret(state, s2)
                if f2 is not None:
                    surviving_frets.append((s2, f2))

            possible_bases = range(
                max(guitar.config.capo + 1, fret - window + 1),
                fret + 1
            )
            for new_base in possible_bases:
                if new_base == base_pos and base_pos > 0:
                    continue  # already tried above
                new_lst = list(state)
                pos_penalty = penalty
                for s2, f2 in surviving_frets:
                    if f2 < new_base or f2 > new_base + window - 1:
                        p2 = _state_pitch(state, s2, guitar)
                        if p2 is not None:
                            note2 = active_notes.get(p2)
                            if note2 is not None:
                                pos_penalty += note2.end_tick - tick
                        new_lst[1 + s2] = NONE
                    else:
                        new_lst[1 + s2] = f2 - new_base + 1
                new_lst[0] = new_base
                new_lst[1 + string] = fret - new_base + 1
                # Re-encode open strings (they stay OPEN regardless of base change)
                for s2 in range(num_s):
                    if state[1 + s2] == OPEN and s2 != string:
                        new_lst[1 + s2] = OPEN
                new_state = tuple(new_lst)
                ff = _fretted_frets(new_state, guitar)
                if guitar.validate_span(ff):
                    results.append((new_state, pos_penalty))

    return results


# Immutable linked list for assignment chain (avoids backtracking cycle bugs)
# Each node is (note_id, string, fret, prev_node) or None for empty chain.
AssignChain = Optional[tuple]


def solve(
    notes: List[Note],
    guitar: Guitar,
    hand_pos: Optional[int] = None,
) -> List[Assignment]:
    """Solve the string assignment problem using scanline DP.

    hand_pos: None = free movement (default), 0 = auto-pick best fixed position,
              N > 0 = lock to fret N.
    Returns a list of Assignment objects, one per note.
    """
    if not notes:
        return []

    lock_position = hand_pos is not None
    events = _build_events(notes)
    notes_by_id = {n.note_id: n for n in notes}
    num_s = guitar.num_strings
    window = guitar.config.window

    # Initial state: all strings free, position set if specified
    init_base = hand_pos if hand_pos and hand_pos > 0 else 0
    init_state = tuple([init_base] + [NONE] * num_s)

    # dp: state -> (cumulative_penalty, assignment_chain)
    # penalty is (ringing_loss, span_accumulator) — tuple comparison gives
    # ringing priority, span as tiebreaker
    Penalty = Tuple[float, float]
    dp: Dict[State, Tuple[Penalty, AssignChain]] = {
        init_state: ((0.0, 0.0), None)
    }

    # Track which notes are currently "active" in the MIDI timeline
    midi_active: Dict[int, Note] = {}  # pitch -> Note

    for ev_idx, ev in enumerate(events):
        if ev.is_on:
            midi_active[ev.pitch] = notes_by_id[ev.note_id]
        else:
            if ev.pitch in midi_active and midi_active[ev.pitch].note_id == ev.note_id:
                del midi_active[ev.pitch]

        if not ev.is_on:
            # note_off: deterministic transformation, chain unchanged
            new_dp: Dict[State, Tuple[Penalty, AssignChain]] = {}
            for state, (pen, chain) in dp.items():
                new_state = _apply_note_off(state, ev.pitch, guitar,
                                           lock_position=lock_position)
                if new_state not in new_dp or pen < new_dp[new_state][0]:
                    new_dp[new_state] = (pen, chain)
            dp = new_dp
        else:
            # note_on: branching, extend chain
            new_dp = {}
            options = guitar.pitch_options(ev.pitch)
            if lock_position:
                # Pre-filter: only options that can fit the locked position
                # (open strings always ok; fretted must fit some state's base_pos)
                filtered = []
                for sf in options:
                    if sf.is_open:
                        filtered.append(sf)
                    else:
                        # Check if fret fits any current state's base_pos
                        for state in dp:
                            bp = state[0]
                            if bp > 0 and bp <= sf.fret <= bp + window - 1:
                                filtered.append(sf)
                                break
                            elif bp == 0:
                                # Position not yet set — allow it
                                filtered.append(sf)
                                break
                options = filtered
            if not options:
                continue
            for state, (pen, chain) in dp.items():
                for sf in options:
                    transitions = _try_assign(
                        state, sf.string, sf, guitar, ev.tick, midi_active,
                        lock_position=lock_position,
                    )
                    for new_state, added_ring_pen in transitions:
                        # Span penalty: current fretted span in new state
                        ff = _fretted_frets(new_state, guitar)
                        span = (max(ff) - min(ff)) if len(ff) >= 2 else 0
                        total = (pen[0] + added_ring_pen, pen[1] + span)
                        new_chain = (ev.note_id, sf.string, sf.fret, chain)
                        if new_state not in new_dp or total < new_dp[new_state][0]:
                            new_dp[new_state] = (total, new_chain)
            if new_dp:
                dp = new_dp

    if not dp:
        return []

    best_state = min(dp, key=lambda s: dp[s][0])
    best_penalty, chain = dp[best_state]

    # Determine the locked position from the best state (for greedy fallback)
    locked_base = best_state[0] if lock_position else 0

    # Walk the linked list to collect assignments
    assigned = {}
    node = chain
    while node is not None:
        note_id, string, fret, prev = node
        if note_id not in assigned:  # first occurrence wins (most recent decision)
            n = notes_by_id[note_id]
            assigned[note_id] = Assignment(
                note_id=note_id,
                pitch=n.pitch,
                string=string,
                fret=fret,
                start_tick=n.start_tick,
                end_tick=n.end_tick,
            )
        node = prev

    # Greedy fallback for unassigned notes
    for n in notes:
        if n.note_id not in assigned:
            opts = guitar.pitch_options(n.pitch)
            if lock_position and locked_base > 0:
                # Filter to options within the locked position
                opts = [sf for sf in opts
                        if sf.is_open or
                        (locked_base <= sf.fret <= locked_base + window - 1)]
            if opts:
                sf = opts[0]
                assigned[n.note_id] = Assignment(
                    note_id=n.note_id,
                    pitch=n.pitch,
                    string=sf.string,
                    fret=sf.fret,
                    start_tick=n.start_tick,
                    end_tick=n.end_tick,
                )

    return sorted(assigned.values(), key=lambda a: (a.start_tick, a.string))
