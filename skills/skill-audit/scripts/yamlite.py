# -*- coding: utf-8 -*-
"""yamlite: a strict YAML subset parser, standard library only.

The audit tool needs to read SKILL.md frontmatter. The previous version only
handled `key: value` and `key: >`. It silently mis-read nested structures,
sequences, quoted strings and comments, which meant a malformed skill could
pass the audit with a frontmatter the model would never see correctly.

This module replaces it. Design rules:

1. Parse what SKILL.md files realistically contain: block mappings, block
   sequences, nested combinations, block scalars, quoted scalars (including
   ones that wrap across lines), flow collections, comments, scalar anchors,
   and multi-line plain scalars.
2. When a construct falls outside the supported subset, raise YamlError with
   the line number. For an auditor, a loud failure beats a silent misparse.
3. Type resolution follows the YAML 1.2 core schema, not 1.1. `yes`/`no`/`on`
   stay strings, because a skill named `on` must not become a boolean, and
   `2026-11-28` stays a string because a version is not a date object.

Deviations from full YAML, all deliberate:

- No merge keys (`<<`), no tags beyond `!!str/int/float/bool/null`, no
  complex `? key` form.
- One document only; a second `---` ends parsing.
- Flow collections must close on the same line they open.
- A plain scalar stops at a deeper-indented line that looks like `key:`.
  PyYAML rejects that input outright; we treat it as two separate entries.

Round-trip behaviour was checked against PyYAML 6.0.4 with a randomised
differential harness (see tests/test_yamlite.py). PyYAML is a development
oracle only and is never imported at runtime.
"""

from __future__ import annotations

import re

SUPPORTED = """\
block mappings, block sequences, nested combinations, block scalars (| and > with
chomping and indentation indicators), single and double quoted scalars including
ones wrapped across lines, flow sequences and mappings on one line, comments,
scalar anchors and aliases, multi-line plain scalars.
"""

_NULLS = {"", "~", "null", "Null", "NULL"}
_TRUE = {"true", "True", "TRUE"}
_FALSE = {"false", "False", "FALSE"}
_INT_RE = re.compile(r"[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][-+]?[0-9]+)?$")
_HEX_RE = re.compile(r"[-+]?0x[0-9a-fA-F]+$")
_OCT_RE = re.compile(r"[-+]?0o[0-7]+$")
_ANCHOR_ONLY_RE = re.compile(r"^&([A-Za-z0-9_\-]+)$")

# A nesting limit exists because the alternative is a RecursionError from the
# interpreter, which escapes every `except YamlError` in the call chain. 100
# levels is far beyond any real frontmatter and still 5x below the crash point.
MAX_DEPTH = 100


class YamlError(ValueError):
    """Raised when the input is outside the supported subset or malformed."""

    def __init__(self, message: str, line: int | None = None):
        self.line = line
        self.raw_message = message
        where = f"第 {line} 行：" if line else ""
        super().__init__(f"{where}{message}")


class _Line:
    __slots__ = ("indent", "text", "no", "blank")

    def __init__(self, indent: int, text: str, no: int, blank: bool = False):
        self.indent = indent
        self.text = text
        self.no = no
        self.blank = blank

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"_Line({self.indent}, {self.text!r}, {self.no})"


def _strip_comment(s: str) -> str:
    """Remove a trailing `# comment` that is not inside quotes."""
    quote = None
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                if i == 0 or s[i - 1] in " \t:-[{,":
                    quote = ch
            elif ch == "#" and (i == 0 or s[i - 1] in " \t"):
                return s[:i].rstrip()
        i += 1
    return s.rstrip()


def _split_key(text: str):
    """Split `key: value` at the first colon outside quotes and brackets.

    A colon separates only when followed by whitespace or end of line, which is
    what stops `http://x` from being read as a key.
    """
    quote = None
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                if i == 0 or text[i - 1] in " \t":
                    quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0:
                if i + 1 == n or text[i + 1] in " \t":
                    return text[:i].rstrip(), text[i + 1:].lstrip()
        i += 1
    return None, None


def _resolve_scalar(raw: str):
    """Apply YAML 1.2 core schema type resolution to a plain scalar."""
    s = raw.strip()
    if s in _NULLS:
        return None
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    if _INT_RE.match(s):
        try:
            return int(s, 10)
        except ValueError:  # pragma: no cover - defensive
            return s
    if _HEX_RE.match(s):
        return int(s, 16)
    if _OCT_RE.match(s):
        return int(s, 8)
    if _FLOAT_RE.match(s):
        try:
            return float(s)
        except ValueError:  # pragma: no cover
            return s
    return s


def _split_flow(body: str):
    """Split the inside of a flow collection on top-level commas."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = None
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if quote:
            buf.append(ch)
            if quote == '"' and ch == "\\" and i + 1 < n:
                buf.append(body[i + 1])
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < n and body[i + 1] == "'":
                    buf.append(body[i + 1])
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                quote = ch
                buf.append(ch)
            elif ch in "[{":
                depth += 1
                buf.append(ch)
            elif ch in "]}":
                depth -= 1
                buf.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _fold(segments: list[str]) -> str:
    """YAML line folding: a single break becomes a space, blank lines become newlines."""
    out: list[str] = []
    blanks = 0
    for seg in segments:
        if seg == "":
            blanks += 1
            continue
        if out:
            out.append(" " if blanks == 0 else "\n" * blanks)
        out.append(seg)
        blanks = 0
    if blanks:
        out.append("\n" * blanks)
    return "".join(out)


class _Parser:
    def __init__(self, text: str):
        self.anchors: dict[str, object] = {}
        self.raw: list[str] = []
        self.lines: list[_Line] = []
        self.tab_indent: set[int] = set()
        self._depth = 0
        for no, source in enumerate(
            text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), start=1
        ):
            self.raw.append(source)
            stripped = source.lstrip(" ")
            # A tab in the indentation is illegal, but a tab inside a block
            # scalar is ordinary text. Defer the error until the line is
            # actually used as structure; block scalar bodies never are.
            lead = source[: len(source) - len(stripped)] if stripped else ""
            if stripped.startswith("\t") or ("\t" in lead):
                self.tab_indent.add(no - 1)
            indent = len(source) - len(stripped)
            content = _strip_comment(stripped)
            self.lines.append(_Line(indent, content, no, blank=(content == "")))
        self.n = len(self.lines)

    # -- helpers ---------------------------------------------------------

    def _enter(self):
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise YamlError(f"嵌套超过 {MAX_DEPTH} 层，拒绝继续解析")

    def _leave(self):
        self._depth -= 1

    def _next_sig(self, i: int) -> int:
        while i < self.n and self.lines[i].blank:
            i += 1
        if i < self.n and i in self.tab_indent:
            raise YamlError("缩进使用了 Tab，YAML 只允许空格缩进", self.lines[i].no)
        return i

    def _is_seq(self, i: int) -> bool:
        t = self.lines[i].text
        return t == "-" or t.startswith("- ")

    def _parse_child(self, i: int, parent_indent: int):
        j = self._next_sig(i)
        if j >= self.n:
            return None, j
        ln = self.lines[j]
        if ln.indent > parent_indent:
            return self._parse_node(j, ln.indent)
        # A sequence directly under a key may sit at the parent's indentation.
        if ln.indent == parent_indent and self._is_seq(j):
            return self._parse_sequence(j, ln.indent)
        return None, i

    def _parse_node(self, i: int, indent: int):
        j = self._next_sig(i)
        if j >= self.n:
            return None, j
        if self._is_seq(j):
            return self._parse_sequence(j, indent)
        # A document may be a bare scalar. `a:b` is not a mapping, it is a
        # string, and refusing to parse it would be wrong.
        if _split_key(self.lines[j].text)[0] is None:
            ln = self.lines[j]
            value, end = self._parse_inline(ln.text, ln.no, j)
            k = (end + 1) if end is not None else j + 1
            if isinstance(value, str):
                value, k = self._consume_continuation(value, k, indent)
            return value, k
        return self._parse_mapping(j, indent)

    # -- containers ------------------------------------------------------

    def _parse_sequence(self, i: int, indent: int):
        self._enter()
        try:
            return self._parse_sequence_inner(i, indent)
        finally:
            self._leave()

    def _parse_sequence_inner(self, i: int, indent: int):
        items: list[object] = []
        while True:
            i = self._next_sig(i)
            if i >= self.n:
                break
            ln = self.lines[i]
            if ln.indent != indent or not self._is_seq(i):
                if ln.indent > indent:
                    raise YamlError(f"序列项缩进异常（期望 {indent}，实际 {ln.indent}）", ln.no)
                break
            rest = ln.text[1:]
            stripped = rest.lstrip(" ")
            offset = len(rest) - len(stripped)

            if stripped == "":
                value, i = self._parse_child(i + 1, indent)
                items.append(value)
                continue

            # `- &a` followed by an indented block attaches the anchor to a
            # collection, which is valid YAML and used in real compose files.
            anchor = _ANCHOR_ONLY_RE.match(stripped)
            if anchor:
                value, i = self._parse_child(i + 1, indent)
                self.anchors[anchor.group(1)] = value
                items.append(value)
                continue

            # `- - x` opens a nested sequence at the column of the inner dash.
            if stripped == "-" or stripped.startswith("- "):
                new_indent = indent + 1 + offset
                self.lines[i] = _Line(new_indent, stripped, ln.no)
                value, i = self._parse_sequence(i, new_indent)
                items.append(value)
                continue

            if stripped[0] in "|>":
                value, i = self._parse_block_scalar(stripped, i, indent)
                items.append(value)
                continue

            # `- key: value` starts a mapping whose indent is the column of `key`.
            key, _ = _split_key(stripped)
            if key is not None:
                new_indent = indent + 1 + offset
                self.lines[i] = _Line(new_indent, stripped, ln.no)
                value, i = self._parse_mapping(i, new_indent)
                items.append(value)
                continue

            value, end = self._parse_inline(stripped, ln.no, i)
            i = (end + 1) if end is not None else i + 1
            if isinstance(value, str):
                value, i = self._consume_continuation(value, i, indent)
            items.append(value)
        return items, i

    def _parse_mapping(self, i: int, indent: int):
        self._enter()
        try:
            return self._parse_mapping_inner(i, indent)
        finally:
            self._leave()

    def _parse_mapping_inner(self, i: int, indent: int):
        result: dict[str, object] = {}
        while True:
            i = self._next_sig(i)
            if i >= self.n:
                break
            ln = self.lines[i]
            if ln.indent < indent:
                break
            if ln.indent > indent:
                raise YamlError(f"缩进层级不一致（本层 {indent}，此行 {ln.indent}）", ln.no)
            if self._is_seq(i):
                break

            key_text, value_text = _split_key(ln.text)
            if key_text is None:
                raise YamlError(f"无法解析为 `键: 值`：{ln.text!r}", ln.no)

            key = self._parse_scalar_token(key_text, ln.no, None)
            key = "" if key is None else str(key)
            if key in result:
                raise YamlError(f"重复的键 {key!r}", ln.no)

            if value_text == "":
                value, i = self._parse_child(i + 1, indent)
                result[key] = value
                continue

            anchor = _ANCHOR_ONLY_RE.match(value_text.strip())
            if anchor:
                value, i = self._parse_child(i + 1, indent)
                self.anchors[anchor.group(1)] = value
                result[key] = value
                continue

            if value_text[0] in "|>":
                value, i = self._parse_block_scalar(value_text, i, indent)
                result[key] = value
                continue

            value, end = self._parse_inline(value_text, ln.no, i)
            i = (end + 1) if end is not None else i + 1
            if isinstance(value, str):
                value, i = self._consume_continuation(value, i, indent)
            result[key] = value
        return result, i

    # -- scalars ---------------------------------------------------------

    def _consume_continuation(self, first: str, i: int, indent: int):
        """Fold deeper-indented plain lines into one scalar.

        A single line break folds to a space; a blank line becomes a newline,
        which matches what PyYAML produces when it wraps a long string.
        """
        segments = [first]
        added = 0
        while True:
            j = self._next_sig(i)
            if j >= self.n:
                break
            ln = self.lines[j]
            if ln.indent <= indent or self._is_seq(j) or _split_key(ln.text)[0] is not None:
                break
            # Preserve blank lines between continuation segments.
            if j > i:
                segments.extend([""] * (j - i))
            segments.append(ln.text.strip())
            added += 1
            i = j + 1
        if not added:
            return first, i
        return _fold(segments), i

    def _parse_inline(self, text: str, line_no: int, idx: int | None):
        """Parse a value that starts on the current line.

        Returns (value, last_consumed_index). The index is None when the value
        fitted on its own line; a multi-line quoted scalar reports the line it
        ended on so the caller can advance correctly.
        """
        s = text.strip()
        if not s:
            return None, None
        if s.startswith("&"):
            name, _, rest = s[1:].partition(" ")
            name = name.strip()
            if not name:
                raise YamlError("锚点缺少名称", line_no)
            value, end = self._parse_inline(rest, line_no, idx) if rest.strip() else (None, None)
            self.anchors[name] = value
            return value, end
        if s.startswith("*"):
            name = s[1:].strip()
            if name not in self.anchors:
                raise YamlError(f"引用了未定义的锚点 {name!r}", line_no)
            return self.anchors[name], None
        if s.startswith("!!"):
            tag, _, rest = s.partition(" ")
            return self._apply_tag(tag, rest.strip(), line_no), None
        if s.startswith("[") or s.startswith("{"):
            return self._parse_flow(s, line_no), None
        if s[0] in "\"'":
            return self._read_quoted(s, line_no, idx)
        return _resolve_scalar(s), None

    def _apply_tag(self, tag: str, body: str, line_no: int):
        if tag == "!!str":
            return body
        if tag == "!!int":
            try:
                return int(body, 0)
            except ValueError:
                raise YamlError(f"!!int 无法转换 {body!r}", line_no)
        if tag == "!!float":
            try:
                return float(body)
            except ValueError:
                raise YamlError(f"!!float 无法转换 {body!r}", line_no)
        if tag == "!!bool":
            low = body.lower()
            if low in ("true", "yes", "on"):
                return True
            if low in ("false", "no", "off"):
                return False
            raise YamlError(f"!!bool 无法转换 {body!r}", line_no)
        if tag == "!!null":
            return None
        raise YamlError(f"不支持的标签 {tag}", line_no)

    def _scan_quote(self, s: str, quote: str, start: int = 0):
        """Find the closing quote. Returns (content, closed, leftover)."""
        i = start
        n = len(s)
        while i < n:
            ch = s[i]
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                return s[start:i], True, s[i + 1:]
            i += 1
        return s[start:], False, ""

    def _read_quoted(self, s: str, line_no: int, idx: int | None):
        """Read a quoted scalar, following it across line breaks when needed.

        PyYAML wraps long strings this way, so a parser that stops at the first
        line break will silently truncate a description.
        """
        quote = s[0]
        content, closed, leftover = self._scan_quote(s, quote, start=1)
        segments: list[str] = [content]
        consumed = idx

        while not closed:
            if idx is None or consumed is None or consumed + 1 >= self.n:
                raise YamlError("引号字符串未闭合", line_no)
            consumed += 1
            nxt = self.raw[consumed].strip()
            content, closed, leftover = self._scan_quote(nxt, quote, start=0)
            if content.strip() or not closed:
                segments.append(content)

        if leftover.strip() and not leftover.strip().startswith("#"):
            raise YamlError(f"引号闭合后仍有内容：{leftover.strip()!r}", line_no)

        body = content if len(segments) == 1 else _fold([seg.rstrip() for seg in segments])
        end = consumed if (consumed is not None and consumed > (idx or 0)) else None
        return self._unescape(body, quote, line_no), end

    def _unescape(self, text: str, quote: str, line_no: int) -> str:
        if quote == "'":
            return text.replace("''", "'")
        out: list[str] = []
        i = 0
        n = len(text)
        escapes = {
            "n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\",
            "/": "/", "0": "\0", "b": "\b", "f": "\f", " ": " ",
        }
        while i < n:
            ch = text[i]
            if ch != "\\":
                out.append(ch)
                i += 1
                continue
            if i + 1 >= n:
                raise YamlError("双引号字符串以孤立的反斜杠结尾", line_no)
            nxt = text[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt in "uUx":
                width = {"x": 2, "u": 4, "U": 8}[nxt]
                digits = text[i + 2: i + 2 + width]
                if len(digits) != width:
                    raise YamlError("转义序列不完整", line_no)
                try:
                    out.append(chr(int(digits, 16)))
                except ValueError:
                    raise YamlError(f"非法转义 \\{nxt}{digits}", line_no)
                i += 2 + width
                continue
            raise YamlError(f"不认识的转义 \\{nxt}", line_no)
        return "".join(out)

    def _parse_scalar_token(self, s: str, line_no: int, idx: int | None):
        s = s.strip()
        if not s:
            return None
        if s[0] in "\"'":
            return self._read_quoted(s, line_no, idx)[0]
        return _resolve_scalar(s)

    def _parse_flow(self, s: str, line_no: int):
        open_ch = s[0]
        close_ch = "]" if open_ch == "[" else "}"
        if not s.endswith(close_ch):
            raise YamlError("流式集合必须在同一行闭合", line_no)
        body = s[1:-1].strip()
        if open_ch == "[":
            if not body:
                return []
            out = []
            for part in _split_flow(body):
                if not part:
                    continue
                k, v = _split_key(part)
                if k is not None and part[0] not in "\"'[{":
                    out.append({str(self._parse_scalar_token(k, line_no, None)):
                                self._parse_inline(v, line_no, None)[0]})
                else:
                    out.append(self._parse_inline(part, line_no, None)[0])
            return out
        if not body:
            return {}
        out_map: dict[str, object] = {}
        for part in _split_flow(body):
            if not part:
                continue
            k, v = _split_key(part)
            if k is None:
                raise YamlError(f"流式映射缺少冒号：{part!r}", line_no)
            kname = str(self._parse_scalar_token(k, line_no, None))
            if kname in out_map:
                # Same rule as block mappings: a duplicate key is a defect, not
                # a last-one-wins convenience.
                raise YamlError(f"重复的键 {kname!r}", line_no)
            out_map[kname] = self._parse_inline(v, line_no, None)[0]
        return out_map

    def _parse_block_scalar(self, header: str, i: int, parent_indent: int):
        """Handle `|`, `>` and their chomping/indent variants.

        Content is read from the raw lines, because a `#` inside a block scalar
        is literal text, not a comment.
        """
        style = header[0]
        rest = header[1:].strip()
        chomp = "clip"
        explicit_indent = None
        for ch in rest:
            if ch == "-":
                chomp = "strip"
            elif ch == "+":
                chomp = "keep"
            elif ch.isdigit() and ch != "0":
                explicit_indent = int(ch)
            else:
                raise YamlError(f"块标量头部无法解析：{header!r}", self.lines[i].no)

        i += 1
        collected: list[str] = []
        block_indent = parent_indent + explicit_indent if explicit_indent else None

        while i < self.n:
            raw = self.raw[i]
            if raw.strip() == "":
                collected.append("")
                i += 1
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            if block_indent is None:
                if indent <= parent_indent:
                    break
                block_indent = indent
            if indent < block_indent:
                break
            collected.append(raw[block_indent:])
            i += 1

        trailing = 0
        while collected and collected[-1] == "":
            collected.pop()
            trailing += 1

        if not collected:
            return ("" if chomp != "keep" else "\n" * trailing), i

        if style == "|":
            text = "\n".join(collected)
        else:
            folded: list[str] = []
            blanks = 0
            for seg in collected:
                if seg == "":
                    blanks += 1
                    continue
                if folded:
                    folded.append(" " if blanks == 0 else "\n" * blanks)
                folded.append(seg)
                blanks = 0
            text = "".join(folded)

        if chomp == "strip":
            return text, i
        if chomp == "keep":
            return text + "\n" * trailing, i
        return text + ("\n" if trailing >= 1 else ""), i


def loads(text: str):
    """Parse one YAML document. Raises YamlError on malformed or unsupported input."""
    if text is None:
        raise YamlError("输入为 None")
    text = text.lstrip("\ufeff")
    parser = _Parser(text)

    start = parser._next_sig(0)
    if start >= parser.n:
        return None
    if parser.lines[start].text == "---":
        start += 1
    elif parser.lines[start].text.startswith("--- "):
        parser.lines[start] = _Line(0, parser.lines[start].text[4:], parser.lines[start].no)
        start = 0

    start = parser._next_sig(start)
    if start >= parser.n:
        return None
    if parser.lines[start].text == "...":
        return None

    value, idx = parser._parse_node(start, parser.lines[start].indent)
    idx = parser._next_sig(idx)
    if idx < parser.n and parser.lines[idx].text not in ("...", "---"):
        raise YamlError(f"文档在解析结束后仍有内容：{parser.lines[idx].text!r}", parser.lines[idx].no)
    return value


def loads_frontmatter(text: str):
    """Parse the YAML frontmatter block of a Markdown file.

    Returns (meta, body). `meta` is None when the file has no frontmatter.
    Raises YamlError when the frontmatter exists but does not parse.
    """
    if text is None:
        raise YamlError("输入为 None")
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return None, text

    lines = text.split("\n")
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            end = idx
            break
    if end is None:
        raise YamlError("frontmatter 缺少结束标记 ---", 1)

    block = "\n".join(lines[1:end])
    meta = loads(block) if block.strip() else {}
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        raise YamlError("frontmatter 必须是一个映射", 1)
    body = "\n".join(lines[end + 1:])
    return meta, body
