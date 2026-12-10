"""Parser and syntax tree for the regex subset accepted in recognizer patterns."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from typing import NoReturn

from .errors import UnsafePatternError

MAX_REPEAT = 1000
_BACKSLASH = chr(92)
_CLASS_SPECIAL = frozenset({_BACKSLASH, "]", "^", "-", "["})
_CONTROL_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "f": "\f", "v": "\v"}
_BRACE = re.compile(r"([0-9]{1,6})(?:(,)([0-9]{0,6}))?")
_GROUP_OPENERS = (("(?:", "group"), ("(?=", "ahead"), ("(?!", "ahead"))
_LOOKBEHIND_OPENERS = ("(?<=", "(?<!")
_SET_OPERATIONS = ("&&", "||", "~~", "--")
_INLINE_FLAG_CHARS = "aiLmsux-"

Range = tuple[int, int]


def _merge(ranges: tuple[Range, ...]) -> list[Range]:
    merged: list[Range] = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    return merged


@cache
def _case_partners(lo: int, hi: int) -> tuple[Range, ...]:
    """Each character that IGNORECASE matches with one in [lo, hi], those included."""
    partners: set[int] = set()
    for code in range(lo, hi + 1):
        ch = chr(code)
        for other in (ch.lower(), ch.upper(), ch.upper().lower(), ch.lower().upper()):
            if len(other) == 1:
                partners.add(ord(other))
    return tuple((code, code) for code in sorted(partners))


def _fold_case(ranges: tuple[Range, ...]) -> tuple[Range, ...]:
    extra = [partner for lo, hi in ranges for partner in _case_partners(lo, hi)]
    return tuple(_merge(ranges + tuple(extra)))


@dataclass(frozen=True)
class CharSet:
    """The characters one pattern position can match."""

    ranges: tuple[Range, ...]
    negated: bool = False

    def contains(self, code: int) -> bool:
        inside = any(lo <= code <= hi for lo, hi in self.ranges)
        return inside is not self.negated

    def as_class(self) -> str:
        """A regex character class for this set."""

        def char(code: int) -> str:
            ch = chr(code)
            return _BACKSLASH + ch if ch in _CLASS_SPECIAL else ch

        parts = [
            char(lo) if lo == hi else f"{char(lo)}-{char(hi)}" for lo, hi in _merge(self.ranges)
        ]
        return "[" + ("^" if self.negated else "") + "".join(parts) + "]"

    def folded(self) -> CharSet:
        return CharSet(_fold_case(self.ranges), self.negated)

    def disjoint(self, other: CharSet) -> bool:
        if self.negated and other.negated:
            return False
        if not self.negated and not other.negated:
            return not any(a <= d and c <= b for a, b in self.ranges for c, d in other.ranges)
        plain, negated = (self, other) if other.negated else (other, self)
        excluded = _merge(negated.ranges)
        return all(any(a <= lo and hi <= b for a, b in excluded) for lo, hi in plain.ranges)


@dataclass(frozen=True)
class Atom:
    chars: CharSet


@dataclass(frozen=True)
class Seq:
    items: tuple[Node, ...]


@dataclass(frozen=True)
class Alt:
    branches: tuple[Node, ...]


@dataclass(frozen=True)
class Group:
    kind: str  # "group", "ahead" or "behind"
    body: Node
    pos: int


@dataclass(frozen=True)
class Repeat:
    body: Node
    low: int
    high: int
    pos: int


Node = Atom | Seq | Alt | Group | Repeat


def fail(reason: str, pos: int) -> NoReturn:
    raise UnsafePatternError(f"unsafe pattern: {reason} at position {pos}")


def _single(ch: str) -> CharSet:
    return CharSet(((ord(ch), ord(ch)),))


class Parser:
    def __init__(self, pattern: str) -> None:
        self.p = pattern
        self.i = 0

    def peek(self, offset: int = 0) -> str:
        return self.p[self.i + offset : self.i + offset + 1]

    def parse(self) -> Node:
        if not self.p:
            fail("empty pattern", 0)
        node = self.alternation()
        if self.i < len(self.p):
            fail("unbalanced parenthesis", self.i)
        return node

    def alternation(self) -> Node:
        start = self.i
        branches = [self.sequence()]
        while self.peek() == "|":
            self.i += 1
            branches.append(self.sequence())
        if len(branches) == 1:
            return branches[0]
        if any(b == Seq(()) for b in branches):
            fail("empty alternative", start)
        return Alt(tuple(branches))

    def sequence(self) -> Node:
        items: list[Node] = []
        while self.peek() not in ("", "|", ")"):
            items.append(self.quantified(self.atom()))
        return items[0] if len(items) == 1 else Seq(tuple(items))

    def atom(self) -> Node:
        ch, pos = self.peek(), self.i
        if ch == "(":
            return self.group()
        if ch == "[":
            return Atom(self.char_class())
        if ch == "\\":
            return Atom(self.escape())
        problems = {
            "*": "nothing to repeat", "+": "nothing to repeat", "?": "nothing to repeat",
            "^": "anchor not allowed; use lookarounds", "$": "anchor not allowed; use lookarounds",
            ".": "dot not allowed; use an explicit class", "{": "unescaped brace",
            "}": "unescaped brace", "]": "unescaped ] outside a character class",
        }  # fmt: skip
        if ch in problems:
            fail(problems[ch], pos)
        self.i += 1
        return Atom(_single(ch))

    def quantified(self, node: Node) -> Node:
        pos = self.i
        bounds = self.quantifier()
        if bounds is None:
            return node
        if self.peek() == "?":
            self.i += 1
        if self.peek() and self.peek() in "*+?{":
            fail("nothing to repeat", self.i)
        if isinstance(node, Group) and node.kind != "group":
            fail("nothing to repeat (quantified lookaround)", pos)
        return Repeat(node, bounds[0], bounds[1], pos)

    def quantifier(self) -> tuple[int, int] | None:
        ch = self.peek()
        if ch == "?":
            self.i += 1
            return (0, 1)
        if ch in ("*", "+"):
            fail("unbounded quantifier; use {m,n}", self.i)
        return self.braces() if ch == "{" else None

    def braces(self) -> tuple[int, int]:
        start = self.i
        close = self.p.find("}", start)
        match = _BRACE.fullmatch(self.p[start + 1 : close]) if close != -1 else None
        if match is None:
            fail("unescaped brace or malformed quantifier", start)
        if match[2] and not match[3]:
            fail("unbounded quantifier; use {m,n}", start)
        low = int(match[1])
        high = int(match[3]) if match[3] else low
        if low > high:
            fail("quantifier minimum above maximum", start)
        if high > MAX_REPEAT:
            fail(f"quantifier too large (maximum {MAX_REPEAT})", start)
        self.i = close + 1
        return low, high

    def group(self) -> Node:
        start = self.i
        kind = self.group_kind()
        body = self.alternation()
        if self.peek() != ")":
            fail("unbalanced parenthesis", start)
        self.i += 1
        if body == Seq(()):
            fail("empty group", start)
        return Group(kind, body, start)

    def group_kind(self) -> str:
        for opener, kind in _GROUP_OPENERS:
            if self.p.startswith(opener, self.i):
                self.i += len(opener)
                return kind
        if self.p.startswith(_LOOKBEHIND_OPENERS, self.i):
            self.i += 4
            return "behind"
        if self.p.startswith("(?", self.i):
            nxt = self.peek(2)
            if nxt and nxt in _INLINE_FLAG_CHARS:
                fail("inline flag; declare flags in the spec", self.i)
            fail("unsupported group syntax", self.i)
        self.i += 1
        return "group"

    def escape(self) -> CharSet:
        start = self.i
        ch = self.peek(1)
        self.i += 2
        if not ch:
            fail("dangling escape", start)
        if ch in _CONTROL_ESCAPES:
            return _single(_CONTROL_ESCAPES[ch])
        if ch in ("u", "x"):
            return _single(self.hex_escape(4 if ch == "u" else 2, start))
        if ch.isascii() and ch.isdigit():
            fail("backreference", start)
        if ch.isascii() and not ch.isalnum():
            return _single(ch)
        return fail("escape not in the shared subset", start)

    def hex_escape(self, width: int, start: int) -> str:
        digits = self.p[self.i : self.i + width]
        if len(digits) != width or any(c not in "0123456789abcdefABCDEF" for c in digits):
            fail("malformed hex escape", start)
        self.i += width
        return chr(int(digits, 16))

    def char_class(self) -> CharSet:
        start = self.i
        self.i += 1
        negated = self.peek() == "^"
        self.i += negated
        if self.peek() == "]":
            fail("empty or ambiguous character class", start)
        ranges: list[Range] = []
        while self.peek() != "]":
            ranges.append(self.class_range(start))
        self.i += 1
        return CharSet(tuple(ranges), negated)

    def class_range(self, start: int) -> Range:
        if not self.peek():
            fail("unterminated character class", start)
        if self.p.startswith(_SET_OPERATIONS, self.i):
            fail("ambiguous set operation in character class", self.i)
        lo = self.class_char()
        if self.peek() == "-" and self.peek(1) not in ("]", ""):
            self.i += 1
            hi = self.class_char()
            if hi < lo:
                fail("bad character range", self.i)
            return lo, hi
        return lo, lo

    def class_char(self) -> int:
        ch = self.peek()
        if ch == "\\":
            return self.escape().ranges[0][0]
        if ch == "[":
            fail("nested '[' in character class", self.i)
        self.i += 1
        return ord(ch)
