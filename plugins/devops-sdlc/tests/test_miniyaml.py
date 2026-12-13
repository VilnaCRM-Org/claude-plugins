"""Reader tests for the block-style YAML subset (Story 1.1)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import miniyaml  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures" / "yaml"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class ReaderStructureTests(unittest.TestCase):
    def test_profile_fixture_matches_golden_json(self):
        golden = json.loads(fixture("profile.json"))
        self.assertEqual(miniyaml.loads(fixture("profile.yml")), golden)

    def test_scalar_types(self):
        loaded = miniyaml.loads(
            "a: true\nb: false\nc: null\nd: 12\ne: -3\nf: 0.001\ng: 0.3\n"
            "h: 007\ni: 1e3\nj: .inf\nk: .nan\nl: 1.\nm: True\nn: ~\no: 0\n"
            "p: .5\nq: -.5\nr: +3\ns: '~'\n"
        )
        self.assertIs(loaded["a"], True)
        self.assertIs(loaded["b"], False)
        self.assertIsNone(loaded["c"])
        self.assertEqual((loaded["d"], loaded["e"], loaded["o"]), (12, -3, 0))
        self.assertIsInstance(loaded["d"], int)
        self.assertEqual((loaded["f"], loaded["g"]), (0.001, 0.3))
        self.assertIsInstance(loaded["f"], float)
        self.assertLess(loaded["f"], loaded["g"])
        for key in "hijkm":
            self.assertIsInstance(loaded[key], str, key)
        self.assertEqual(loaded["l"], 1.0)
        self.assertIsNone(loaded["n"])
        self.assertEqual((loaded["p"], loaded["q"], loaded["r"]), (0.5, -0.5, 3))
        self.assertEqual(loaded["s"], "~")

    def test_quoted_scalars_stay_strings(self):
        loaded = miniyaml.loads("a: 'true'\nb: \"12\"\nc: ''\nd: \"\"\n")
        self.assertEqual(loaded, {"a": "true", "b": "12", "c": "", "d": ""})

    def test_double_quote_escapes(self):
        text = r'a: "x\n\t\r\0\"\\\/\ \x41\u00e9"' + "\n"
        self.assertEqual(miniyaml.loads(text), {"a": 'x\n\t\r\0"\\/ A\u00e9'})

    def test_single_quote_doubling(self):
        self.assertEqual(miniyaml.loads("a: 'it''s'\n"), {"a": "it's"})

    def test_quotes_inside_plain_scalars(self):
        loaded = miniyaml.loads('a: it\'s fine\nb: say "hi"\n')
        self.assertEqual(loaded, {"a": "it's fine", "b": 'say "hi"'})

    def test_comments(self):
        text = "# top\na: 1 # trailing\n   # indented comment\nb: x#y\nc: '#'\n"
        self.assertEqual(miniyaml.loads(text), {"a": 1, "b": "x#y", "c": "#"})

    def test_quoted_value_with_hash_after_unterminated_text(self):
        with self.assertRaises(miniyaml.YamlError):
            miniyaml.loads("a: 'open # not a comment\n")

    def test_quoted_keys_with_colons(self):
        loaded = miniyaml.loads("'a: b': 1\n\"c: d\": 2\n")
        self.assertEqual(loaded, {"a: b": 1, "c: d": 2})

    def test_colon_without_space_is_plain(self):
        self.assertEqual(miniyaml.loads("a: b:c\n"), {"a": "b:c"})

    def test_key_with_empty_value_is_null(self):
        self.assertEqual(
            miniyaml.loads("a:\nb:\n  c:\n"), {"a": None, "b": {"c": None}}
        )

    def test_key_value_then_dedent_is_null(self):
        self.assertEqual(miniyaml.loads("a:\n  b:\nc: 1\n"), {"a": {"b": None}, "c": 1})

    def test_sequences(self):
        text = "- 1\n- a: 1\n  b: 2\n- - x\n  - y\n-\n- 'q'\n-\n  k: v\n"
        self.assertEqual(
            miniyaml.loads(text),
            [1, {"a": 1, "b": 2}, ["x", "y"], None, "q", {"k": "v"}],
        )

    def test_same_indent_sequence_under_key(self):
        text = "a:\n- 1\n- 2\nb: 3\n"
        self.assertEqual(miniyaml.loads(text), {"a": [1, 2], "b": 3})

    def test_key_followed_by_same_indent_non_item_is_null(self):
        self.assertEqual(miniyaml.loads("a:\nb: 1\n"), {"a": None, "b": 1})

    def test_nested_sequence_of_mappings(self):
        text = "a:\n  - b:\n      - c: 1\n    d: 2\n  - e: 3\n"
        self.assertEqual(
            miniyaml.loads(text),
            {"a": [{"b": [{"c": 1}], "d": 2}, {"e": 3}]},
        )

    def test_top_level_scalar_and_empty(self):
        self.assertEqual(miniyaml.loads("42\n"), 42)
        self.assertEqual(miniyaml.loads("  hello  \n"), "hello")
        self.assertIsNone(miniyaml.loads(""))
        self.assertIsNone(miniyaml.loads("# only a comment\n\n"))

    def test_crlf_and_trailing_blanks(self):
        self.assertEqual(miniyaml.loads("a: 1  \r\nb: 2\r\n"), {"a": 1, "b": 2})

    def test_dash_prefixed_plain_is_scalar(self):
        self.assertEqual(miniyaml.loads("a: -x\nb: --\n"), {"a": "-x", "b": "--"})

    def test_text_that_is_dashes_marker_lookalike(self):
        self.assertEqual(miniyaml.loads("a: 1\n---a: 2\n"), {"a": 1, "---a": 2})


class DocumentTests(unittest.TestCase):
    def test_loads_all_skips_empty_documents(self):
        self.assertEqual(
            miniyaml.loads_all(fixture("stream.yml")),
            [{"one": 1}, {"two": 2}, ["three"]],
        )

    def test_marker_with_comment_and_tab(self):
        self.assertEqual(
            miniyaml.loads_all("--- # first\na: 1\n---\t# second\nb: 2\n"),
            [{"a": 1}, {"b": 2}],
        )

    def test_empty_stream(self):
        self.assertEqual(miniyaml.loads_all(""), [])
        self.assertEqual(miniyaml.loads_all("---\n---\n"), [])

    def test_loads_accepts_one_leading_marker(self):
        self.assertEqual(miniyaml.loads("---\na: 1\n"), {"a": 1})

    def test_loads_refuses_several_documents(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads("a: 1\n---\nb: 2\n")
        self.assertEqual(caught.exception.line, 3)
        self.assertIn("loads_all", str(caught.exception))

    def test_content_after_marker_is_refused(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads_all("a: 1\n--- b: 2\n")
        self.assertEqual(caught.exception.line, 2)
        self.assertIn("document start marker", str(caught.exception))

    def test_line_numbers_are_global_across_documents(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads_all("a: 1\n---\nb: 2\nb: 3\n")
        self.assertEqual(caught.exception.line, 4)


class ErrorTests(unittest.TestCase):
    def assert_error(self, text: str, line: int, fragment: str):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads(text)
        self.assertEqual(caught.exception.line, line, str(caught.exception))
        self.assertIn(fragment, str(caught.exception))
        self.assertTrue(str(caught.exception).startswith(f"line {line}: "))

    def test_error_is_a_value_error(self):
        self.assertTrue(issubclass(miniyaml.YamlError, ValueError))

    def test_tab_after_colon_is_a_separator(self):
        self.assertEqual(miniyaml.loads("a:\tb\n"), {"a": "b"})

    def test_tab_indentation_fixture(self):
        self.assert_error(fixture("bad_tab.yml"), 2, "tab")

    def test_tab_after_spaces(self):
        self.assert_error("a:\n  \tb: 1\n", 2, "tab")

    def test_duplicate_key_fixture(self):
        self.assert_error(fixture("bad_duplicate.yml"), 3, "duplicate mapping key")

    def test_duplicate_key_in_sequence_mapping(self):
        self.assert_error("- a: 1\n  a: 2\n", 2, "duplicate mapping key 'a'")

    def test_inconsistent_indentation_fixture(self):
        self.assert_error(fixture("bad_indent.yml"), 3, "indentation")

    def test_over_indented_key_in_mapping(self):
        self.assert_error("a: 1\n  b: 2\n", 2, "indentation")

    def test_over_indented_sequence_item(self):
        self.assert_error("- a\n  - b\n", 2, "indentation")

    def test_deeper_non_item_after_sequence(self):
        self.assert_error("a:\n  - x\n    y\n", 3, "indentation")

    def test_mixed_sequence_and_mapping(self):
        self.assert_error("a: 1\n- b\n", 2, "mapping")

    def test_mixed_mapping_after_sequence(self):
        self.assert_error("- a\nb: 1\n", 2, "indentation")

    def test_scalar_followed_by_more_lines(self):
        self.assert_error("hello\nworld\n", 2, "indentation")

    def test_nested_mapping_on_one_line(self):
        self.assert_error("a: b: c\n", 1, "mapping value not allowed")

    def test_empty_key(self):
        self.assert_error(": 1\n", 1, "empty mapping key")

    def test_unterminated_quotes(self):
        self.assert_error("a: 'open\n", 1, "single-quoted")
        self.assert_error('a: "open\n', 1, "double-quoted")
        self.assert_error("a: 'x' y\n", 1, "single-quoted")
        self.assert_error("'open: 1\n", 1, "single-quoted")
        self.assert_error('"open: 1\n', 1, "double-quoted")

    def test_unknown_escape(self):
        self.assert_error('a: "\\q"\n', 1, "unknown escape")
        self.assert_error('a: "\\x"\n', 1, "unknown escape")
        self.assert_error('a: "\\u12"\n', 1, "unknown escape")

    def test_backslash_before_closing_quote(self):
        self.assert_error('a: "x\\"\n', 1, "double-quoted")

    def test_anchors_aliases_tags_and_complex_keys_are_named(self):
        self.assert_error("a: &x 1\n", 1, "anchor")
        self.assert_error("a: *x\n", 1, "alias")
        self.assert_error("a: !tag 1\n", 1, "tag")
        self.assert_error("&x a: 1\n", 1, "anchor")
        self.assert_error("? a\n", 1, "complex mapping key")
        self.assert_error("a: 1\n? b\n", 2, "complex mapping key")
        self.assert_error("- !t x\n", 1, "tag")
        self.assertEqual(miniyaml.loads("a: b?c\nd: ?x\n"), {"a": "b?c", "d": "?x"})

    def test_flow_and_block_scalars_are_named(self):
        self.assert_error("a: [1, 2]\n", 1, "flow sequence")
        self.assert_error("a: {b: 1}\n", 1, "flow mapping")
        self.assert_error("a: |\n  text\n", 1, "literal block scalar")
        self.assert_error("a: >\n  text\n", 1, "folded block scalar")
        self.assert_error("{a: 1}\n", 1, "flow mapping")
        self.assert_error("- [1]\n", 1, "flow sequence")

    def test_deep_nesting_is_a_named_error_not_a_recursion_error(self):
        mappings = "".join(f"{' ' * i}k:\n" for i in range(600)) + " " * 600 + "v: 1\n"
        self.assert_error(mappings, 65, "nesting deeper than 64")
        self.assert_error("- " * 1200 + "x\n", 1, "nesting deeper than 64")

    def test_nesting_at_the_limit_still_parses(self):
        text = "".join(f"{' ' * i}k:\n" for i in range(30)) + " " * 30 + "v: 1\n"
        value = miniyaml.loads(text)
        for _ in range(30):
            value = value["k"]
        self.assertEqual(value, {"v": 1})

    def test_leading_byte_order_mark_is_not_part_of_the_first_key(self):
        self.assertEqual(miniyaml.loads("\ufeffa: 1\n"), {"a": 1})

    def test_document_end_marker_and_directive_are_named(self):
        self.assert_error("a: 1\n...\n", 2, "document end marker")
        self.assert_error("a: 1\n... # end\n", 2, "document end marker")
        self.assert_error("%YAML 1.2\n---\na: 1\n", 1, "directive")
        self.assert_error("%TAG ! tag:x,2000:\na: 1\n", 1, "directive")

    def test_multi_line_plain_scalars_are_named(self):
        self.assert_error("a: foo\n  bar\n", 2, "multi-line plain scalar")
        self.assert_error("- foo\n    bar\n", 2, "multi-line plain scalar")
        self.assert_error("a:\n  foo\n    bar\n", 3, "multi-line plain scalar")

    def test_no_partial_result(self):
        with self.assertRaises(miniyaml.YamlError):
            miniyaml.loads_all("a: 1\n---\nb: 1\nb: 2\n")


class SpecCommandTests(unittest.TestCase):
    def test_story_verification_one_liner(self):
        code = (
            "import sys; sys.path.insert(0, %r); import miniyaml; "
            "assert miniyaml.loads('a:\\n  - b: 1\\n') == {'a': [{'b': 1}]}"
        ) % str(PLUGIN / "scripts")
        subprocess.run([sys.executable, "-I", "-c", code], check=True)


if __name__ == "__main__":
    unittest.main()
