"""Static safety check for recognizer regular expressions.

Patterns must stay inside a small subset that behaves the same in Python `re`
and JavaScript `RegExp` and cannot backtrack catastrophically:

- groups: `(...)`, `(?:...)`, lookahead and fixed-width lookbehind only;
- no inline flags, backreferences, anchors, `.` or class shorthands;
- every quantifier has an upper bound (at most 1000);
- a repeated group may not contain an alternation, and a variable-width part
  inside it needs a mandatory character that it cannot match, so the engine
  always knows where one repetition ends;
- in any sequence, variable-width parts that can match the same characters,
  with no mandatory part between them that neither can match, may together
  split a text in at most AMBIGUITY_LIMIT ways.

The checker parses the pattern itself instead of trusting a regex engine, so
the same rules can be applied to custom patterns at run time.
"""

from __future__ import annotations

import re

from ._regex_ast import Alt, Atom, CharSet, Group, Node, Parser, Repeat, Seq, fail
from .errors import UnsafePatternError

AMBIGUITY_LIMIT = 10_000
_EVERYTHING = CharSet((), negated=True)
_NOTHING = CharSet(())

__all__ = [
    "CharSet",
    "Parser",
    "check_pattern",
    "lookahead_width",
    "pattern_alphabet",
    "required_count",
    "width",
]


def width(node: Node) -> tuple[int, int]:
    if isinstance(node, Atom):
        return 1, 1
    if isinstance(node, Seq):
        widths = [width(item) for item in node.items]
        return sum(w[0] for w in widths), sum(w[1] for w in widths)
    if isinstance(node, Alt):
        widths = [width(b) for b in node.branches]
        return min(w[0] for w in widths), max(w[1] for w in widths)
    if isinstance(node, Group):
        return (0, 0) if node.kind != "group" else width(node.body)
    low, high = width(node.body)
    return low * node.low, high * node.high


def _children(node: Node) -> tuple[Node, ...]:
    if isinstance(node, Seq):
        return node.items
    if isinstance(node, Alt):
        return node.branches
    if isinstance(node, Group | Repeat):
        return (node.body,)
    return ()


def _contains_alt(node: Node) -> bool:
    return isinstance(node, Alt) or any(_contains_alt(c) for c in _children(node))


def _flatten(node: Node) -> list[Node]:
    if isinstance(node, Seq):
        return [leaf for item in node.items for leaf in _flatten(item)]
    if isinstance(node, Group) and node.kind == "group":
        return _flatten(node.body)
    return [node]


def _atom_of(node: Node) -> Atom | None:
    while isinstance(node, Group) and node.kind == "group":
        node = node.body
    return node if isinstance(node, Atom) else None


class _Checker:
    def __init__(self, ignore_case: bool) -> None:
        self.ignore_case = ignore_case

    def chars(self, atom: Atom) -> CharSet:
        return atom.chars.folded() if self.ignore_case else atom.chars

    def check(self, node: Node) -> None:
        if isinstance(node, Group) and node.kind == "behind":
            low, high = width(node.body)
            if low != high:
                fail("lookbehind must have a fixed width", node.pos)
        if isinstance(node, Repeat) and node.high > 1:
            self.check_repeat_body(node.body, node.pos)
        if isinstance(node, Seq):
            self.check_sequence(node)
        for child in _children(node):
            self.check(child)

    def check_repeat_body(self, body: Node, pos: int) -> None:
        if _contains_alt(body):
            fail("repeat over an alternation", pos)
        items = _flatten(body)
        mandatory: list[tuple[int, CharSet]] = []
        variable: list[tuple[int, CharSet]] = []
        for index, item in enumerate(items):
            atom = _atom_of(item.body if isinstance(item, Repeat) else item)
            low, high = width(item)
            if low != high and atom is None:
                fail("nested variable-width repeat", pos)
            if atom is None:
                continue
            if low >= 1:
                mandatory.append((index, self.chars(atom)))
            if low != high:
                variable.append((index, self.chars(atom)))
        for index, chars in variable:
            if not any(i != index and chars.disjoint(m) for i, m in mandatory):
                fail("nested variable-width repeat without a disjoint separator", pos)

    def alphabet(self, node: Node) -> CharSet:
        """Every character `node` can consume."""
        ranges: list[tuple[int, int]] = []
        for atom in _consumed_atoms(node):
            chars = self.chars(atom)
            if chars.negated:
                return _EVERYTHING
            ranges += chars.ranges
        return CharSet(tuple(ranges))

    def edge(self, node: Node, last: bool) -> CharSet:
        """Every character that can be the first (or, with `last`, the final) one consumed."""
        if isinstance(node, Atom):
            return self.chars(node)
        if isinstance(node, Group):
            return self.edge(node.body, last) if node.kind == "group" else _NOTHING
        if isinstance(node, Repeat):
            return self.edge(node.body, last) if node.high else _NOTHING
        if isinstance(node, Alt):
            return _union(*(self.edge(branch, last) for branch in node.branches))
        result = _NOTHING
        for item in reversed(node.items) if last else node.items:
            result = _union(result, self.edge(item, last))
            if width(item)[0] >= 1:
                break
        return result

    def check_sequence(self, node: Seq) -> None:
        alphabet = tails = _NOTHING
        splits = 1
        for item in _flatten(node):
            low, high = width(item)
            chars = self.alphabet(item)
            if low >= 1 and chars.disjoint(alphabet):
                alphabet, tails, splits = _NOTHING, _NOTHING, 1
            alphabet = _union(alphabet, chars)
            if low == high:
                continue
            count = high - low + 1
            if self.edge(item, last=False).disjoint(tails):
                splits = max(splits, count)
            elif (splits := splits * count) > AMBIGUITY_LIMIT:
                fail("ambiguous variable-width parts without a disjoint separator", _pos(item))
            tails = _union(tails, self.edge(item, last=True))


def _pos(node: Node) -> int:
    return node.pos if isinstance(node, Group | Repeat) else 0


def _union(*sets: CharSet) -> CharSet:
    if any(chars.negated for chars in sets):
        return _EVERYTHING
    return CharSet(tuple(r for chars in sets for r in chars.ranges))


def check_pattern(pattern: str, *, ignore_case: bool = False) -> None:
    """Raise UnsafePatternError unless `pattern` is inside the safe subset."""
    if not isinstance(pattern, str):
        raise UnsafePatternError("unsafe pattern: pattern must be a string")
    _Checker(ignore_case).check(Parser(pattern).parse())
    try:
        re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise UnsafePatternError(
            f"unsafe pattern: rejected by the regex engine at position {exc.pos}"
        ) from None


def _required(node: Node, target: frozenset[int]) -> int:
    if isinstance(node, Atom):
        inside = not node.chars.negated and all(
            code in target for lo, hi in node.chars.ranges for code in range(lo, hi + 1)
        )
        return 1 if inside else 0
    if isinstance(node, Seq):
        return sum(_required(item, target) for item in node.items)
    if isinstance(node, Alt):
        return min(_required(branch, target) for branch in node.branches)
    if isinstance(node, Group):
        return _required(node.body, target) if node.kind == "group" else 0
    return node.low * _required(node.body, target)


def required_count(pattern: str, chars: str) -> int:
    """Fewest characters from `chars` that any match of `pattern` contains."""
    return _required(Parser(pattern).parse(), frozenset(map(ord, chars)))


def _consumed_atoms(node: Node) -> list[Atom]:
    if isinstance(node, Atom):
        return [node]
    if isinstance(node, Group) and node.kind != "group":
        return []
    return [atom for child in _children(node) for atom in _consumed_atoms(child)]


def pattern_alphabet(pattern: str, *, ignore_case: bool = False) -> CharSet | None:
    """Every character a match can consume, or None when that is unbounded."""
    ranges: list[tuple[int, int]] = []
    for atom in _consumed_atoms(Parser(pattern).parse()):
        chars = atom.chars.folded() if ignore_case else atom.chars
        if chars.negated:
            return None
        ranges += chars.ranges
    return CharSet(tuple(ranges))


def _lookaheads(node: Node) -> list[Node]:
    own = [node.body] if isinstance(node, Group) and node.kind == "ahead" else []
    return own + [body for child in _children(node) for body in _lookaheads(child)]


def lookahead_width(pattern: str) -> int:
    """Characters after a match that a lookahead may read."""
    return max((width(body)[1] for body in _lookaheads(Parser(pattern).parse())), default=0)
