"""Operators and options of the per-agent guard where the shell interprets them (SPEC-0033, ADR-0030)."""
from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "methodology" / "scripts"))

from mthlib import agent_guard  # noqa: E402
from mthlib.agent_guard import Denied, check_bash, denied_operator, unquoted_expansion  # noqa: E402

CATALOG = ROOT / "plugins" / "methodology" / "catalog"
OPERATORS = [">", "$(", "`", "<("]
REVIEWER = {"bash": {"mode": "allowlist", "allow": ["git grep", "git log", "git diff"], "filters": ["grep", "head"],
                     "deny_operators": OPERATORS, "deny_flags": ["--output", "-O"]}}


WORKER = {"bash": {"mode": "denylist", "deny": ["git push", "git commit", "mth"], "deny_operators": OPERATORS[1:]}}


def denied(command: str, rules: dict = REVIEWER) -> bool:
    try:
        check_bash(rules, command)
    except Denied:
        return True
    return False


class QuotedOperatorTests(unittest.TestCase):
    def test_an_operator_that_the_shell_does_not_interpret_is_not_denied(self):
        # verifies: SPEC-0033/AC-01
        for command in ("git grep '>' src", "git grep '$(x)' src", "git grep '`x`' src", "git grep \">\" src",
                        "git grep \\> src", "git log --format='%s > x'", "git log --format=\"%h > %s\"",
                        "git grep \"a<(b\" src", "git grep 'it'\"'\"'s >'"):
            with self.subTest(command=command):
                self.assertIsNone(denied_operator(command, OPERATORS))
                self.assertFalse(denied(command))

    def test_an_operator_the_shell_interprets_is_denied(self):
        # verifies: SPEC-0033/AC-02
        # verifies: SPEC-0033/FM-02
        for command in ("git log > out", "git log >out", "git log>out", "git log 2> err", "git log &> out",
                        "git log >(tee x)", "git log <(x)", "git grep $(id) src", "git grep \"$(id)\" src",
                        "git grep `id` src", "git grep \"`id`\" src", "git grep \"a $(id) b\" src",
                        "git grep '\\'$(id)", "git grep \"\\\\$(id)\" src"):
            with self.subTest(command=command):
                self.assertTrue(denied(command))

    def test_an_escape_in_double_quotes_only_covers_what_it_escapes(self):
        # verifies: SPEC-0033/AC-01
        # verifies: SPEC-0033/AC-02
        self.assertIsNone(denied_operator('git grep "\\$(x)" src', OPERATORS))  # \$ is a literal dollar
        self.assertEqual(denied_operator('git grep "\\a$(x)" src', OPERATORS), "$(")  # \a escapes nothing

    def test_quoting_the_scanner_does_not_model_falls_back_to_the_substring_search(self):
        # verifies: SPEC-0033/AC-02
        # verifies: SPEC-0033/AC-05
        # `$'\\''` is one quote for bash, so these hide an operator from a scanner that pairs the quotes by hand.
        for command in ("echo $'\\'' $(git push --force) #'", "echo $'\\'' > f $'\\''", "echo $\"x\" $(id)",
                        "echo \"${x:-'}\" $(id) '\"", "echo ${x:-\"} `id` \""):
            with self.subTest(command=command):
                self.assertIn(denied_operator(command, OPERATORS), OPERATORS)
                self.assertTrue(denied(command, WORKER))

    def test_unclosed_quotes_fall_back_to_the_substring_search(self):
        # verifies: SPEC-0033/AC-03
        # verifies: SPEC-0033/FM-01
        for command in ("git grep 'a > b", "git grep \"a > b", "git log \"$(id)", "git grep '>"):
            with self.subTest(command=command):
                self.assertIn(denied_operator(command, OPERATORS), OPERATORS)
                self.assertTrue(denied(command))

    def test_expansions_and_operators_share_one_quote_scanner(self):
        # verifies: SPEC-0033/AC-07
        for text in ("a 'b' \"c\" \\d e", "x \"$(y)\" '$z' \\$w", "'unclosed", "\"also unclosed", "end\\"):
            with self.subTest(text=text):
                self.assertEqual("".join(ch for _, ch, _ in agent_guard._scan(text)[0]), text)  # every character, once
        self.assertEqual(unquoted_expansion("echo '$x' \"$y\""), "$")
        self.assertIsNone(unquoted_expansion("echo '$x' \\$y HEAD~1"))
        self.assertEqual(unquoted_expansion("echo ~/x"), "~")


class UnquotedParityTests(unittest.TestCase):
    def test_without_quotes_or_escapes_the_answer_is_the_old_substring_search(self):
        # verifies: SPEC-0033/AC-05
        pieces = ["git", "log", ">", "$(", "`", "<(", "a", "&&", "|", "2>&1", "--format=x", "foo>bar", "$", "(", "<"]
        import itertools
        checked = 0
        for size in (1, 2, 3, 4):
            for combo in itertools.product(pieces, repeat=size):
                command = " ".join(combo)
                old = next((op for op in OPERATORS if op in command), None)
                with self.subTest(command=command):
                    self.assertEqual(denied_operator(command, OPERATORS) is None, old is None)
                checked += 1
        self.assertGreater(checked, 50000)


class OptionsPerProgramTests(unittest.TestCase):
    rules = {"bash": {"mode": "allowlist", "allow": ["git grep", "gh api"], "filters": ["grep"],
                      "deny_operators": OPERATORS, "deny_flags": ["--output"],
                      "deny_flags_for": {"gh": ["-X", "-F", "--method"]}}}

    def test_an_option_forbidden_for_one_program_is_allowed_in_the_others(self):
        # verifies: SPEC-0033/AC-04
        self.assertFalse(denied("git grep -F foo src", self.rules))
        self.assertFalse(denied("gh api repos/o/r/issues", self.rules))
        for command in ("gh api -X POST repos/o/r", "gh api -F a=b repos/o/r", "gh api --method=PUT repos/o/r",
                        "gh api --meth PUT repos/o/r", "gh api -iXPOST repos/o/r"):
            with self.subTest(command=command):
                self.assertTrue(denied(command, self.rules))

    def test_the_global_options_still_apply_to_every_program(self):
        # verifies: SPEC-0033/AC-04
        self.assertTrue(denied("git grep --output=x foo", self.rules))
        self.assertTrue(denied("gh api --output x repos/o/r", self.rules))

    def test_a_malformed_table_rejects_the_guard(self):
        # verifies: SPEC-0033/AC-06
        # verifies: SPEC-0033/FM-03
        for bad in ("gh", {"gh": "-X"}, {"gh": [1]}, {3: ["-X"]}, ["gh"]):
            with self.subTest(bad=bad):
                rules = {"bash": {**self.rules["bash"], "deny_flags_for": bad}}
                self.assertTrue(denied("git grep foo", rules))


class CatalogGuardsTests(unittest.TestCase):
    """The guards of the catalog keep denying what they denied before (SPEC-0033/AC-05)."""

    def rules(self, name: str) -> dict:
        from mthlib import catalog
        return tomllib.loads(catalog._render_guard(CATALOG, name, {}))

    def test_the_incident_responder_keeps_gh_api_read_only(self):
        # verifies: SPEC-0033/AC-05
        rules = self.rules("respondedor-incidencias")
        for command in ("gh api -X POST repos/o/r/issues", "gh api -f body=x repos/o/r", "gh api -F a=b repos/o/r",
                        "gh api --field a=b repos/o/r", "gh api --raw-field a=b repos/o/r", "gh api --input f repos/o/r",
                        "gh pr view 1 --web", "gh api --method PUT repos/o/r", "git log --output=x",
                        "git log > out", "git grep $(id)", "git diff --ext-diff", "git grep -O sh foo",
                        "gh api repos/o/r | head > f"):
            with self.subTest(command=command):
                self.assertTrue(denied(command, rules))
        for command in ("gh api repos/o/r/issues", "gh pr view 1", "git grep -F foo", "git grep '>' src"):
            with self.subTest(command=command):
                self.assertFalse(denied(command, rules))

    def test_every_reviewer_guard_still_denies_redirections_and_substitutions(self):
        # verifies: SPEC-0033/AC-05
        for name in ("revisor-fallos", "revisor-seguridad", "revisor-adr", "revisor-diseno", "revisor-parsimonia",
                     "auditor-estatico", "auditor-ejecucion", "lector-estado"):
            rules = self.rules(name)
            for command in ("git log > out", "git diff $(id)", "git show `id`", "git status | tee >(cat)"):
                with self.subTest(agent=name, command=command):
                    self.assertTrue(denied(command, rules))


if __name__ == "__main__":
    unittest.main()
