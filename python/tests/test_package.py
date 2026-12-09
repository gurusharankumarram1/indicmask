"""The installed package exposes a minimal, typed public surface."""

from __future__ import annotations

import importlib.metadata
import importlib.resources

import indicmask


def test_version_matches_installed_metadata() -> None:
    assert importlib.metadata.version("indicmask") == indicmask.__version__


def test_version_is_a_plain_semver_string() -> None:
    parts = indicmask.__version__.split(".")
    assert len(parts) == 3
    assert all(p.isdigit() for p in parts)


def test_public_api_is_exactly_the_declared_names() -> None:
    assert indicmask.__all__ == [
        "PLACEHOLDER_INSTRUCTION",
        "Analyzer",
        "ConfigurationError",
        "Finding",
        "IndicMaskError",
        "InputTooLargeError",
        "MaskResult",
        "Masker",
        "PIIRedactingFilter",
        "PatternRecognizer",
        "PrivacyProxy",
        "ProxyResult",
        "RawFinding",
        "RecognizerPlugin",
        "Session",
        "SpecValidationError",
        "UnsafePatternError",
        "__version__",
    ]


def test_package_ships_type_marker() -> None:
    marker = importlib.resources.files("indicmask") / "py.typed"
    assert marker.is_file()


def test_package_has_no_runtime_dependencies() -> None:
    assert importlib.metadata.requires("indicmask") in (None, [])
