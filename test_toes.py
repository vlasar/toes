"""Tests for toes.py — pattern matching, hint generation, rendering, and ANSI helpers."""

from toes import (
    ANSI_COLORS,
    Match,
    RenderConfig,
    _filter_hints,
    ansi_highlight_style,
    ansi_hint_style,
    find_matches,
    generate_hints,
    render_overlay,
    strip_ansi,
)

# ---------------------------------------------------------------------------
# strip_ansi
# ---------------------------------------------------------------------------


class TestStripAnsi:
    def test_plain_text(self):
        assert strip_ansi("hello world") == "hello world"

    def test_removes_color_codes(self):
        assert strip_ansi("\x1b[31mred\x1b[0m") == "red"

    def test_removes_bold_and_dim(self):
        assert strip_ansi("\x1b[1mbold\x1b[2mdim\x1b[0m") == "bolddim"

    def test_removes_osc_sequences(self):
        assert strip_ansi("\x1b]8;id=link;https://example.com\x07text\x1b]8;;\x07") == "text"

    def test_empty_string(self):
        assert strip_ansi("") == ""


# ---------------------------------------------------------------------------
# find_matches — URL pattern
# ---------------------------------------------------------------------------


class TestFindMatchesUrl:
    def test_http_url(self):
        matches = find_matches(["visit https://example.com/path today"], ["url"])
        assert len(matches) == 1
        assert matches[0].text == "https://example.com/path"

    def test_ssh_url(self):
        matches = find_matches(["git@github.com:user/repo.git"], ["url"])
        assert len(matches) == 1
        assert matches[0].text == "git@github.com:user/repo.git"

    def test_no_url(self):
        matches = find_matches(["just plain text here"], ["url"])
        assert len(matches) == 0


# ---------------------------------------------------------------------------
# find_matches — path pattern
# ---------------------------------------------------------------------------


class TestFindMatchesPath:
    def test_absolute_path(self):
        matches = find_matches(["/usr/local/bin/foo"], ["path"])
        assert len(matches) == 1
        assert matches[0].text == "/usr/local/bin/foo"

    def test_home_relative_path(self):
        matches = find_matches(["open ~/Documents/file.txt"], ["path"])
        assert len(matches) == 1
        assert matches[0].text == "~/Documents/file.txt"

    def test_relative_path(self):
        matches = find_matches(["edit ./src/app.py"], ["path"])
        assert len(matches) == 1
        assert matches[0].text == "./src/app.py"

    def test_dotdot_path(self):
        matches = find_matches(["see ../lib/utils.py"], ["path"])
        assert len(matches) == 1
        assert matches[0].text == "../lib/utils.py"


# ---------------------------------------------------------------------------
# find_matches — SHA pattern
# ---------------------------------------------------------------------------


class TestFindMatchesSha:
    def test_short_sha(self):
        matches = find_matches(["commit a1b2c3d fixed the bug"], ["sha"])
        assert len(matches) == 1
        assert matches[0].text == "a1b2c3d"

    def test_full_sha(self):
        sha = "a" * 40
        matches = find_matches([f"commit {sha}"], ["sha"])
        assert len(matches) == 1
        assert matches[0].text == sha

    def test_too_short_not_matched(self):
        matches = find_matches(["abc123 is not a sha"], ["sha"])
        assert len(matches) == 0

    def test_uppercase_hex_not_matched(self):
        # SHA pattern only matches lowercase
        matches = find_matches(["ABCDEF1 not a sha"], ["sha"])
        assert len(matches) == 0


# ---------------------------------------------------------------------------
# find_matches — git-status pattern
# ---------------------------------------------------------------------------


class TestFindMatchesGitStatus:
    def test_long_format_modified(self):
        matches = find_matches(["	modified:   src/app.py"], ["git-status"])
        assert len(matches) == 1
        assert matches[0].text == "src/app.py"

    def test_long_format_new_file(self):
        matches = find_matches(["	new file:   README.md"], ["git-status"])
        assert len(matches) == 1
        assert matches[0].text == "README.md"

    def test_long_format_deleted(self):
        matches = find_matches(["	deleted:    old.txt"], ["git-status"])
        assert len(matches) == 1
        assert matches[0].text == "old.txt"

    def test_short_format_modified(self):
        matches = find_matches(["M  src/foo.py"], ["git-status"])
        assert len(matches) == 1
        assert matches[0].text == "src/foo.py"

    def test_short_format_untracked(self):
        matches = find_matches(["?? new.txt"], ["git-status"])
        assert len(matches) == 1
        assert matches[0].text == "new.txt"


# ---------------------------------------------------------------------------
# find_matches — git-diff pattern
# ---------------------------------------------------------------------------


class TestFindMatchesGitDiff:
    def test_plus_prefix(self):
        matches = find_matches(["+++ b/src/app.py"], ["git-diff"])
        assert len(matches) == 1
        assert matches[0].text == "src/app.py"

    def test_minus_prefix(self):
        matches = find_matches(["--- a/src/app.py"], ["git-diff"])
        assert len(matches) == 1
        assert matches[0].text == "src/app.py"


# ---------------------------------------------------------------------------
# find_matches — overlap resolution and dedup
# ---------------------------------------------------------------------------


class TestFindMatchesOverlap:
    def test_overlapping_keeps_longer(self):
        # A URL contains a path; the URL is longer and should win
        matches = find_matches(["see https://example.com/path/to/file"], ["url", "path"])
        texts = [m.text for m in matches]
        assert "https://example.com/path/to/file" in texts

    def test_multiple_matches_on_same_line(self):
        matches = find_matches(["/foo/bar and /baz/qux"], ["path"])
        assert len(matches) == 2

    def test_strips_trailing_punctuation(self):
        matches = find_matches(["check https://example.com)."], ["url"])
        assert len(matches) == 1
        assert not matches[0].text.endswith(")")
        assert not matches[0].text.endswith(".")

    def test_ansi_codes_ignored(self):
        matches = find_matches(["\x1b[32m/usr/local/bin\x1b[0m"], ["path"])
        assert len(matches) == 1
        assert matches[0].text == "/usr/local/bin"


# ---------------------------------------------------------------------------
# find_matches — multiple patterns
# ---------------------------------------------------------------------------


class TestFindMatchesMultiplePatterns:
    def test_all_patterns(self):
        lines = [
            "url: https://example.com",
            "path: /usr/local/bin",
            "sha: a1b2c3d",
        ]
        matches = find_matches(lines, ["url", "path", "sha"])
        texts = {m.text for m in matches}
        assert "https://example.com" in texts
        assert "/usr/local/bin" in texts
        assert "a1b2c3d" in texts

    def test_empty_lines(self):
        matches = find_matches(["", "", ""], ["url", "path", "sha"])
        assert len(matches) == 0

    def test_unknown_pattern_ignored(self):
        matches = find_matches(["/foo/bar"], ["nonexistent", "path"])
        assert len(matches) == 1


# ---------------------------------------------------------------------------
# generate_hints
# ---------------------------------------------------------------------------


class TestGenerateHints:
    def test_zero(self):
        assert generate_hints(0, "abc") == []

    def test_single_char(self):
        hints = generate_hints(3, "asdf")
        assert hints == ["a", "s", "d"]

    def test_exact_fit(self):
        hints = generate_hints(4, "asdf")
        assert hints == ["a", "s", "d", "f"]

    def test_multi_char_needed(self):
        hints = generate_hints(5, "asd")
        assert len(hints) == 5
        assert len(set(hints)) == 5

    def test_prefix_free(self):
        """No hint should be a prefix of another hint."""
        hints = generate_hints(10, "asdf")
        for i, h1 in enumerate(hints):
            for j, h2 in enumerate(hints):
                if i != j:
                    assert not h2.startswith(h1), f"'{h1}' is a prefix of '{h2}'"

    def test_uses_only_alphabet_chars(self):
        alpha = "xyz"
        hints = generate_hints(8, alpha)
        for h in hints:
            for ch in h:
                assert ch in alpha

    def test_large_count(self):
        hints = generate_hints(50, "asdfghjkl")
        assert len(hints) == 50
        assert len(set(hints)) == 50

    def test_very_small_alphabet(self):
        """Works even with a 2-char alphabet needing many hints."""
        hints = generate_hints(10, "ab")
        assert len(hints) == 10
        assert len(set(hints)) == 10

    def test_shortest_hints_first(self):
        """Shorter hints should come before longer ones."""
        hints = generate_hints(30, "asdfghjkl")
        lengths = [len(h) for h in hints]
        assert lengths == sorted(lengths)

    def test_ergonomic_ordering(self):
        """Most ergonomic (earliest in alphabet) chars stay as single-char hints."""
        hints = generate_hints(10, "asdfghjkl")
        single_char = [h for h in hints if len(h) == 1]
        # The single-char hints should be the first chars of the alphabet
        assert single_char == list("asdfghjk")


# ---------------------------------------------------------------------------
# _filter_hints
# ---------------------------------------------------------------------------


class TestFilterHints:
    def test_empty_typed(self):
        h = {"a": [0], "s": [1]}
        assert _filter_hints(h, "") is h  # returns same object

    def test_filters_by_prefix(self):
        h = {"aa": [0], "ab": [1], "s": [2]}
        result = _filter_hints(h, "a")
        assert set(result.keys()) == {"aa", "ab"}

    def test_no_match(self):
        h = {"a": [0], "s": [1]}
        assert _filter_hints(h, "x") == {}

    def test_exact_match(self):
        h = {"ab": [0], "ac": [1]}
        result = _filter_hints(h, "ab")
        assert result == {"ab": [0]}


# ---------------------------------------------------------------------------
# render_overlay
# ---------------------------------------------------------------------------


class TestRenderOverlay:
    def make_config(self, **kwargs):
        defaults = {"hint_fg": "green", "highlight_fg": "yellow", "backdrop": True}
        defaults.update(kwargs)
        return RenderConfig(**defaults)

    def test_no_matches_dims_lines(self):
        output = render_overlay(
            ["hello world"],
            [],
            {},
            typed="",
            rows=2,
            cols=80,
            config=self.make_config(),
        )
        # Should contain dim escape code
        assert "\x1b[2m" in output

    def test_no_backdrop_no_dim(self):
        output = render_overlay(
            ["hello world"],
            [],
            {},
            typed="",
            rows=2,
            cols=80,
            config=self.make_config(backdrop=False),
        )
        assert "\x1b[2m" not in output

    def test_hint_shown_for_match(self):
        matches = [Match(row=0, col_start=0, col_end=5, text="hello", pattern_name="path")]
        hint_to_match = {"a": [0]}
        output = render_overlay(
            ["hello world"],
            matches,
            hint_to_match,
            typed="",
            rows=2,
            cols=80,
            config=self.make_config(),
        )
        assert "[a]" in output
        assert "hello" in output

    def test_typed_prefix_narrows_hint_display(self):
        matches = [Match(row=0, col_start=0, col_end=5, text="hello", pattern_name="path")]
        hint_to_match = {"ab": [0]}
        output = render_overlay(
            ["hello world"],
            matches,
            hint_to_match,
            typed="a",
            rows=2,
            cols=80,
            config=self.make_config(),
        )
        # After typing "a", only the remaining "b" should show in the hint
        assert "[b]" in output

    def test_status_line_present(self):
        output = render_overlay(
            ["hello"],
            [],
            {},
            typed="",
            rows=2,
            cols=40,
            config=self.make_config(),
        )
        assert "toes:" in output
        assert "ESC" in output

    def test_typed_shown_in_status(self):
        output = render_overlay(
            ["hello"],
            [],
            {},
            typed="ab",
            rows=2,
            cols=40,
            config=self.make_config(),
        )
        assert "'ab'" in output


# ---------------------------------------------------------------------------
# ANSI style helpers
# ---------------------------------------------------------------------------


class TestAnsiHelpers:
    def test_hint_style_default(self):
        s = ansi_hint_style()
        assert s == "\x1b[1;32m"  # bold green

    def test_hint_style_custom(self):
        s = ansi_hint_style("cyan")
        assert s == f"\x1b[1;{ANSI_COLORS['cyan']}m"

    def test_highlight_style_default(self):
        s = ansi_highlight_style()
        assert s == "\x1b[33m"  # yellow

    def test_highlight_style_unknown_color(self):
        s = ansi_highlight_style("nonexistent")
        assert s == "\x1b[33m"  # falls back to yellow default
