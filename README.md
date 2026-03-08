# toes

A [kitty](https://sw.kovidgoyal.net/kitty/) kitten for selecting and copying text from your terminal screen using keyboard hints — inspired by [tmux-fingers](https://github.com/Morantron/tmux-fingers).

Press a hotkey, and toes dims your screen, highlights matching text (URLs, file paths, git SHAs, `git status` files), and overlays letter hints. Type the hint to copy the match to your clipboard.

<!-- TODO: add a screenshot or GIF here -->
<!-- ![toes in action](screenshots/demo.gif) -->

## Installation

Copy `toes.py` to your kitty config directory:

```sh
cp toes.py ~/.config/kitty/
```

Add a keybinding to your `kitty.conf`:

```conf
map ctrl+f kitten toes.py
```

Reload kitty (`ctrl+shift+f5`) or restart it.

## Usage

Press your keybinding (e.g. `ctrl+f`). Toes scans the visible screen for matching patterns and overlays hints like `[a]`, `[s]`, `[d]` next to each match. Type the hint character(s) to copy that text to your clipboard. Press `Escape` to cancel.

## Built-in patterns

| Name | Matches | Example |
|------|---------|---------|
| `url` | HTTP, SSH, git, FTP URLs | `https://example.com/path` |
| `path` | Unix file paths | `/usr/local/bin/foo` |
| `sha` | Git commit SHAs (7-40 hex chars) | `a1b2c3d` |
| `git-status` | Files from `git status` (long and short format) | `modified: src/app.py` or `?? new.txt` |
| `git-diff` | File paths from `git diff` output | `+++ b/src/app.py` |

All patterns are enabled by default.

## Options

Pass options as arguments in your `kitty.conf` mapping:

```conf
map ctrl+f kitten toes.py --patterns=url,path --hint-fg=cyan --alphabet=asdfjkl
```

| Option | Default | Description |
|--------|---------|-------------|
| `--alphabet` | `asdfghjklqwertyuiopzxcvbnm` | Characters used for hint labels (home-row first) |
| `--patterns` | all | Comma-separated list of pattern names to enable |
| `--hint-fg` | `green` | Hint label color (green, red, blue, magenta, cyan, yellow, white) |
| `--highlight-fg` | `yellow` | Matched text color |
| `--no-backdrop` | off | Don't dim non-matched text |

## How it works

Toes is a single-file Python kitten that runs in a kitty overlay window. It reads the current screen content via stdin (using kitty's `type_of_input` mechanism), finds regex matches, generates prefix-free hint codes, renders a styled overlay with ANSI escape sequences, and copies the selected match using OSC 52 (with platform clipboard tool fallbacks).

## Credits

Heavily inspired by [tmux-fingers](https://github.com/Morantron/tmux-fingers) by Morantron. Built for kitty as an alternative to the built-in [hints kitten](https://sw.kovidgoyal.net/kitty/kittens/hints/) with a tmux-fingers-style UX.

## License

MIT
