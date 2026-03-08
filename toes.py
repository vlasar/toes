#!/usr/bin/env python3
"""
toes.py — A kitty kitten that ports tmux-fingers behavior.

Highlights matching text patterns (URLs, file paths, git SHAs, git status files,
git diff paths) on the terminal screen with letter hints. Type the hint letters
to copy the matched text.

Usage in kitty.conf:
    map ctrl+f kitten toes.py
    map ctrl+f kitten toes.py --alphabet=asdfjkl --patterns=url,path,sha

Inspired by https://github.com/Morantron/tmux-fingers
"""

import re
import sys
import os
import tty
import termios
import struct
import fcntl
import argparse
from collections import namedtuple

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

Match = namedtuple("Match", ["row", "col_start", "col_end", "text", "pattern_name"])

# ---------------------------------------------------------------------------
# Built-in patterns
# ---------------------------------------------------------------------------

BUILTIN_PATTERNS = {
    "url": re.compile(
        r"(?:https?://|git@|git://|ssh://|ftp://|file:///)[^\s\)\]\}>\"\']+"
    ),
    "path": re.compile(
        r"(?<!\w)"                       # not preceded by a word char
        r"(?:~|\.\.?)?"                  # optional ~, ., or ..
        r"(?:/[\w.\-@]+)+"              # one or more /segment
        r"/?"                            # optional trailing slash
    ),
    "sha": re.compile(
        r"(?<![0-9a-fA-F])"             # not preceded by hex
        r"[0-9a-f]{7,40}"               # 7-40 hex chars (lowercase)
        r"(?![0-9a-fA-F])"              # not followed by hex
    ),
    # git status output patterns:
    #   modified:   src/foo.py
    #   new file:   bar.txt
    #   deleted:    baz.rs
    #   renamed:    old.py -> new.py
    #   both modified: conflict.py
    #   typechange: link.sh
    #           tmp.csv              (untracked — bare indented filename)
    # Also handles short-status format: M src/foo.py, ?? untracked.txt, etc.
    "git-status": re.compile(
        r"(?:"
        # Long format with status keyword: "        modified:   path"
        r"(?:modified|new file|deleted|renamed|copied|typechange|both modified|both added|both deleted):\s+"
        r"|"
        # Short format at line start: XY<space> where XY are git status codes
        # At least one must be a non-space status char (M, A, D, R, C, U, T, ?, !)
        r"(?:^(?:[MADRCUT?!][ MADRCUT?!]|[ ][MADRCUT?!]) )"
        r"|"
        # Untracked/ignored files in long format: bare filename after leading whitespace
        # (git status uses a single \t for indentation)
        # Negative lookahead excludes lines with a status keyword (handled above)
        r"(?:^[ \t]+)(?!(?:modified|new file|deleted|renamed|copied|typechange|both modified|both added|both deleted):)"
        r")"
        r"([\w.\-@~][\w.\-@~/]*)"        # capture the file path
    ),
    # git diff output: "a/path" or "b/path", and "+++ b/path" / "--- a/path"
    "git-diff": re.compile(
        r"(?:^|\s)(?:[-+]{3}\s+)?[ab]/([\w.\-@~/]+[\w.\-@~/]*)",
        re.MULTILINE,
    ),
}

ALL_PATTERN_NAMES = list(BUILTIN_PATTERNS.keys())

# Patterns where we need to extract a capture group rather than the full match
_GROUP_EXTRACT_PATTERNS = {"git-status", "git-diff"}

# ---------------------------------------------------------------------------
# ANSI helpers
# ---------------------------------------------------------------------------

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b\]8;[^\x07]*\x07")

def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from text."""
    return ANSI_ESCAPE_RE.sub("", text)


def ansi_reset() -> str:
    return "\x1b[0m"


def ansi_dim() -> str:
    return "\x1b[2m"


def ansi_hint_style(fg: str = "green") -> str:
    """Bold hint label styling."""
    colors = {
        "green": "32", "red": "31", "blue": "34", "magenta": "35",
        "cyan": "36", "yellow": "33", "white": "37",
    }
    code = colors.get(fg, "32")
    return f"\x1b[1;{code}m"


def ansi_highlight_style(fg: str = "yellow") -> str:
    """Highlighted matched text styling."""
    colors = {
        "green": "32", "red": "31", "blue": "34", "magenta": "35",
        "cyan": "36", "yellow": "33", "white": "37",
    }
    code = colors.get(fg, "33")
    return f"\x1b[{code}m"


# ---------------------------------------------------------------------------
# Terminal size
# ---------------------------------------------------------------------------

def get_terminal_size():
    """Get terminal rows and columns."""
    try:
        result = struct.unpack("hh", fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\x00" * 4))
        return result[0], result[1]
    except Exception:
        return 24, 80


# ---------------------------------------------------------------------------
# Pattern matching
# ---------------------------------------------------------------------------

def find_matches(lines: list[str], pattern_names: list[str]) -> list[Match]:
    """Find all pattern matches across all screen lines.

    Returns a de-duplicated, sorted list of Match objects.
    Overlapping matches are resolved by keeping the longest.
    """
    raw_matches: list[Match] = []

    for row, line in enumerate(lines):
        plain = strip_ansi(line)
        for pname in pattern_names:
            pat = BUILTIN_PATTERNS.get(pname)
            if pat is None:
                continue
            for m in pat.finditer(plain):
                # For patterns with capture groups (git-status, git-diff),
                # extract the captured file path rather than the full match
                if pname in _GROUP_EXTRACT_PATTERNS and m.lastindex and m.lastindex >= 1:
                    text = m.group(1)
                    col_start = m.start(1)
                    col_end = m.end(1)
                else:
                    text = m.group(0)
                    col_start = m.start()
                    col_end = col_start + len(text)

                # Clean trailing punctuation that's unlikely part of the match
                text_clean = text.rstrip(".,;:!?)>]}'\"")
                if not text_clean:
                    text_clean = text
                col_end = col_start + len(text_clean)
                raw_matches.append(Match(row, col_start, col_end, text_clean, pname))

    # Sort by position (top-to-bottom, left-to-right)
    raw_matches.sort(key=lambda m: (m.row, m.col_start))

    # Remove overlapping matches — keep the longer one
    filtered: list[Match] = []
    for match in raw_matches:
        overlaps = False
        for i, existing in enumerate(filtered):
            if match.row == existing.row:
                # Check overlap
                if match.col_start < existing.col_end and match.col_end > existing.col_start:
                    overlaps = True
                    # Keep the longer match
                    if len(match.text) > len(existing.text):
                        filtered[i] = match
                    break
        if not overlaps:
            filtered.append(match)

    # Deduplicate identical text (optional: keep first occurrence only)
    seen_texts: dict[str, int] = {}
    deduped: list[Match] = []
    for match in filtered:
        if match.text not in seen_texts:
            seen_texts[match.text] = len(deduped)
            deduped.append(match)
        else:
            # Still keep it — different positions get the same hint
            deduped.append(match)

    return deduped


# ---------------------------------------------------------------------------
# Hint generation (prefix-free codes)
# ---------------------------------------------------------------------------

def generate_hints(count: int, alphabet: str) -> list[str]:
    """Generate prefix-free hint strings for `count` matches.

    Uses a strategy similar to tmux-fingers:
    - If count <= len(alphabet): single-character hints
    - Otherwise: generate multi-character prefix-free codes

    Hints are assigned so the shortest hints go to the earliest matches
    (top of screen).
    """
    if count == 0:
        return []

    alpha = list(alphabet)
    n = len(alpha)

    if count <= n:
        return alpha[:count]

    # Multi-character hints using a prefix-free code
    # Strategy: reserve some single-char hints as prefixes for longer hints
    # This is a simplified Huffman-like approach
    hints: list[str] = []
    _generate_prefix_free(hints, count, alpha, "")
    return hints[:count]


def _generate_prefix_free(hints: list[str], needed: int, alpha: list[str], prefix: str):
    """Recursively generate prefix-free codes."""
    if len(hints) >= needed:
        return

    n = len(alpha)

    if not prefix:
        # First level: decide how many single-char vs multi-char
        # Use as many single chars as possible, but reserve some as prefixes
        remaining_after_singles = needed - n
        if remaining_after_singles <= 0:
            hints.extend(alpha[:needed])
            return

        # How many prefix chars do we need?
        # Each prefix char can generate n additional hints (prefix + char)
        prefixes_needed = (remaining_after_singles + n - 1) // n
        prefixes_needed = min(prefixes_needed, n)

        # The first chars become prefixes (for multi-char hints)
        # The rest are single-char hints
        prefix_chars = alpha[:prefixes_needed]
        single_chars = alpha[prefixes_needed:]

        # Add single-char hints first (they go to later matches, i.e.,
        # bottom of screen — but we'll reverse at the end so short hints
        # go to top)
        for ch in single_chars:
            if len(hints) < needed:
                hints.append(ch)

        # Add multi-char hints
        for pch in prefix_chars:
            for sch in alpha:
                if len(hints) < needed:
                    hints.append(pch + sch)
    else:
        for ch in alpha:
            if len(hints) < needed:
                hints.append(prefix + ch)


# ---------------------------------------------------------------------------
# Overlay rendering
# ---------------------------------------------------------------------------

def render_overlay(
    lines: list[str],
    matches: list[Match],
    hints: list[str],
    hint_to_match: dict[str, list[int]],
    typed: str,
    rows: int,
    cols: int,
    hint_fg: str = "green",
    highlight_fg: str = "yellow",
    backdrop: bool = True,
) -> str:
    """Render the full screen overlay with hints displayed on matches."""

    # Build a mapping of (row, col_start) -> (hint, match_index)
    pos_to_hint: dict[tuple[int, int], tuple[str, int]] = {}
    active_hints = _filter_hints(hints, hint_to_match, typed)

    for hint, match_indices in active_hints.items():
        for idx in match_indices:
            m = matches[idx]
            pos_to_hint[(m.row, m.col_start)] = (hint, idx)

    output_lines: list[str] = []
    hint_style = ansi_hint_style(hint_fg)
    hl_style = ansi_highlight_style(highlight_fg)
    dim = ansi_dim()
    reset = ansi_reset()

    for row_idx, line in enumerate(lines[:rows]):
        plain = strip_ansi(line)

        # Collect matches on this row
        row_matches: list[tuple[int, int, str, int]] = []  # (col_start, col_end, hint, match_idx)
        for (r, cs), (hint, midx) in pos_to_hint.items():
            if r == row_idx:
                m = matches[midx]
                row_matches.append((m.col_start, m.col_end, hint, midx))
        row_matches.sort(key=lambda x: x[0])

        if not row_matches:
            # No matches on this line — dim everything
            if backdrop:
                output_lines.append(dim + plain[:cols] + reset)
            else:
                output_lines.append(plain[:cols])
            continue

        # Build the line with hints
        parts: list[str] = []
        pos = 0
        for col_start, col_end, hint, midx in row_matches:
            # Text before this match
            if pos < col_start:
                segment = plain[pos:col_start]
                if backdrop:
                    parts.append(dim + segment + reset)
                else:
                    parts.append(segment)

            # The hint label + highlighted match text
            match_text = plain[col_start:col_end]

            # Show hint with special styling
            # If user has typed a partial hint, highlight the typed portion
            if typed and hint.startswith(typed):
                remaining_hint = hint[len(typed):]
                hint_display = (
                    hint_style + "[" + remaining_hint + "]" + reset
                )
            else:
                hint_display = hint_style + "[" + hint + "]" + reset

            parts.append(hint_display + hl_style + match_text + reset)
            pos = col_end

        # Remaining text after last match
        if pos < len(plain):
            remaining = plain[pos:]
            if backdrop:
                parts.append(dim + remaining + reset)
            else:
                parts.append(remaining)

        output_lines.append("".join(parts))

    # Pad to fill screen
    while len(output_lines) < rows - 1:
        output_lines.append("")

    # Status line at the bottom
    if typed:
        status = f" toes: typing '{typed}' — ESC to cancel"
    else:
        status = " toes: type a hint to copy (ESC to cancel)"
    status_line = f"\x1b[7m{status:<{cols}}\x1b[0m"  # reverse video
    output_lines.append(status_line)

    # Move cursor to home and write everything
    buf = "\x1b[H\x1b[2J"  # cursor home + clear screen
    buf += "\r\n".join(output_lines[:rows])
    return buf


def _filter_hints(
    hints: list[str],
    hint_to_match: dict[str, list[int]],
    typed: str,
) -> dict[str, list[int]]:
    """Return only hints that match the typed prefix."""
    if not typed:
        return hint_to_match
    return {
        h: indices
        for h, indices in hint_to_match.items()
        if h.startswith(typed)
    }


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------

def copy_to_clipboard(text: str) -> None:
    """Copy text to system clipboard using OSC 52 escape sequence.

    OSC 52 is supported by kitty and most modern terminals.
    Falls back to platform clipboard tools if needed.
    """
    import base64
    import subprocess

    # First try OSC 52 (writes through the terminal — works in kitty)
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    try:
        tty_fd = os.open("/dev/tty", os.O_WRONLY)
        os.write(tty_fd, f"\x1b]52;c;{encoded}\x07".encode())
        os.close(tty_fd)
    except OSError:
        pass

    # Also try platform tools as a belt-and-suspenders approach
    for cmd in (["pbcopy"], ["kitten", "clipboard"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["wl-copy"]):
        try:
            subprocess.run(cmd, input=text.encode("utf-8"), check=True, capture_output=True)
            return
        except (FileNotFoundError, subprocess.CalledProcessError):
            continue


# ---------------------------------------------------------------------------
# Keyboard input
# ---------------------------------------------------------------------------

def read_key(fd: int) -> str:
    """Read a single keypress from the terminal."""
    ch = os.read(fd, 1)
    if not ch:
        return ""
    b = ch[0]
    if b == 27:  # ESC or escape sequence
        # Try to read more (arrow keys etc.)
        import select
        if select.select([fd], [], [], 0.05)[0]:
            extra = os.read(fd, 10)
            return "ESC+" + extra.decode("utf-8", errors="replace")
        return "ESC"
    if b == 3:   # Ctrl-C
        return "CTRL-C"
    if b == 127 or b == 8:  # Backspace
        return "BACKSPACE"
    if b == 13:  # Enter
        return "ENTER"
    return ch.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Main (runs in overlay window)
# ---------------------------------------------------------------------------

def main(args: list[str]) -> str | None:
    """Entry point for the kitten overlay.

    Reads screen content from stdin, finds matches, displays hints,
    and waits for user to type a hint to select a match.

    Returns the matched text (passed to handle_result).
    """
    # Parse arguments
    parser = argparse.ArgumentParser(prog="toes")
    parser.add_argument(
        "--alphabet",
        default="asdfghjklqwertyuiopzxcvbnm",
        help="Characters to use for hint labels (default: home-row first)",
    )
    parser.add_argument(
        "--patterns",
        default=",".join(ALL_PATTERN_NAMES),
        help="Comma-separated list of patterns to match (default: all)",
    )
    parser.add_argument(
        "--hint-fg",
        default="green",
        help="Hint label foreground color (default: green)",
    )
    parser.add_argument(
        "--highlight-fg",
        default="yellow",
        help="Matched text foreground color (default: yellow)",
    )
    parser.add_argument(
        "--no-backdrop",
        action="store_true",
        help="Don't dim non-matched text",
    )

    opts = parser.parse_args(args[1:])
    pattern_names = [p.strip() for p in opts.patterns.split(",") if p.strip()]
    alphabet = opts.alphabet
    hint_fg = opts.hint_fg
    highlight_fg = opts.highlight_fg
    backdrop = not opts.no_backdrop

    # Read screen content from stdin (piped by kitty based on type_of_input)
    screen_text = sys.stdin.read()
    all_lines = screen_text.split("\n")

    rows, cols = get_terminal_size()

    # type_of_input='text' includes scrollback — limit to the visible screen
    # Take the last `rows` lines (the visible portion)
    if len(all_lines) > rows:
        lines = all_lines[-rows:]
    else:
        lines = all_lines

    # Find matches
    matches = find_matches(lines, pattern_names)
    if not matches:
        # Nothing to match — just show a brief message and exit
        sys.stdout.write("\x1b[H\x1b[2J")
        sys.stdout.write(ansi_dim() + "toes: no matches found. Press any key." + ansi_reset())
        sys.stdout.flush()
        tty_fd = os.open("/dev/tty", os.O_RDONLY)
        old_tty = termios.tcgetattr(tty_fd)
        try:
            tty.setraw(tty_fd)
            os.read(tty_fd, 1)
        finally:
            termios.tcsetattr(tty_fd, termios.TCSADRAIN, old_tty)
            os.close(tty_fd)
        return None

    # Generate hints
    # Deduplicate: if multiple matches have the same text, give them the same hint
    unique_texts: dict[str, list[int]] = {}
    for i, m in enumerate(matches):
        unique_texts.setdefault(m.text, []).append(i)

    hint_labels = generate_hints(len(unique_texts), alphabet)

    # Map hint -> match indices
    hint_to_match: dict[str, list[int]] = {}
    hints_for_match: list[str] = [""] * len(matches)  # hint label per match index

    for hint, (text, indices) in zip(hint_labels, unique_texts.items()):
        hint_to_match[hint] = indices
        for idx in indices:
            hints_for_match[idx] = hint

    all_hints = list(hint_to_match.keys())

    # Enter raw mode for keyboard input
    stdin_fd = sys.stdin.fileno()

    # We need a separate fd for reading keys since stdin has the screen content
    # Open /dev/tty for keyboard input
    tty_fd = os.open("/dev/tty", os.O_RDONLY)
    old_settings = termios.tcgetattr(tty_fd)

    try:
        tty.setraw(tty_fd)

        typed = ""

        # Initial render
        sys.stdout.write(render_overlay(
            lines, matches, all_hints, hint_to_match, typed,
            rows, cols, hint_fg, highlight_fg, backdrop,
        ))
        sys.stdout.flush()

        while True:
            key = read_key(tty_fd)

            if key in ("ESC", "CTRL-C"):
                return None

            if key == "BACKSPACE":
                if typed:
                    typed = typed[:-1]
                # Re-render
                sys.stdout.write(render_overlay(
                    lines, matches, all_hints, hint_to_match, typed,
                    rows, cols, hint_fg, highlight_fg, backdrop,
                ))
                sys.stdout.flush()
                continue

            if key.startswith("ESC+"):
                # Ignore escape sequences (arrow keys etc.)
                continue

            if len(key) != 1:
                continue

            # Check if this character is in the alphabet
            if key.lower() not in alphabet:
                continue

            new_typed = typed + key.lower()

            # Filter hints
            remaining = {
                h: indices
                for h, indices in hint_to_match.items()
                if h.startswith(new_typed)
            }

            if not remaining:
                # No hints match — ignore this keypress
                continue

            typed = new_typed

            # Check for exact match — if typed equals a known hint, select it
            if typed in hint_to_match:
                # Only auto-select if no other hints share this as a prefix
                # (e.g., hint "a" shouldn't fire if "as" and "ad" also exist)
                longer_hints = [h for h in remaining if h != typed]
                if not longer_hints:
                    selected = matches[hint_to_match[typed][0]].text
                    copy_to_clipboard(selected)
                    return selected

            # If only one hint remains and fully typed, select it
            if len(remaining) == 1:
                hint = list(remaining.keys())[0]
                if hint == typed:
                    match_indices = remaining[hint]
                    selected = matches[match_indices[0]].text
                    copy_to_clipboard(selected)
                    return selected

            # Re-render with updated typed state
            sys.stdout.write(render_overlay(
                lines, matches, all_hints, hint_to_match, typed,
                rows, cols, hint_fg, highlight_fg, backdrop,
            ))
            sys.stdout.flush()

    finally:
        termios.tcsetattr(tty_fd, termios.TCSADRAIN, old_settings)
        os.close(tty_fd)


# ---------------------------------------------------------------------------
# Result handler (runs inside kitty process)
# ---------------------------------------------------------------------------

from kittens.tui.handler import result_handler  # noqa: E402


@result_handler(type_of_input="text")
def handle_result(args: list[str], answer: str | None, target_window_id: int, boss) -> None:
    """Called after main() returns. Clipboard copy is handled in main() via OSC 52."""
    pass
