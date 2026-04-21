"""Tests for the GitHub client — diff parsing and language detection."""

from __future__ import annotations

import pytest

from code_reviewer.github.client import _detect_language, _parse_changed_lines
from code_reviewer.schemas import Language


class TestLanguageDetection:
    @pytest.mark.parametrize(
        "filename,expected",
        [
            ("src/main.py", Language.PYTHON),
            ("lib/Parser.java", Language.JAVA),
            ("core/engine.cpp", Language.CPP),
            ("core/engine.cc", Language.CPP),
            ("include/header.hpp", Language.CPP),
            ("include/header.h", Language.CPP),
            ("lib/widget.dart", Language.DART),
            ("app/index.js", Language.JAVASCRIPT),
            ("app/index.tsx", Language.TYPESCRIPT),
            ("README.md", Language.UNKNOWN),
            ("Makefile", Language.UNKNOWN),
            (".gitignore", Language.UNKNOWN),
        ],
    )
    def test_detect_language(self, filename: str, expected: Language):
        assert _detect_language(filename) == expected


class TestParsedChangedLines:
    def test_simple_addition(self):
        patch = (
            "@@ -10,6 +10,8 @@\n"
            " unchanged\n"
            " unchanged\n"
            "+added line 1\n"
            "+added line 2\n"
            " unchanged\n"
        )
        lines = _parse_changed_lines(patch)
        assert lines == [12, 13]

    def test_deletion_does_not_advance_line(self):
        patch = (
            "@@ -1,5 +1,4 @@\n"
            " keep\n"
            "-removed\n"
            " keep\n"
            "+added\n"
            " keep\n"
        )
        lines = _parse_changed_lines(patch)
        assert lines == [3]

    def test_multiple_hunks(self):
        patch = (
            "@@ -1,3 +1,4 @@\n"
            " line1\n"
            "+new_line\n"
            " line2\n"
            "@@ -20,3 +21,4 @@\n"
            " line20\n"
            "+another_new\n"
            " line21\n"
        )
        lines = _parse_changed_lines(patch)
        assert lines == [2, 22]

    def test_empty_patch(self):
        assert _parse_changed_lines("") == []
