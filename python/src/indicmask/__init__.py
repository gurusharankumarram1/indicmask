"""indicmask: find and mask Indian personal data in text."""

from .analyzer import Analyzer
from .errors import (
    ConfigurationError,
    IndicMaskError,
    InputTooLargeError,
    SpecValidationError,
    UnsafePatternError,
)
from .findings import Finding, RawFinding, RecognizerPlugin
from .logging_filter import PIIRedactingFilter
from .masking import Masker, MaskResult
from .proxy import PLACEHOLDER_INSTRUCTION, PrivacyProxy, ProxyResult
from .recognizers import PatternRecognizer
from .session import Session

__version__ = "0.1.1"

__all__ = [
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
