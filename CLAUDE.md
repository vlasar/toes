# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

**toes** is a single-file Python kitty kitten that provides tmux-fingers-style text selection. It runs as an overlay in the kitty terminal, highlights pattern matches (URLs, file paths, git SHAs, git status/diff files), and lets the user type letter hints to copy matched text to the clipboard.

There is no build step, no test suite, and no external dependencies beyond Python 3's stdlib and kitty's `kittens.tui.handler`.

## Running / testing manually

Install by copying `toes.py` to `~/.config/kitty/` and adding to `kitty.conf`:
```
map ctrl+f kitten toes.py
```
Reload kitty with `ctrl+shift+f5`. There is no automated test harness — testing is done interactively in kitty.

## Architecture (toes.py)

The file follows the kitty kitten protocol with two entry points:
- **`main(args)`** — runs in the overlay window. Reads screen text from stdin (kitty pipes it via `type_of_input="text"`), finds matches, renders the hint overlay, handles keyboard input, and copies selection via OSC 52 / platform clipboard tools.
- **`handle_result(args, answer, target_window_id, boss)`** — runs inside the kitty process after `main()` returns. Currently a no-op since clipboard copy happens in `main()`.

Key internal sections:
- **`BUILTIN_PATTERNS`** — dict of compiled regexes keyed by pattern name. `_GROUP_EXTRACT_PATTERNS` names patterns where a capture group (not full match) is extracted.
- **`find_matches()`** — scans screen lines against patterns, resolves overlaps (keeps longest), deduplicates by text.
- **`generate_hints()` / `_generate_prefix_free()`** — produces prefix-free hint codes from the alphabet. Single-char when count fits; multi-char otherwise.
- **`render_overlay()`** — builds the full ANSI-styled screen buffer with dimmed backdrop, highlighted matches, and hint labels. The main loop re-renders on each keypress.
- **`copy_to_clipboard()`** — OSC 52 first, then tries platform tools (pbcopy, kitten clipboard, xclip, xsel, wl-copy).
- **`read_key()`** — raw terminal key reading from `/dev/tty`.
