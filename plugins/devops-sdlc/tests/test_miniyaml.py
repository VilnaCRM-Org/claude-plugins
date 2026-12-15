"""Reader and writer tests for the YAML subset (Stories 1.1, 1.2 and 1.3)."""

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


class FlowTests(unittest.TestCase):
    def test_flow_equals_json(self):
        text = "a: {b: 1, c: [x, y], d: {e: null}}\nf: [1, 2.5, true, ~, 'q', \"r\"]\n"
        self.assertEqual(
            miniyaml.loads(text),
            {
                "a": {"b": 1, "c": ["x", "y"], "d": {"e": None}},
                "f": [1, 2.5, True, None, "q", "r"],
            },
        )

    def test_top_level_and_sequence_items(self):
        self.assertEqual(
            miniyaml.loads("{a: 1, b: [x, y]}\n"), {"a": 1, "b": ["x", "y"]}
        )
        self.assertEqual(
            miniyaml.loads("- [1, [2]]\n- {a: {}}\n"), [[1, [2]], {"a": {}}]
        )
        self.assertEqual(miniyaml.loads("a:\n  [1, 2]\n"), {"a": [1, 2]})

    def test_empty_collections_and_trailing_commas(self):
        self.assertEqual(
            miniyaml.loads("a: []\nb: {}\nc: [ ]\nd: { }\n"),
            {"a": [], "b": {}, "c": [], "d": {}},
        )
        self.assertEqual(
            miniyaml.loads("a: [1, 2, ]\nb: {x: 1, }\n"), {"a": [1, 2], "b": {"x": 1}}
        )

    def test_embedded_colons_quotes_and_hashes(self):
        text = (
            'a: {image: \'nginx:1.2\', url: http://x:80/p, q: "say \\"hi\\"",'
            " \"k: v\": 'it''s', 'h #1': x#y}\n"
        )
        self.assertEqual(
            miniyaml.loads(text),
            {
                "a": {
                    "image": "nginx:1.2",
                    "url": "http://x:80/p",
                    "q": 'say "hi"',
                    "k: v": "it's",
                    "h #1": "x#y",
                }
            },
        )
        self.assertEqual(miniyaml.loads("a: [x, y] # comment\n"), {"a": ["x", "y"]})

    def test_keys_are_strings_and_valueless_keys_are_null(self):
        self.assertEqual(
            miniyaml.loads("a: {1: x, y, z:}\n"),
            {"a": {"1": "x", "y": None, "z": None}},
        )
        self.assertEqual(miniyaml.loads("a: {'k':1}\n"), {"a": {"k": 1}})

    def test_whitespace_inside_flow(self):
        self.assertEqual(
            miniyaml.loads("a: [ 1 ,\t2 , { b : c } ]\n"), {"a": [1, 2, {"b": "c"}]}
        )

    def test_flow_errors(self):
        assert_error = ErrorTests.assert_error
        case = unittest.TestCase()
        for text, fragment in (
            ("a: [1, 2\n", "unterminated flow collection"),
            ("a: [1,\n", "unterminated flow collection"),
            ("a: {b: 1\n", "unterminated flow collection"),
            ("a: {b:\n", "unterminated flow collection"),
            ("a: [x {y}]\n", "expected ',' or ']'"),
            ("a: {b: 1 c: 2}\n", "expected ',' or '}'"),
            ("a: [1,, 2]\n", "empty entry"),
            ("a: [,]\n", "empty entry"),
            ("a: [1] x\n", "unexpected text"),
            ("a: [1]]\n", "unexpected text"),
            ("a: {b: 1, b: 2}\n", "duplicate mapping key 'b'"),
            ("a: [&x 1]\n", "anchor"),
            ("a: [*x]\n", "alias"),
            ("a: [!t 1]\n", "tag"),
            ("a: {&x k: 1}\n", "anchor"),
            ("a: [|]\n", "literal block scalar"),
            ("a: [k: v]\n", "expected ',' or ']'"),
            ("a: {[x]: 1}\n", "flow collection as a mapping key"),
            ("a: {{x: 1}: 2}\n", "flow collection as a mapping key"),
            ("a: ['x]\n", "single-quoted"),
            ('a: ["x]\n', "double-quoted"),
            ('a: ["x"y]\n', "expected ',' or ']'"),
            ("a: [x: ]\n", "expected ',' or ']'"),
        ):
            with self.subTest(text=text):
                assert_error(case, text, 1, fragment)

    def test_flow_nesting_limit(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads("a: " + "[" * 200 + "]" * 200 + "\n")
        self.assertIn("nesting deeper than 64", str(caught.exception))
        value = miniyaml.loads("a: " + "[" * 60 + "]" * 60 + "\n")["a"]
        for _ in range(59):
            value = value[0]
        self.assertEqual(value, [])

    def test_multi_line_flow_is_refused(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads("a: [1,\n  2]\n")
        self.assertEqual(caught.exception.line, 1)


class BlockScalarTests(unittest.TestCase):
    def load(self, text: str):
        return miniyaml.loads(text)

    def test_literal_chomping(self):
        text = "a: |\n  x\n  y\n\nb: |-\n  x\n\n\nc: |+\n  x\n\n\nd: |\n  x\n\n\ne: 1\n"
        self.assertEqual(
            self.load(text),
            {"a": "x\ny\n", "b": "x", "c": "x\n\n\n", "d": "x\n", "e": 1},
        )

    def test_literal_keeps_colons_quotes_hashes_and_indentation(self):
        text = "a: |\n  k: 'v' # not a comment\n    deeper: \"q\"\n  - item\n  \ttab\n"
        self.assertEqual(
            self.load(text),
            {"a": "k: 'v' # not a comment\n  deeper: \"q\"\n- item\n\ttab\n"},
        )

    def test_folded(self):
        text = (
            "a: >\n  one\n  two\n\n  three\n\n\n  four\nb: >-\n  x\n    more\n  y\n"
            "c: >+\n  x\n\nd: >\n\n  lead\n    deep\n\n  tail\n"
        )
        self.assertEqual(
            self.load(text),
            {
                "a": "one two\nthree\n\nfour\n",
                "b": "x\n  more\ny",
                "c": "x\n\n",
                "d": "\nlead\n  deep\n\ntail\n",
            },
        )

    def test_folded_more_indented_after_text(self):
        self.assertEqual(self.load("a: >\n  x\n\n    y\n  z\n"), {"a": "x\n\n  y\nz\n"})
        self.assertEqual(
            self.load("a: >\n    y\n  z\n".replace("    y", "  y")), {"a": "y z\n"}
        )

    def test_text_without_a_final_line_break(self):
        self.assertEqual(self.load("a: 1"), {"a": 1})
        self.assertEqual(self.load("a: |\n  x"), {"a": "x\n"})

    def test_empty_blocks(self):
        self.assertEqual(
            self.load("a: |\nb: >-\nc: |+\n\nd: |\n\n"),
            {"a": "", "b": "", "c": "\n", "d": ""},
        )
        self.assertEqual(self.load("a: |\n"), {"a": ""})
        self.assertEqual(self.load("a: |+\n"), {"a": ""})

    def test_indentation_indicator(self):
        text = "a: |2\n    x\n  y\nb: |1-\n  z\n"
        self.assertEqual(self.load(text), {"a": "  x\ny\n", "b": " z"})
        self.assertEqual(self.load("a: |-2\n   x\n"), {"a": " x"})

    def test_header_comment_and_trailing_comment_lines(self):
        text = "a: | # keep\n  x\n# end\nb: 1\n"
        self.assertEqual(self.load(text), {"a": "x\n", "b": 1})

    def test_block_ends_on_dedent_and_keeps_following_keys(self):
        text = "a:\n  b: |\n    x\n  c: 2\nd: 3\n"
        self.assertEqual(self.load(text), {"a": {"b": "x\n", "c": 2}, "d": 3})

    def test_block_in_sequences(self):
        text = (
            "- |\n  one\n- k: >\n    two\n    three\n  m: 1\n"
            "- - |-\n    four\n-\n  z: |\n    five\n"
        )
        self.assertEqual(
            self.load(text),
            ["one\n", {"k": "two three\n", "m": 1}, ["four"], {"z": "five\n"}],
        )

    def test_item_content_must_be_indented_past_the_key(self):
        self.assertEqual(self.load("a:\n- |\n x\nb: 1\n"), {"a": ["x\n"], "b": 1})
        self.assert_refused("- k: |\n  x\n")

    def assert_refused(self, text: str):
        with self.assertRaises(miniyaml.YamlError):
            miniyaml.loads(text)

    def test_top_level_block_scalar(self):
        self.assertEqual(self.load("|\n  x\n  y\n"), "x\ny\n")
        self.assertEqual(self.load(">-\nx\ny\n"), "x y")

    def test_stream_boundary_ends_a_top_level_block(self):
        self.assertEqual(
            miniyaml.loads_all("|\nx\n---\ny: 1\n--- # c\n|\nz\n"),
            ["x\n", {"y": 1}, "z\n"],
        )
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads_all("|\nx\n...\n")
        self.assertEqual(caught.exception.line, 3)

    def test_crlf_in_blocks(self):
        self.assertEqual(
            self.load("a: |\r\n  x\r\n  y\r\nb: 1\r\n"), {"a": "x\ny\n", "b": 1}
        )

    def test_line_numbers_after_a_block(self):
        with self.assertRaises(miniyaml.YamlError) as caught:
            miniyaml.loads("a: |\n  x\n  y\nb: 1\nb: 2\n")
        self.assertEqual(caught.exception.line, 5)

    def test_block_content_is_not_tokenized(self):
        text = "a: |\n\ttab\n  x\n"
        with self.assertRaises(miniyaml.YamlError):
            miniyaml.loads(text)
        self.assertEqual(
            self.load("a: |\n  &x *y !z ? - [ { ---\n"), {"a": "&x *y !z ? - [ { ---\n"}
        )

    def test_pipe_in_plain_and_quoted_values(self):
        self.assertEqual(
            self.load("a: x | y\nb: '|'\nc: \"a: |\"\nd: p|\n"),
            {"a": "x | y", "b": "|", "c": "a: |", "d": "p|"},
        )


class CorpusTests(unittest.TestCase):
    EXPECTED = (
        "clusteranalysistemplate",
        "clusterimagepolicy",
        "configmap",
        "hpa",
        "networkpolicy",
        "pdb",
        "rollout",
        "servicemonitor",
    )

    def test_corpus_holds_every_kind(self):
        found = sorted(path.stem for path in (FIXTURES / "rendered").glob("*.yaml"))
        self.assertEqual(found, list(self.EXPECTED))

    def test_every_document_matches_its_golden_json(self):
        for name in self.EXPECTED:
            with self.subTest(name=name):
                documents = miniyaml.loads_all(fixture(f"rendered/{name}.yaml"))
                golden = json.loads(fixture(f"rendered/{name}.json"))
                self.assertTrue(documents)
                self.assertEqual(len(documents), len(golden))
                self.assertEqual(
                    json.dumps(documents, sort_keys=True),
                    json.dumps(golden, sort_keys=True),
                )

    def test_configmap_script_survives_exactly(self):
        script = miniyaml.loads(fixture("rendered/configmap.yaml"))["data"][
            "entrypoint.sh"
        ]
        self.assertTrue(script.startswith("#!/bin/sh\n# Wait"))
        self.assertIn('echo "error: DATABASE_URL is not set" >&2\n', script)
        self.assertIn("echo 'waiting: attempt '\"$attempt\"\n", script)
        self.assertTrue(script.endswith("esac\n"))

    def test_rollout_flow_values(self):
        rollout = miniyaml.loads(fixture("rendered/rollout.yaml"))
        container = rollout["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["args"], [])
        self.assertEqual(container["ports"][0]["containerPort"], 8080)
        self.assertEqual(
            container["securityContext"]["capabilities"], {"drop": ["ALL"]}
        )
        self.assertEqual(
            rollout["spec"]["strategy"]["canary"]["steps"][4], {"pause": {}}
        )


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

    def test_malformed_block_scalar_headers_are_named(self):
        self.assert_error("a: |text\n", 1, "literal block scalar")
        self.assert_error("a: > x\n", 1, "folded block scalar")
        self.assert_error("a: |0\n  x\n", 1, "literal block scalar")
        self.assert_error("- |--\n  x\n", 1, "literal block scalar")

    def test_merge_key_is_named(self):
        self.assert_error("a: &x {b: 1}\nc:\n  <<: *x\n", 1, "anchor")
        self.assert_error("c:\n  <<: {b: 1}\n", 2, "merge key")
        self.assert_error("- <<: x\n", 1, "merge key")
        self.assert_error("a: {<<: x}\n", 1, "merge key")
        self.assertEqual(miniyaml.loads("'<<': 1\n"), {"<<": 1})
        self.assertEqual(miniyaml.loads('"<<": 2\n'), {"<<": 2})
        self.assert_error("a: <<\n", 1, "merge key")
        self.assert_error("a: [<<]\n", 1, "merge key")
        self.assertEqual(miniyaml.loads("a: '<<'\n"), {"a": "<<"})

    def test_block_entry_in_flow_is_refused(self):
        for text in ("a: [- y]\n", "a: [-]\n", "a: {b: - y}\n"):
            with self.subTest(text=text):
                self.assert_error(text, 1, "flow collection")
        self.assertEqual(miniyaml.loads("a: [-y, -1]\n"), {"a": ["-y", -1]})

    def test_sequence_on_the_line_of_its_key_is_named(self):
        self.assert_error("a: - x\n", 1, "block sequence")
        self.assert_error("b: 1\na: -\n", 2, "block sequence")
        self.assert_error("- k: - x\n", 1, "block sequence")
        self.assert_error("a:\n  b: - x\n", 2, "block sequence")
        self.assertEqual(miniyaml.loads("a: - x\n".replace("- x", "-x")), {"a": "-x"})
        self.assertEqual(miniyaml.loads("- - x\n"), [["x"]])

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


SAMPLE = {
    "name": "demo",
    "flags": {"on": True, "off": False, "none": None},
    "numbers": [7, 0.3, 0.001, -2],
    "items": [{"id": "a", "tags": ["x", "y"]}, {"id": "b", "tags": []}],
    "empty": {},
    "nested": [[1, 2], [3, [4]]],
}


class WriterTests(unittest.TestCase):
    def test_output_is_byte_identical_and_ordered(self):
        first = miniyaml.dumps(SAMPLE)
        self.assertEqual(first, miniyaml.dumps(SAMPLE))
        self.assertEqual(miniyaml.loads(first), SAMPLE)
        self.assertEqual(list(miniyaml.loads(first)), list(SAMPLE))
        self.assertTrue(first.endswith("\n") and not first.endswith("\n\n"))
        self.assertEqual(
            first.splitlines()[:5],
            ["name: demo", "flags:", '  "on": true', '  "off": false', "  none: null"],
        )

    def test_sequence_of_mappings_starts_on_the_dash_line(self):
        text = miniyaml.dumps({"a": [{"b": 1, "c": 2}, [1, 2]]})
        self.assertEqual(text, "a:\n  - b: 1\n    c: 2\n  - - 1\n    - 2\n")

    def test_top_level_shapes(self):
        for value, text in (
            ({}, "{}\n"),
            ([], "[]\n"),
            ("plain", "plain\n"),
            (5, "5\n"),
            (None, "null\n"),
            ([1, "a"], "- 1\n- a\n"),
            ((1, 2), "- 1\n- 2\n"),
        ):
            with self.subTest(value=value):
                self.assertEqual(miniyaml.dumps(value), text)
        self.assertEqual(miniyaml.loads(miniyaml.dumps({})), {})
        self.assertEqual(miniyaml.loads(miniyaml.dumps([])), [])

    def test_empty_containers_and_tuples_inline(self):
        text = miniyaml.dumps({"a": {}, "b": [], "c": (), "d": (1,)})
        self.assertEqual(text, "a: {}\nb: []\nc: []\nd:\n  - 1\n")

    def test_numbers_dump_unquoted(self):
        text = miniyaml.dumps([0.001, 0.3, 7, 1.0, 1e-7, 1e22, -0.5])
        lines = text.splitlines()
        self.assertEqual(lines[:3], ["- 0.001", "- 0.3", "- 7"])
        self.assertEqual(lines[3], "- 1.0")
        self.assertEqual(lines[4], "- 0.0000001")
        self.assertEqual(lines[5], "- 10000000000000000000000.0")
        loaded = miniyaml.loads(text)
        self.assertEqual(loaded, [0.001, 0.3, 7, 1.0, 1e-7, 1e22, -0.5])
        self.assertIsInstance(loaded[2], int)
        self.assertIsInstance(loaded[3], float)

    def test_lookalike_strings_are_quoted_and_round_trip(self):
        values = [
            "",
            "a: b",
            "a:b",
            "x #y",
            "#x",
            "-x",
            "- x",
            "yes",
            "No",
            "null",
            "~",
            "true",
            "False",
            "ON",
            "7",
            "-7",
            "+3",
            "0.3",
            ".5",
            "1.",
            "...",
            "---",
            " lead",
            "trail ",
            "a\nb",
            "tab\tx",
            'q"uote',
            "it's",
            "back\\slash",
            "\x00\x01\x7f\x85",
            "\u2028\ufeff",
            "\ud800",
            "[a]",
            "{a}",
            "*a",
            "&a",
            "!a",
            "%YAML",
            "|",
            ">",
            "é",
        ]
        text = miniyaml.dumps(values)
        for line in text.splitlines():
            self.assertTrue(line.startswith('- "'), line)
        self.assertEqual(miniyaml.loads(text), values)

    def test_plain_strings_stay_plain(self):
        values = [
            "abc",
            "a b",
            "a-b",
            "1.2.3",
            "1e3",
            "path/to/x.yml",
            ".github/x",
            "k=v",
        ]
        text = miniyaml.dumps(values)
        self.assertEqual(text, "".join(f"- {value}\n" for value in values))
        self.assertEqual(miniyaml.loads(text), values)

    def test_keys_are_quoted_when_needed(self):
        data = {"": 1, "true": 2, "7": 3, "a: b": 4, "plain key": 5, "k": {"null": []}}
        text = miniyaml.dumps(data)
        self.assertIn('"": 1', text)
        self.assertIn('"true": 2', text)
        self.assertIn('"7": 3', text)
        self.assertIn("plain key: 5", text)
        self.assertEqual(miniyaml.loads(text), data)

    def test_bool_is_not_written_as_a_number(self):
        self.assertEqual(
            miniyaml.dumps([True, 1, False, 0]), "- true\n- 1\n- false\n- 0\n"
        )

    def test_profile_fixture_round_trips(self):
        loaded = miniyaml.loads(fixture("profile.yml"))
        self.assertEqual(miniyaml.loads(miniyaml.dumps(loaded)), loaded)
        self.assertEqual(
            miniyaml.dumps(loaded),
            miniyaml.dumps(miniyaml.loads(miniyaml.dumps(loaded))),
        )

    def test_unsupported_values_name_their_path(self):
        cases = (
            ({"a": {1, 2}}, "$.a", "set"),
            ({"a": [1, b"x"]}, "$.a[1]", "bytes"),
            ({"a": {"b": [float("nan")]}}, "$.a.b[0]", "non-finite"),
            ([float("inf")], "$[0]", "non-finite"),
            ({"a": -float("inf")}, "$.a", "non-finite"),
            ({"a": object()}, "$.a", "object"),
            ({"a": {3: "x"}}, "$.a.3", "not a string"),
            ({None: 1}, "$.None", "not a string"),
        )
        for value, path, word in cases:
            with self.subTest(path=path):
                with self.assertRaises(TypeError) as caught:
                    miniyaml.dumps(value)
                self.assertIn(path, str(caught.exception))
                self.assertIn(word, str(caught.exception))

    def test_deep_nesting_is_refused(self):
        deep_map: object = 1
        deep_seq: object = 1
        for _ in range(miniyaml.MAX_DEPTH + 1):
            deep_map = {"k": deep_map}
            deep_seq = [deep_seq]
        for value in (deep_map, deep_seq):
            with self.assertRaises(ValueError) as caught:
                miniyaml.dumps(value)
            self.assertIn("nesting deeper", str(caught.exception))
        fine: object = 1
        for _ in range(miniyaml.MAX_DEPTH - 1):
            fine = {"k": fine}
        self.assertEqual(miniyaml.loads(miniyaml.dumps(fine)), fine)

    def test_dumps_is_exported(self):
        self.assertIn("dumps", miniyaml.__all__)
