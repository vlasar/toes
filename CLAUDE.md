# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

**toes** is a single-file Python kitty kitten that provides tmux-fingers-style text selection. It runs as an overlay in the kitty terminal, highlights pattern matches (URLs, file paths, git SHAs, git status/diff files), and lets the user type letter hints to copy matched text to the clipboard.

There is no build step and no external dependencies beyond Python 3's stdlib and kitty's `kittens.tui.handler`.

## Commands

```sh
uv run --with pytest pytest test_toes.py -v  # run tests
uv run --with ruff ruff check .              # lint
uv run --with ruff ruff format .             # format
```

`conftest.py` stubs kitty-internal imports (`kittens.tui.handler`) so tests can import `toes.py` outside of kitty. Ruff config is in `pyproject.toml`.

## Installation / manual testing

Copy `toes.py` to `~/.config/kitty/` and add to `kitty.conf`:
```
map ctrl+f kitten toes.py
```
Reload kitty with `ctrl+shift+f5`.

## Architecture (toes.py)

The file follows the kitty kitten protocol with two entry points:
- **`main(args)`** — runs in the overlay window. Reads screen text from stdin (kitty pipes it via `type_of_input="text"`), finds matches, renders the hint overlay, and delegates to `run_input_loop()` for keyboard input.
- **`handle_result(args, answer, target_window_id, boss)`** — runs inside the kitty process after `main()` returns. Copies the selected text to the clipboard.

Key internal sections:
- **`BUILTIN_PATTERNS`** — dict of compiled regexes keyed by pattern name. `_GROUP_EXTRACT_PATTERNS` names patterns where a capture group (not full match) is extracted.
- **`find_matches()`** — scans screen lines against patterns, resolves overlaps (keeps longest), deduplicates by text.
- **`generate_hints()`** — produces prefix-free hint codes from the alphabet using BFS expansion. Single-char when count fits; multi-char otherwise, expanding least-ergonomic chars first.
- **`render_overlay()`** — builds the full ANSI-styled screen buffer with dimmed backdrop, highlighted matches, and hint labels. The main loop re-renders on each keypress.
- **`copy_to_clipboard()`** — OSC 52 first, then tries platform tools (pbcopy, kitten clipboard, xclip, xsel, wl-copy).
- **`read_key()`** — raw terminal key reading from `/dev/tty`.
