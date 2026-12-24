"""Static parser and catalog for SGLang cookbook recipe configs.

Day-0 required cells come from the cookbook recipes under
``docs/src/snippets/configs/**/*.jsx`` (NQ-05/06). This module extracts the
statically knowable parts of those files **without executing any recipe code**:

* ``modelName`` / ``supportedHardware``;
* ``cells`` with their ``match`` dimensions (``hw``, ``variant``, ``quant``,
  ``strategy``, ``nodes`` and any extra dimensions such as ``pdMode``) and the
  ``verified`` / ``verificationStatus`` flags;
* ``dockerImages`` entries for Ascend A3 and A5 (missing images are kept as
  ``source: "unknown"`` / ``status: "missing"``; no CI default image is ever
  invented);
* ``checkpoints`` when explicitly declared, plus static Hugging Face URLs and
  unverified checkpoint candidates from ``modelNames``;
* the cookbook path (``github.cookbookModel``) and the recipe source path.

The extractor is a small tolerant JavaScript-literal reader, not a JS runtime.
It understands object/array/string/template/number/boolean literals, comments,
method shorthand, getters and arrow/function values (which are skipped as
opaque). Anything computed at runtime - ``cells: (() => ...)()``, values built
with ``.map()``, function-valued ``runModes`` or ``supportedHardware`` - is
reported as a limitation and left unknown instead of being guessed. The parser
never evaluates recipe code and never follows imports.

The corpus contains three export shapes: ``export const config`` (a literal or
an IIFE that returns a literal/config variable), ``export const benchmarks``
(measurement rows, not recipe cells) and ``export const popularModels`` (an
index). All files are returned as catalog entries; only ``kind == "recipe"``
entries contribute NPU cells and required cells.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

NPU_HARDWARE: tuple[str, ...] = ("a3", "a5")
ASCEND_HARDWARE: tuple[str, ...] = ("a2", "a3", "a5")
CELL_DIMENSIONS: tuple[str, ...] = ("variant", "quant", "strategy", "nodes")
MISSING_IMAGE_NOTE = "recipe 未声明"
DEFAULT_REPO = "sgl-project/sglang"
RECIPES_ROOT_RELATIVE = "docs/src/snippets/configs"


class RecipeParseError(ValueError):
    """Raised when a recipe/config export cannot be read statically."""


class _Unknown:
    """Sentinel for values the static reader cannot determine."""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<unknown>"


UNKNOWN = _Unknown()


# ---------------------------------------------------------------------------
# Tolerant static JavaScript-literal reader
# ---------------------------------------------------------------------------


class _LiteralReader:
    """Read the static literal subset used by the cookbook configs.

    The reader is deliberately conservative: a value that is not a plain
    literal is consumed as an opaque expression and reported as :data:`UNKNOWN`
    so callers mark a limitation instead of inventing a value.
    """

    def __init__(self, text: str, pos: int = 0) -> None:
        self.s = text
        self.i = pos
        self.n = len(text)

    # -- lexical helpers ----------------------------------------------------
    def skip(self) -> None:
        s = self.s
        n = self.n
        while self.i < n:
            c = s[self.i]
            if c in " \t\r\n\ufeff":
                self.i += 1
            elif c == "/" and self.i + 1 < n and s[self.i + 1] == "/":
                self.i += 2
                while self.i < n and s[self.i] not in "\r\n":
                    self.i += 1
            elif c == "/" and self.i + 1 < n and s[self.i + 1] == "*":
                end = s.find("*/", self.i + 2)
                self.i = n if end < 0 else end + 2
            else:
                break

    def read_string(self) -> str:
        s = self.s
        n = self.n
        quote = s[self.i]
        self.i += 1
        out: list[str] = []
        escapes = {
            "n": "\n",
            "t": "\t",
            "r": "\r",
            "b": "\b",
            "f": "\f",
            "v": "\v",
            "0": "\0",
        }
        while self.i < n:
            c = s[self.i]
            if c == "\\":
                nxt = s[self.i + 1] if self.i + 1 < n else ""
                if nxt in escapes:
                    out.append(escapes[nxt])
                    self.i += 2
                elif nxt == "u":
                    digits = s[self.i + 2 : self.i + 6]
                    try:
                        out.append(chr(int(digits, 16)))
                        self.i += 6
                    except ValueError:
                        out.append("u")
                        self.i += 2
                elif nxt == "x":
                    digits = s[self.i + 2 : self.i + 4]
                    try:
                        out.append(chr(int(digits, 16)))
                        self.i += 4
                    except ValueError:
                        self.i += 2
                else:
                    out.append(nxt)
                    self.i += 2
            elif c == quote:
                self.i += 1
                return "".join(out)
            elif c in "\r\n":
                raise RecipeParseError("unterminated string literal")
            else:
                out.append(c)
                self.i += 1
        raise RecipeParseError("unterminated string literal")

    def read_template(self) -> str:
        s = self.s
        n = self.n
        self.i += 1
        out: list[str] = []
        while self.i < n:
            c = s[self.i]
            if c == "\\":
                out.append(s[self.i : self.i + 2])
                self.i += 2
            elif c == "`":
                self.i += 1
                return "".join(out)
            elif c == "$" and self.i + 1 < n and s[self.i + 1] == "{":
                start = self.i
                self.i += 2
                depth = 1
                while self.i < n and depth:
                    ch = s[self.i]
                    if ch in "'\"":
                        self.read_string()
                    elif ch == "`":
                        self.read_template()
                    elif ch == "/" and self.i + 1 < n and s[self.i + 1] == "/":
                        while self.i < n and s[self.i] not in "\r\n":
                            self.i += 1
                    elif ch == "/" and self.i + 1 < n and s[self.i + 1] == "*":
                        end = s.find("*/", self.i + 2)
                        self.i = n if end < 0 else end + 2
                    elif ch == "{":
                        depth += 1
                        self.i += 1
                    elif ch == "}":
                        depth -= 1
                        self.i += 1
                    else:
                        self.i += 1
                out.append(s[start : self.i])
            else:
                out.append(c)
                self.i += 1
        raise RecipeParseError("unterminated template literal")

    def read_regex(self) -> None:
        s = self.s
        n = self.n
        self.i += 1
        in_class = False
        while self.i < n:
            c = s[self.i]
            if c == "\\":
                self.i += 2
            elif c == "[":
                in_class = True
                self.i += 1
            elif c == "]":
                in_class = False
                self.i += 1
            elif c == "/" and not in_class:
                self.i += 1
                while self.i < n and s[self.i].isalpha():
                    self.i += 1
                return
            elif c in "\r\n":
                raise RecipeParseError("unterminated regular expression")
            else:
                self.i += 1
        raise RecipeParseError("unterminated regular expression")

    def _regex_context(self) -> bool:
        """Heuristic: does a ``/`` here start a regex literal?"""
        s = self.s
        j = self.i - 1
        while j >= 0 and s[j] in " \t\r\n":
            j -= 1
        if j < 0:
            return True
        c = s[j]
        if c in "([{,;=:!&|?+-*%^~<>":
            return True
        if c.isalpha():
            k = j
            while k >= 0 and (s[k].isalnum() or s[k] in "_$"):
                k -= 1
            word = s[k + 1 : j + 1]
            return word in (
                "return",
                "typeof",
                "case",
                "delete",
                "void",
                "new",
                "in",
                "of",
                "else",
                "do",
                "yield",
                "await",
            )
        return False

    # -- expression skipping ------------------------------------------------
    def skip_value(self) -> None:
        """Skip an opaque expression up to a top-level comma/semicolon/close."""
        s = self.s
        n = self.n
        depth = 0
        while self.i < n:
            c = s[self.i]
            if c in "'\"":
                try:
                    self.read_string()
                except RecipeParseError:
                    self.i += 1
            elif c == "`":
                try:
                    self.read_template()
                except RecipeParseError:
                    self.i += 1
            elif c == "/" and self.i + 1 < n and s[self.i + 1] == "/":
                self.i += 2
                while self.i < n and s[self.i] not in "\r\n":
                    self.i += 1
            elif c == "/" and self.i + 1 < n and s[self.i + 1] == "*":
                end = s.find("*/", self.i + 2)
                self.i = n if end < 0 else end + 2
            elif c == "/" and self._regex_context():
                try:
                    self.read_regex()
                except RecipeParseError:
                    self.i += 1
            elif c in "([{":
                depth += 1
                self.i += 1
            elif c in ")]}":
                if depth == 0:
                    return
                depth -= 1
                self.i += 1
            elif depth == 0 and c in ",;":
                return
            else:
                self.i += 1

    def _skip_balanced(self, open_char: str, close_char: str) -> None:
        """Consume a balanced ``open_char`` ... ``close_char`` region."""
        s = self.s
        n = self.n
        depth = 0
        while self.i < n:
            ch = s[self.i]
            if ch == open_char:
                depth += 1
                self.i += 1
            elif ch == close_char:
                depth -= 1
                self.i += 1
                if depth == 0:
                    return
            elif ch in "'\"":
                try:
                    self.read_string()
                except RecipeParseError:
                    self.i += 1
            elif ch == "`":
                try:
                    self.read_template()
                except RecipeParseError:
                    self.i += 1
            elif ch == "/" and self.i + 1 < n and s[self.i + 1] == "/":
                while self.i < n and s[self.i] not in "\r\n":
                    self.i += 1
            elif ch == "/" and self.i + 1 < n and s[self.i + 1] == "*":
                end = s.find("*/", self.i + 2)
                self.i = n if end < 0 else end + 2
            elif ch == "/" and self._regex_context():
                try:
                    self.read_regex()
                except RecipeParseError:
                    self.i += 1
            else:
                self.i += 1

    # -- literals -----------------------------------------------------------
    def parse_array(self) -> list[Any]:
        s = self.s
        self.i += 1  # consume '['
        out: list[Any] = []
        while True:
            self.skip()
            if self.i >= self.n:
                raise RecipeParseError("unterminated array literal")
            c = s[self.i]
            if c == "]":
                self.i += 1
                return out
            if c == ",":
                self.i += 1
                continue
            pos0 = self.i
            if s.startswith("...", self.i):
                self.i += 3
                self.skip_value()
                out.append(UNKNOWN)
            else:
                value, _ = self.parse_value()
                if self.i == pos0:  # defensive progress guarantee
                    self.i += 1
                out.append(value)
            self.skip()
            if self.i < self.n and s[self.i] == ",":
                self.i += 1

    def parse_value(self) -> tuple[Any, int]:
        self.skip()
        s = self.s
        n = self.n
        if self.i >= n:
            raise RecipeParseError("unexpected end of input")
        c = s[self.i]
        if c == "{":
            value: Any = self.parse_object()
            return self._finish_primary(value)
        if c == "[":
            value = self.parse_array()
            return self._finish_primary(value)
        if c in "'\"":
            value = self.read_string()
            return self._finish_primary(value)
        if c == "`":
            value = self.read_template()
            return self._finish_primary(value)
        if c.isdigit() or (c in "+-" and self.i + 1 < n and s[self.i + 1].isdigit()):
            match = re.match(
                r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", s[self.i :]
            )
            if match:
                raw = match.group(0)
                self.i += len(raw)
                try:
                    value = float(raw) if any(ch in raw for ch in ".eE") else int(raw)
                except ValueError:
                    value = UNKNOWN
                return self._finish_primary(value)
        if c.isalpha() or c in "_$":
            match = re.match(r"[A-Za-z_$][\w$]*", s[self.i :])
            word = match.group(0) if match else ""
            if word:
                self.i += len(word)
            if word == "true":
                return self._finish_primary(True)
            if word == "false":
                return self._finish_primary(False)
            if word == "null":
                return self._finish_primary(None)
            if word == "undefined":
                return self._finish_primary(UNKNOWN)
            # Identifier / call: skip the remainder of the expression.
            self.skip_value()
            return UNKNOWN, self.i
        self.skip_value()
        return UNKNOWN, self.i

    def _finish_primary(self, value: Any) -> tuple[Any, int]:
        """Skip member/call/operator continuations of a parsed primary literal."""
        self.skip()
        if self.i < self.n and self.s[self.i] in ".[(?+*/%&|^<>!=":
            self.skip_value()
            return UNKNOWN, self.i
        return value, self.i

    def parse_object(self) -> dict[str, Any]:
        s = self.s
        self.i += 1  # consume '{'
        out: dict[str, Any] = {}
        while True:
            self.skip()
            if self.i >= self.n:
                raise RecipeParseError("unterminated object literal")
            c = s[self.i]
            if c == "}":
                self.i += 1
                return out
            if c == ",":
                self.i += 1
                continue
            if s.startswith("...", self.i):
                self.i += 3
                self.skip_value()
                continue
            if c in "'\"":
                try:
                    key = self.read_string()
                except RecipeParseError:
                    self.i += 1
                    self.skip_value()
                    continue
            elif c == "[":
                # Computed key: skip the key and its value, never guess.
                self._skip_balanced("[", "]")
                self.skip()
                if self.i < self.n and s[self.i] == ":":
                    self.i += 1
                    self.skip_value()
                continue
            elif c.isalpha() or c in "_$":
                match = re.match(r"[A-Za-z_$][\w$]*", s[self.i :])
                key = match.group(0) if match else ""
                if key:
                    self.i += len(key)
                if key in ("get", "set", "async"):
                    self.skip()
                    match2 = re.match(r"[A-Za-z_$][\w$]*", s[self.i :])
                    if match2:
                        key = f"{key} {match2.group(0)}"
                        self.i += len(match2.group(0))
            elif c.isdigit():
                match = re.match(r"\d+", s[self.i :])
                key = match.group(0) if match else str(self.i)
                self.i += len(key)
            else:
                self.i += 1
                continue

            self.skip()
            if self.i >= self.n:
                raise RecipeParseError("unterminated object literal after key")
            if s[self.i] == ":":
                self.i += 1
                before = self.i
                try:
                    value, _ = self.parse_value()
                except RecipeParseError:
                    self.i = before
                    self.skip_value()
                    value = UNKNOWN
                out[key] = value
            elif s[self.i] == "(":
                # Method shorthand: skip parameters and body.
                self._skip_balanced("(", ")")
                self.skip()
                if self.i < self.n and s[self.i] == "{":
                    self._skip_balanced("{", "}")
                out[key] = UNKNOWN
            elif s[self.i] in ",}":
                out[key] = UNKNOWN  # shorthand property (not resolved)
            else:
                self.skip_value()
                out[key] = UNKNOWN
            self.skip()
            if self.i < self.n and s[self.i] == ",":
                self.i += 1


def _find_top_level_return(text: str, body_start: int) -> tuple[str, int, str | None] | None:
    """Find the top-level ``return`` of an IIFE config body.

    ``body_start`` points at the ``{`` opening the arrow function body. Returns
    ``("object", pos, None)`` for ``return {...}`` or ``("ident", pos, name)``
    for ``return name;``; nested returns inside methods/helpers are ignored.
    """
    reader = _LiteralReader(text, body_start)
    s = text
    n = len(text)
    if reader.i >= n or s[reader.i] != "{":
        return None
    reader.i += 1
    depth = 1
    while reader.i < n:
        reader.skip()
        if reader.i >= n:
            break
        c = s[reader.i]
        if c in "'\"":
            try:
                reader.read_string()
            except RecipeParseError:
                reader.i += 1
        elif c == "`":
            try:
                reader.read_template()
            except RecipeParseError:
                reader.i += 1
        elif c == "/" and reader.i + 1 < n and s[reader.i + 1] == "/":
            reader.i += 2
            while reader.i < n and s[reader.i] not in "\r\n":
                reader.i += 1
        elif c == "/" and reader.i + 1 < n and s[reader.i + 1] == "*":
            end = s.find("*/", reader.i + 2)
            reader.i = n if end < 0 else end + 2
        elif c == "{":
            depth += 1
            reader.i += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return None
            reader.i += 1
        elif (
            depth == 1
            and s.startswith("return", reader.i)
            and (
                reader.i + 6 >= n
                or not (s[reader.i + 6].isalnum() or s[reader.i + 6] in "_$")
            )
        ):
            reader.i += 6
            reader.skip()
            if reader.i < n and s[reader.i] == "{":
                return ("object", reader.i, None)
            match = re.match(r"[A-Za-z_$][\w$]*", s[reader.i :])
            if match:
                return ("ident", reader.i, match.group(0))
            return ("other", reader.i, None)
        else:
            reader.i += 1
    return None


def _parse_config_export(text: str) -> tuple[dict[str, Any], str]:
    """Return ``(config_object, shape)`` for an ``export const config`` file."""
    direct = re.search(r"^\s*export\s+const\s+config\s*=\s*\{", text, re.M)
    if direct:
        reader = _LiteralReader(text, direct.end() - 1)
        return reader.parse_object(), "literal"

    iife = re.search(r"^\s*export\s+const\s+config\s*=\s*\(\(\)\s*=>\s*\{", text, re.M)
    if iife:
        body_start = iife.end() - 1
        ret = _find_top_level_return(text, body_start)
        if ret is None:
            raise RecipeParseError("IIFE config has no top-level return")
        kind, pos, ident = ret
        if kind == "object":
            return _LiteralReader(text, pos).parse_object(), "iife-return-object"
        if kind == "ident" and ident:
            pattern = re.compile(
                r"^\s*(?:const|let|var)\s+" + re.escape(ident) + r"\s*=\s*\{",
                re.M,
            )
            candidates = list(pattern.finditer(text, 0, pos))
            if candidates:
                return (
                    _LiteralReader(text, candidates[-1].end() - 1).parse_object(),
                    "iife-return-variable",
                )
            raise RecipeParseError(
                f"IIFE config variable {ident!r} is not a static object literal"
            )
        raise RecipeParseError("IIFE config return is not statically readable")
    raise RecipeParseError("no `export const config` object found")


def _parse_benchmarks_export(text: str) -> list[Any]:
    match = re.search(r"^\s*export\s+const\s+benchmarks\s*=\s*\[", text, re.M)
    if not match:
        raise RecipeParseError("no `export const benchmarks` array found")
    return _LiteralReader(text, match.end() - 1).parse_array()


def _parse_popular_export(text: str) -> list[Any]:
    match = re.search(r"^\s*export\s+const\s+popularModels\s*=\s*\[", text, re.M)
    if not match:
        raise RecipeParseError("no `export const popularModels` array found")
    return _LiteralReader(text, match.end() - 1).parse_array()


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------


def _cell_key(match: dict[str, Any]) -> str:
    """Stable identity for a cell's match dimensions."""
    return "|".join(f"{key}={match[key]}" for key in sorted(match))


def _clean_match(raw: Any) -> tuple[dict[str, Any], int]:
    """Return ``(known_match_values, unresolved_count)`` for a cell match."""
    if not isinstance(raw, dict):
        return {}, 1
    cleaned: dict[str, Any] = {}
    unresolved = 0
    for key, value in raw.items():
        if isinstance(value, (str, int, float, bool)) and value is not None:
            cleaned[str(key)] = value
        else:
            unresolved += 1
    return cleaned, unresolved


def _extract_cells(
    raw_cells: Any, limitations: list[str]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Turn raw ``cells`` into normalized cell dicts plus counters."""
    counters = {"cells_total": 0, "cells_skipped": 0, "cells_unresolved_match": 0}
    if raw_cells is UNKNOWN:
        limitations.append("dynamic_cells")
        return [], counters
    if raw_cells is None:
        return [], counters
    if not isinstance(raw_cells, list):
        limitations.append("non_literal_cells")
        return [], counters
    cells: list[dict[str, Any]] = []
    for index, raw_cell in enumerate(raw_cells):
        counters["cells_total"] += 1
        if not isinstance(raw_cell, dict):
            counters["cells_skipped"] += 1
            continue
        match, unresolved = _clean_match(raw_cell.get("match"))
        counters["cells_unresolved_match"] += unresolved
        if not match:
            counters["cells_skipped"] += 1
            continue
        verified = raw_cell.get("verified")
        verification_status = raw_cell.get("verificationStatus")
        cell: dict[str, Any] = {
            "index": index,
            "match": match,
            "hw": match.get("hw"),
            "variant": match.get("variant"),
            "quant": match.get("quant"),
            "strategy": match.get("strategy"),
            "nodes": match.get("nodes"),
            "extra": {
                key: value
                for key, value in match.items()
                if key not in ("hw", "variant", "quant", "strategy", "nodes")
            },
            "verified": verified if isinstance(verified, bool) else None,
            "verification_status": (
                verification_status if isinstance(verification_status, str) else None
            ),
            "key": _cell_key(match),
        }
        nnodes = raw_cell.get("nnodes")
        if isinstance(nnodes, (int, float)) and not isinstance(nnodes, bool):
            cell["nnodes"] = nnodes
        cells.append(cell)
    if counters["cells_unresolved_match"]:
        limitations.append("cells_match_unresolved")
    if counters["cells_skipped"]:
        limitations.append("cells_skipped")
    return cells, counters


def derive_npu_cells(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the A3/A5 cells (``hw`` in ``a3``/``a5``) from normalized cells."""
    return [
        dict(cell)
        for cell in cells
        if isinstance(cell, dict) and cell.get("hw") in NPU_HARDWARE
    ]


def derive_required_cells(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive unique required cells from a recipe's NPU cells.

    Required cells are the recipe's static ``cells`` with ``match.hw`` A3 or A5;
    the recipe cell dimensions are preserved. Duplicate cells (same match
    tuple) are collapsed, keeping the first occurrence.
    """
    seen: set[str] = set()
    required: list[dict[str, Any]] = []
    for cell in derive_npu_cells(recipe.get("npu_cells", [])):
        key = cell.get("key") or _cell_key(cell.get("match", {}))
        if key in seen:
            continue
        seen.add(key)
        required.append(dict(cell))
    return required


def _extract_supported_hardware(
    raw: Any, limitations: list[str]
) -> tuple[list[str], str, bool]:
    """Return ``(hardware, status, partial)`` for a recipe's supportedHardware."""
    if raw is UNKNOWN:
        limitations.append("dynamic_supported_hardware")
        return [], "dynamic", True
    if raw is None:
        return [], "missing", False
    if not isinstance(raw, list):
        limitations.append("non_literal_supported_hardware")
        return [], "dynamic", True
    values: list[str] = []
    partial = False
    for item in raw:
        if isinstance(item, str):
            values.append(item)
        else:
            partial = True
    if partial:
        limitations.append("supported_hardware_partial")
    return values, "declared", partial


def _extract_docker_images(
    raw: Any, limitations: list[str]
) -> tuple[dict[str, str], dict[str, Any]]:
    """Return ``(a3/a5 images declared, npu image states)``."""
    sources: dict[str, str] = {}
    if raw is UNKNOWN:
        limitations.append("dynamic_docker_images")
    elif isinstance(raw, dict):
        for hw in NPU_HARDWARE:
            value = raw.get(hw)
            if isinstance(value, str) and value.strip():
                sources[hw] = value.strip()
            elif value is not None and value is not UNKNOWN:
                limitations.append(f"non_string_{hw}_image")
    images: dict[str, Any] = {}
    for hw in NPU_HARDWARE:
        value = sources.get(hw)
        if value:
            images[hw] = {
                "value": value,
                "source": "recipe",
                "status": "confirmed",
                "note": None,
            }
        else:
            images[hw] = {
                "value": None,
                "source": "unknown",
                "status": "missing",
                "note": MISSING_IMAGE_NOTE,
            }
    return sources, images


def _extract_cookbook_path(
    raw_github: Any, limitations: list[str]
) -> str | None:
    if raw_github is UNKNOWN:
        limitations.append("dynamic_cookbook_path")
        return None
    if not isinstance(raw_github, dict):
        return None
    value = raw_github.get("cookbookModel")
    if value is UNKNOWN:
        limitations.append("dynamic_cookbook_path")
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _walk_strings(value: Any) -> list[str]:
    """Collect string leaves from a parsed config (functions are already unknown)."""
    found: list[str] = []
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, list):
        for item in value:
            found.extend(_walk_strings(item))
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(_walk_strings(item))
    return found


_HF_URL_RE = re.compile(r"https?://(?:www\.)?huggingface\.co/[^\s\"'<>]+")
_REPO_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")


def _extract_checkpoints(
    config: dict[str, Any], limitations: list[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Extract explicit checkpoints, modelNames candidates and HF links."""
    checkpoints: list[dict[str, Any]] = []
    raw_checkpoints = config.get("checkpoints")
    if raw_checkpoints is UNKNOWN:
        limitations.append("dynamic_checkpoints")
    elif isinstance(raw_checkpoints, list):
        for raw in raw_checkpoints:
            if isinstance(raw, str):
                text = raw.strip()
                if not text:
                    continue
                if _HF_URL_RE.match(text):
                    checkpoints.append(
                        {
                            "id": None,
                            "url": text,
                            "source": "recipe",
                            "status": "unverified",
                        }
                    )
                else:
                    checkpoints.append(
                        {
                            "id": text,
                            "url": None,
                            "source": "recipe",
                            "status": "unverified",
                        }
                    )
            elif isinstance(raw, dict):
                item = {
                    "id": raw.get("id") if isinstance(raw.get("id"), str) else None,
                    "url": raw.get("url") if isinstance(raw.get("url"), str) else None,
                    "source": raw.get("source")
                    if isinstance(raw.get("source"), str)
                    else "recipe",
                    "status": raw.get("status")
                    if isinstance(raw.get("status"), str)
                    else "unverified",
                }
                if item["id"] or item["url"]:
                    checkpoints.append(item)
            else:
                limitations.append("non_literal_checkpoints")
    elif raw_checkpoints not in (None,):
        limitations.append("non_literal_checkpoints")

    candidates: list[dict[str, Any]] = []
    raw_names = config.get("modelNames")
    if raw_names is UNKNOWN:
        limitations.append("dynamic_model_names")
    elif isinstance(raw_names, dict):
        seen: set[str] = set()
        for key, value in raw_names.items():
            if not isinstance(value, str):
                continue
            text = value.strip()
            if not _REPO_ID_RE.match(text) or text.startswith("/"):
                continue
            if text in seen:
                continue
            seen.add(text)
            candidates.append(
                {
                    "id": text,
                    "key": key,
                    "url": (
                        text
                        if text.startswith(("http://", "https://"))
                        else None
                    ),
                    "source": "modelNames",
                    "platform": "unknown",
                    "status": "unverified",
                }
            )

    # Explicit HF URLs are collected from parsed strings only (no raw regex over
    # comments / code), so a URL inside an opaque function body is never claimed.
    hf_links: list[str] = []
    for text in _walk_strings(config):
        for match in _HF_URL_RE.finditer(text):
            url = match.group(0)
            if url not in hf_links:
                hf_links.append(url)
    for item in checkpoints:
        url = item.get("url")
        if isinstance(url, str) and _HF_URL_RE.match(url) and url not in hf_links:
            hf_links.append(url)
    return checkpoints, candidates, hf_links


def _extract_run_modes(
    raw: Any, limitations: list[str]
) -> tuple[list[str] | None, str]:
    if raw is UNKNOWN:
        limitations.append("dynamic_run_modes")
        return None, "dynamic"
    if raw is None:
        return None, "missing"
    if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
        return list(raw), "declared"
    limitations.append("non_literal_run_modes")
    return None, "dynamic"


# ---------------------------------------------------------------------------
# Public per-file / catalog API
# ---------------------------------------------------------------------------


def _source_url(recipe_path: str, repo: str, commit: str | None) -> str | None:
    if not recipe_path:
        return None
    ref = commit or "main"
    return f"https://github.com/{repo}/blob/{ref}/{recipe_path}"


def _base_entry(
    recipe_path: str,
    *,
    repo: str,
    commit: str | None,
) -> dict[str, Any]:
    return {
        "path": recipe_path,
        "recipe_path": recipe_path,
        "kind": "unknown",
        "parse_status": "ok",
        "model_name": None,
        "supported_hardware": [],
        "supported_hardware_status": "missing",
        "supported_hardware_partial": False,
        "cells": [],
        "npu_cells": [],
        "docker_images": {},
        "npu_images": {},
        "checkpoints": [],
        "checkpoint_candidates": [],
        "hf_links": [],
        "cookbook_path": None,
        "cookbook_model": None,
        "run_modes": None,
        "run_modes_status": "missing",
        "source_url": _source_url(recipe_path, repo, commit),
        "limitations": [],
    }


def _recipe_entry(
    config: dict[str, Any],
    base: dict[str, Any],
    *,
    repo: str,
    commit: str | None,
    shape: str,
) -> dict[str, Any]:
    entry = base
    limitations: list[str] = entry["limitations"]
    model_name = config.get("modelName")
    if isinstance(model_name, str) and model_name.strip():
        entry["model_name"] = model_name.strip()
    else:
        if model_name is UNKNOWN:
            limitations.append("dynamic_model_name")
        entry["parse_status"] = "partial"

    hardware, hw_status, hw_partial = _extract_supported_hardware(
        config.get("supportedHardware"), limitations
    )
    entry["supported_hardware"] = hardware
    entry["supported_hardware_status"] = hw_status
    entry["supported_hardware_partial"] = hw_partial

    cells, cell_counts = _extract_cells(config.get("cells"), limitations)
    npu_cells = derive_npu_cells(cells)
    entry["cells"] = cells
    entry["npu_cells"] = npu_cells
    entry["cell_stats"] = cell_counts

    images, npu_images = _extract_docker_images(
        config.get("dockerImages"), limitations
    )
    entry["docker_images"] = images
    entry["npu_images"] = npu_images

    checkpoints, candidates, hf_links = _extract_checkpoints(config, limitations)
    entry["checkpoints"] = checkpoints
    entry["checkpoint_candidates"] = candidates
    entry["hf_links"] = hf_links

    cookbook = _extract_cookbook_path(config.get("github"), limitations)
    entry["cookbook_path"] = cookbook
    entry["cookbook_model"] = cookbook

    run_modes, run_modes_status = _extract_run_modes(
        config.get("runModes"), limitations
    )
    entry["run_modes"] = run_modes
    entry["run_modes_status"] = run_modes_status

    # A recipe that declares A3/A5 hardware (or images/cells) but has no static
    # cells contributes zero required cells; record why so it is not read as
    # "no NPU work needed".
    npu_hardware_declared = any(
        hw in NPU_HARDWARE for hw in entry["supported_hardware"]
    ) or bool(npu_cells) or any(hw in images for hw in NPU_HARDWARE)
    if npu_hardware_declared and not npu_cells:
        limitations.append("npu_hardware_without_static_cells")
    entry["npu_hardware_declared"] = npu_hardware_declared
    entry["shape"] = shape

    # De-duplicate limitation codes while preserving order.
    entry["limitations"] = list(dict.fromkeys(limitations))
    return entry


def _benchmarks_entry(
    benchmarks: list[Any], base: dict[str, Any], *, shape: str
) -> dict[str, Any]:
    matches: list[dict[str, Any]] = []
    npu_matches = 0
    unresolved = 0
    for index, item in enumerate(benchmarks):
        if not isinstance(item, dict):
            unresolved += 1
            continue
        match, bad = _clean_match(item.get("match"))
        unresolved += bad
        if not match:
            unresolved += 1
            continue
        row: dict[str, Any] = {"index": index, "match": match}
        hw = match.get("hw")
        row["hw"] = hw
        matches.append(row)
        if hw in NPU_HARDWARE:
            npu_matches += 1
    base["benchmarks"] = matches
    base["benchmark_count"] = len(matches)
    base["npu_benchmark_count"] = npu_matches
    base["benchmark_unresolved"] = unresolved
    base["shape"] = shape
    if unresolved:
        base["limitations"].append("benchmarks_unresolved")
    return base


def _split_recipe_path(recipe_path: str) -> tuple[str, str]:
    """Return ``(repo_relative_path, configs_relative_path)`` for a recipe path."""
    value = recipe_path.replace("\\", "/").strip().lstrip("/")
    if not value:
        return "", ""
    prefix = f"{RECIPES_ROOT_RELATIVE}/"
    if value.startswith(prefix):
        return value, value[len(prefix) :]
    if value.startswith("configs/"):
        relative = value[len("configs/") :]
        return f"{prefix}{relative}", relative
    return f"{prefix}{value}", value


def parse_recipe_text(
    text: str,
    *,
    recipe_path: str = "",
    repo: str = DEFAULT_REPO,
    commit: str | None = None,
) -> dict[str, Any]:
    """Parse one recipe/config file body into a per-file catalog entry.

    ``recipe_path`` may be relative to the cookbook configs directory or the
    repo-relative path; the entry keeps ``recipe_path`` configs-relative and
    ``path`` repo-relative.
    """
    full_path, relative_path = _split_recipe_path(recipe_path)
    base = _base_entry(full_path, repo=repo, commit=commit)
    base["recipe_path"] = relative_path
    if re.search(r"^\s*export\s+const\s+config\s*=", text, re.M):
        try:
            config, shape = _parse_config_export(text)
        except RecipeParseError as exc:
            base["kind"] = "recipe"
            base["parse_status"] = "failed"
            base["error"] = str(exc)
            base["limitations"].append("config_parse_failed")
            return base
        base["kind"] = "recipe"
        return _recipe_entry(config, base, repo=repo, commit=commit, shape=shape)

    if re.search(r"^\s*export\s+const\s+benchmarks\s*=\s*\[", text, re.M):
        try:
            rows = _parse_benchmarks_export(text)
        except RecipeParseError as exc:
            base["kind"] = "benchmarks"
            base["parse_status"] = "failed"
            base["error"] = str(exc)
            base["limitations"].append("benchmarks_parse_failed")
            return base
        base["kind"] = "benchmarks"
        base["benchmarks"] = []
        base["benchmark_count"] = 0
        base["npu_benchmark_count"] = 0
        base["benchmark_unresolved"] = 0
        return _benchmarks_entry(rows, base, shape="literal")

    if re.search(r"^\s*export\s+const\s+popularModels\s*=\s*\[", text, re.M):
        try:
            rows = _parse_popular_export(text)
        except RecipeParseError as exc:
            base["kind"] = "index"
            base["parse_status"] = "failed"
            base["error"] = str(exc)
            base["limitations"].append("index_parse_failed")
            return base
        base["kind"] = "index"
        base["entries_count"] = len(rows)
        base["shape"] = "literal"
        return base

    base["parse_status"] = "failed"
    base["error"] = "no recognised config/benchmarks/popularModels export"
    base["limitations"].append("unknown_export")
    return base


def parse_recipe_file(
    path: str | Path,
    *,
    recipe_root: str | Path | None = None,
    repo: str = DEFAULT_REPO,
    commit: str | None = None,
) -> dict[str, Any]:
    """Parse one recipe file on disk into a catalog entry.

    ``recipe_root`` is used to express ``path`` relative to the cookbook config
    directory; when omitted the basename is used. Recipe code is never executed.
    """
    file_path = Path(path)
    if recipe_root is not None:
        try:
            recipe_path = file_path.resolve().relative_to(
                Path(recipe_root).resolve()
            ).as_posix()
        except ValueError:
            recipe_path = file_path.as_posix()
    else:
        normalized = file_path.as_posix()
        prefix = f"{RECIPES_ROOT_RELATIVE}/"
        if prefix in normalized:
            recipe_path = normalized.split(prefix, 1)[1]
        elif normalized.startswith(prefix):
            recipe_path = normalized[len(prefix) :]
        else:
            recipe_path = file_path.name
    text = file_path.read_text(encoding="utf-8")
    return parse_recipe_text(text, recipe_path=recipe_path, repo=repo, commit=commit)


def list_recipe_files(recipe_root: str | Path) -> list[Path]:
    """List ``**/*.jsx`` files under ``recipe_root`` in stable path order."""
    root = Path(recipe_root)
    if not root.is_dir():
        raise FileNotFoundError(f"recipe root does not exist: {root}")
    return sorted(root.rglob("*.jsx"), key=lambda item: item.relative_to(root).as_posix())


def build_catalog(
    recipe_root: str | Path,
    *,
    repo: str = DEFAULT_REPO,
    commit: str | None = None,
) -> dict[str, Any]:
    """Parse every ``*.jsx`` recipe file under ``recipe_root``.

    Returns ``{"recipes": [entry...], "stats": {...}, "limitations": [...]}``.
    A file that fails to parse is kept with ``parse_status == "failed"`` and an
    ``error`` message; it never aborts the rest of the catalog.
    """
    root = Path(recipe_root)
    files = list_recipe_files(root)
    entries: list[dict[str, Any]] = []
    for file_path in files:
        rel = file_path.relative_to(root).as_posix()
        try:
            entry = parse_recipe_file(
                file_path, recipe_root=root, repo=repo, commit=commit
            )
        except Exception as exc:  # Per-file isolation: one bad file never stops all.
            entry = _base_entry(
                f"{RECIPES_ROOT_RELATIVE}/{rel}", repo=repo, commit=commit
            )
            entry["recipe_path"] = rel
            entry["parse_status"] = "failed"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["limitations"] = ["parse_exception"]
        entries.append(entry)
    stats = summarize_catalog(entries)
    return {
        "repo": repo,
        "recipe_root": RECIPES_ROOT_RELATIVE,
        "recipe_commit": commit,
        "recipes": entries,
        "stats": stats,
        "limitations": _catalog_limitations(stats),
    }


def summarize_catalog(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate parse coverage and NPU-recipe readiness statistics."""
    kinds: dict[str, int] = {"recipe": 0, "benchmarks": 0, "index": 0, "unknown": 0}
    parse_status: dict[str, int] = {"ok": 0, "partial": 0, "failed": 0}
    limitation_counts: dict[str, int] = {}
    npu_recipe_files = 0
    npu_cells = 0
    npu_cells_verified = 0
    npu_cells_unverified = 0
    npu_cells_unknown_verification = 0
    recipes_with_a3_cells = 0
    recipes_with_a5_cells = 0
    recipes_with_a3_image = 0
    recipes_with_a5_image = 0
    npu_recipes_with_a3_image = 0
    npu_recipes_with_a5_image = 0
    npu_recipes_missing_a3_image = 0
    npu_recipes_missing_a5_image = 0
    recipes_with_checkpoint_candidates = 0
    checkpoint_candidates = 0
    recipes_with_explicit_checkpoints = 0
    recipes_with_hf_links = 0
    hf_links = 0
    npu_hardware_without_static_cells = 0
    npu_benchmark_matches = 0
    for entry in entries:
        kind = entry.get("kind", "unknown")
        kinds[kind] = kinds.get(kind, 0) + 1
        status = entry.get("parse_status", "failed")
        parse_status[status] = parse_status.get(status, 0) + 1
        for code in entry.get("limitations", []):
            limitation_counts[code] = limitation_counts.get(code, 0) + 1
        if kind != "recipe":
            npu_benchmark_matches += int(entry.get("npu_benchmark_count", 0) or 0)
            continue
        cells = entry.get("npu_cells", [])
        if cells:
            npu_recipe_files += 1
        npu_cells += len(cells)
        for cell in cells:
            verified = cell.get("verified")
            if verified is True:
                npu_cells_verified += 1
            elif verified is False:
                npu_cells_unverified += 1
            else:
                npu_cells_unknown_verification += 1
        if any(cell.get("hw") == "a3" for cell in cells):
            recipes_with_a3_cells += 1
        if any(cell.get("hw") == "a5" for cell in cells):
            recipes_with_a5_cells += 1
        images = entry.get("docker_images", {})
        if "a3" in images:
            recipes_with_a3_image += 1
            if cells and any(cell.get("hw") == "a3" for cell in cells):
                npu_recipes_with_a3_image += 1
        if "a5" in images:
            recipes_with_a5_image += 1
            if cells and any(cell.get("hw") == "a5" for cell in cells):
                npu_recipes_with_a5_image += 1
        if cells and any(cell.get("hw") == "a3" for cell in cells) and "a3" not in images:
            npu_recipes_missing_a3_image += 1
        if cells and any(cell.get("hw") == "a5" for cell in cells) and "a5" not in images:
            npu_recipes_missing_a5_image += 1
        candidates = entry.get("checkpoint_candidates", [])
        if candidates:
            recipes_with_checkpoint_candidates += 1
            checkpoint_candidates += len(candidates)
        if entry.get("checkpoints"):
            recipes_with_explicit_checkpoints += 1
        links = entry.get("hf_links", [])
        if links:
            recipes_with_hf_links += 1
            hf_links += len(links)
        if "npu_hardware_without_static_cells" in entry.get("limitations", []):
            npu_hardware_without_static_cells += 1

    stats: dict[str, Any] = {
        "files_scanned": len(entries),
        "files_parsed": parse_status.get("ok", 0)
        + parse_status.get("partial", 0),
        "recipes_parsed": len(entries),
        "recipe_configs": kinds.get("recipe", 0),
        "benchmark_files": kinds.get("benchmarks", 0),
        "index_files": kinds.get("index", 0),
        "other_files": kinds.get("unknown", 0),
        "parse_failures": parse_status.get("failed", 0),
        "parse_ok": parse_status.get("ok", 0),
        "parse_partial": parse_status.get("partial", 0),
        "recipes_with_npu_cells": npu_recipe_files,
        "npu_cells": npu_cells,
        "npu_cells_verified": npu_cells_verified,
        "npu_cells_unverified": npu_cells_unverified,
        "npu_cells_verification_unknown": npu_cells_unknown_verification,
        "recipes_with_a3_cells": recipes_with_a3_cells,
        "recipes_with_a5_cells": recipes_with_a5_cells,
        "recipes_with_a3_image": recipes_with_a3_image,
        "recipes_with_a5_image": recipes_with_a5_image,
        "npu_recipes_with_a3_image": npu_recipes_with_a3_image,
        "npu_recipes_with_a5_image": npu_recipes_with_a5_image,
        "npu_recipes_missing_a3_image": npu_recipes_missing_a3_image,
        "npu_recipes_missing_a5_image": npu_recipes_missing_a5_image,
        "npu_hardware_without_static_cells": npu_hardware_without_static_cells,
        "npu_benchmark_matches": npu_benchmark_matches,
        "recipes_with_checkpoint_candidates": recipes_with_checkpoint_candidates,
        "checkpoint_candidates": checkpoint_candidates,
        "recipes_with_explicit_checkpoints": recipes_with_explicit_checkpoints,
        "recipes_with_hf_links": recipes_with_hf_links,
        "hf_links": hf_links,
        "limitation_counts": dict(sorted(limitation_counts.items())),
    }
    return stats


def _catalog_limitations(stats: dict[str, Any]) -> list[str]:
    """Return human-readable limitations for the parsed corpus."""
    notes = [
        "Recipe code is never executed; function/computed values are left unknown and reported as limitations.",
        "NPU required cells are static config.cells entries with match.hw in a3/a5; a2 cells are reported separately in the full catalog and are not counted as NPU cells.",
        "Recipe cells carry hw/variant/quant/strategy/nodes (plus extra match dimensions such as pdMode); no cell-to-suite mapping is available from recipe files.",
    ]
    dynamic_hw = int(stats.get("limitation_counts", {}).get("dynamic_supported_hardware", 0))
    if dynamic_hw:
        notes.append(
            f"{dynamic_hw} recipe config(s) compute supportedHardware dynamically (legacy multi-page configs); their hardware list is unknown and they contribute no NPU cells."
        )
    dynamic_cells = int(stats.get("limitation_counts", {}).get("dynamic_cells", 0))
    if dynamic_cells:
        notes.append(
            f"{dynamic_cells} recipe config(s) build cells through a function/IIFE; cells are unknown and not counted."
        )
    no_cells = int(stats.get("npu_hardware_without_static_cells", 0))
    if no_cells:
        notes.append(
            f"{no_cells} recipe(s) declare A3/A5 hardware or images without static cells (dynamic recipe builders); they contribute 0 required cells."
        )
    notes.append(
        "No recipe in the current corpus declares an explicit checkpoints field or a static Hugging Face URL; checkpoint candidates come from modelNames repo ids and are unverified (platform unknown)."
    )
    missing_image = int(stats.get("npu_recipes_missing_a3_image", 0)) + int(
        stats.get("npu_recipes_missing_a5_image", 0)
    )
    notes.append(
        f"Missing recipe images are non-blocking (recipe 未声明): {stats.get('npu_recipes_missing_a3_image', 0)} A3-cell recipe(s) lack an A3 image and {stats.get('npu_recipes_missing_a5_image', 0)} A5-cell recipe(s) lack an A5 image."
    )
    return notes


__all__ = [
    "ASCEND_HARDWARE",
    "CELL_DIMENSIONS",
    "DEFAULT_REPO",
    "MISSING_IMAGE_NOTE",
    "NPU_HARDWARE",
    "RECIPES_ROOT_RELATIVE",
    "RecipeParseError",
    "build_catalog",
    "derive_npu_cells",
    "derive_required_cells",
    "list_recipe_files",
    "parse_recipe_file",
    "parse_recipe_text",
    "summarize_catalog",
]
