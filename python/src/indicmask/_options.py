"""Checks for the Analyzer's options and for what plugins return."""

from __future__ import annotations

import math
from collections.abc import Iterable

from .errors import ConfigurationError
from .findings import RawFinding, RecognizerPlugin
from .recognizers import ENTITY_NAME
from .transcript import MODES, Mode


def check_threshold(threshold: object) -> float:
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, int | float)
        or math.isnan(threshold)
        or not 0.0 <= threshold <= 1.0
    ):
        raise ConfigurationError("threshold must be a number between 0 and 1")
    return float(threshold)


def check_max_input(max_input_chars: object) -> int:
    if isinstance(max_input_chars, bool) or not isinstance(max_input_chars, int):
        raise ConfigurationError("max_input_chars must be a positive integer")
    if max_input_chars < 1:
        raise ConfigurationError("max_input_chars must be a positive integer")
    return max_input_chars


def entity_set(value: object, option: str, known: frozenset[str]) -> frozenset[str]:
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise ConfigurationError(f"{option} must be a collection of entity names")
    names = frozenset(value)
    unknown = sorted(str(n) for n in names - known)
    if unknown:
        raise ConfigurationError(f"{option}: unknown entity {unknown[0]!r}")
    return names


def valid_entity_list(entities: object) -> bool:
    return (
        isinstance(entities, tuple | list)
        and len(entities) > 0
        and all(isinstance(e, str) and ENTITY_NAME.fullmatch(e) for e in entities)
    )


def check_plugins(plugins: Iterable[RecognizerPlugin]) -> tuple[RecognizerPlugin, ...]:
    checked = tuple(plugins)
    names: set[str] = set()
    for index, plugin in enumerate(checked):
        if not isinstance(plugin, RecognizerPlugin):
            raise ConfigurationError(f"plugin #{index} does not implement RecognizerPlugin")
        if not isinstance(plugin.name, str) or not plugin.name:
            raise ConfigurationError(f"plugin #{index} needs a non-empty name")
        if not valid_entity_list(plugin.entities):
            raise ConfigurationError(f"plugin {plugin.name!r} must list entity names like PHONE")
        if plugin.name in names:
            raise ConfigurationError(f"duplicate plugin name {plugin.name!r}")
        names.add(plugin.name)
    return checked


def check_raw(plugin: RecognizerPlugin, item: object, length: int) -> RawFinding:
    if (
        not isinstance(item, RawFinding)
        or item.entity not in plugin.entities
        or not 0 <= item.start < item.end <= length
        or not 0.0 <= item.score <= 1.0
    ):
        raise ConfigurationError(f"plugin {plugin.name!r} returned an invalid finding")
    return item


def check_transcript(mode: object) -> Mode:
    for known in MODES:
        if mode == known and isinstance(mode, str):
            return known
    raise ConfigurationError("transcript must be one of: auto, on, off")
