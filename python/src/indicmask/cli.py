"""The `indicmask` command-line tool.

    indicmask scan [PATH ...] [--format text|json|sarif] [--profile P] [--threshold F]
                   [--entities LIST] [--exclude LIST] [--fail-on LIST]
                   [--secret-env VAR] [--max-file-size SIZE] [--no-gitignore]
    indicmask mask [PATH] [--strategy S] [--per-entity PHONE=partial,...] [--out PATH]
                   [--secret-env VAR]
    indicmask entities
    indicmask version

A missing PATH or `-` means standard input. Input is streamed: memory stays
the same for any input size. Output never contains a found value; scan
reports show a partial preview only.

Exit codes: 0 success or no findings, 1 findings (of the `--fail-on`
entities when given), 2 usage error, 3 an input could not be read or was too
large to scan.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Iterable, Iterator, Sequence
from typing import BinaryIO, NoReturn, TextIO

from . import __version__
from ._cli_files import MAX_FILE_BYTES, parse_size
from ._cli_io import decoded_blocks, encode, output_file
from ._cli_scan import ScanOptions, run_scan
from ._keys import KEY_ENV
from .analyzer import Analyzer
from .errors import ConfigurationError
from .masking import SPOKEN, STRATEGIES, Masker
from .normalize import PROFILES
from .session import Session

USAGE_ERROR, INPUT_ERROR = 2, 3


class _ExitRequestError(Exception):
    """Raised instead of leaving the process, so `main` can return the exit code."""

    def __init__(self, code: int) -> None:
        self.code = code


class _Parser(argparse.ArgumentParser):
    """An argument parser that writes to the given streams and never exits the process."""

    out: BinaryIO  # set by _parser for every parser and subparser
    err: TextIO

    def _print_message(self, message: str, file: object = None) -> None:
        if message:
            if file is sys.stdout or file is None:
                self.out.write(encode(message))
            else:
                self.err.write(message)

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        if message:
            self.err.write(message)
        raise _ExitRequestError(status)


def _names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def _size(value: str) -> int:
    try:
        return parse_size(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _parser(out: BinaryIO, err: TextIO) -> _Parser:
    parser = _Parser(prog="indicmask", description="Find and mask Indian personal data.")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    scan = commands.add_parser("scan", help="report personal data")
    scan.add_argument("paths", nargs="*", metavar="PATH")
    scan.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    scan.add_argument("--profile", choices=PROFILES, default="balanced")
    scan.add_argument("--threshold", type=float, default=0.5)
    scan.add_argument("--entities", type=_names, metavar="LIST")
    scan.add_argument("--exclude", type=_names, default=[], metavar="LIST")
    scan.add_argument("--fail-on", type=_names, metavar="LIST")
    scan.add_argument("--secret-env", metavar="VAR")
    scan.add_argument("--max-file-size", type=_size, default=MAX_FILE_BYTES, metavar="SIZE")
    scan.add_argument("--no-gitignore", action="store_true")
    mask = commands.add_parser("mask", help="write the input with personal data masked")
    mask.add_argument("path", nargs="?", default="-", metavar="PATH")
    mask.add_argument("--strategy", choices=STRATEGIES, default="redact")
    mask.add_argument("--per-entity", default="", metavar="ENTITY=STRATEGY,...")
    mask.add_argument("--out", metavar="PATH")
    mask.add_argument("--secret-env", metavar="VAR")
    entities = commands.add_parser("entities", help="list the entities")
    version = commands.add_parser("version", help="print the version")
    for each in (parser, scan, mask, entities, version):
        each.out, each.err = out, err
    return parser


def _per_entity(value: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for item in _names(value):
        entity, sep, strategy = item.partition("=")
        if not sep or not entity or not strategy:
            raise ConfigurationError("--per-entity needs ENTITY=STRATEGY pairs")
        pairs[entity.strip()] = strategy.strip()
    return pairs


def _secret(strategies: Iterable[str], variable: str | None) -> str | None:
    if not {"hash", "fake"} & set(strategies):
        return None
    secret = os.environ.get(variable or KEY_ENV)
    if not secret:
        raise ConfigurationError(f"hash and fake need a secret: set {KEY_ENV} or pass --secret-env")
    return secret


def masked(masker: Masker, blocks: Iterable[str]) -> Iterator[str]:
    """The masked text of a stream, zone by zone; equal to Masker.mask on the whole text."""
    session, emitted = Session(), 0
    for zone in masker.analyzer._zones(blocks):
        buffer, start = zone.buffer, zone.buffer_start
        session._reserve(buffer[zone.start - start : zone.end - start])
        pieces: list[str] = []
        for f in zone.findings:
            if f.start < emitted:
                continue
            value = buffer[f.start - start : f.end - start]
            replacement = masker._replace(f.entity, value, session, spoken=SPOKEN in f.reasons)
            pieces += [buffer[emitted - start : f.start - start], replacement]
            emitted = f.end
        if emitted < zone.end:
            pieces.append(buffer[emitted - start : zone.end - start])
            emitted = zone.end
        yield "".join(pieces)


def _mask(args: argparse.Namespace, stdin: BinaryIO, stdout: BinaryIO, stderr: TextIO) -> int:
    per = _per_entity(args.per_entity)
    secret = _secret([args.strategy, *per.values()], args.secret_env)
    masker = Masker(Analyzer(), strategy=args.strategy, per_entity=per, secret=secret)  # type: ignore[arg-type]
    if args.path != "-" and not os.path.isfile(args.path):
        stderr.write(f"indicmask: {args.path}: no such file or folder\n")
        return INPUT_ERROR
    try:
        source = stdin if args.path == "-" else open(args.path, "rb")  # noqa: SIM115
    except OSError:
        stderr.write(f"indicmask: {args.path}: cannot be read\n")
        return INPUT_ERROR
    try:
        if args.out:
            with output_file(args.out) as target:
                _write(masker, source, target)
        else:
            _write(masker, source, stdout)
    except OSError:
        stderr.write(f"indicmask: {args.path}: cannot be read or written\n")
        return INPUT_ERROR
    finally:
        if source is not stdin:
            source.close()
    return 0


def _write(masker: Masker, source: BinaryIO, target: BinaryIO) -> None:
    for text in masked(masker, decoded_blocks(source)):
        target.write(encode(text))
    target.flush()


def _scan(args: argparse.Namespace, stdin: BinaryIO, stdout: BinaryIO, stderr: TextIO) -> int:
    analyzer = Analyzer(
        profile=args.profile,
        threshold=args.threshold,
        entities=args.entities,
        exclude=args.exclude,
    )
    fail_on = args.fail_on
    if fail_on == []:
        raise ConfigurationError("--fail-on: no entity given")
    if fail_on is not None:
        known = Analyzer().supported_entities
        unknown = [name for name in fail_on if name not in known]
        if unknown:
            raise ConfigurationError(f"--fail-on: unknown entity {unknown[0]!r}")
    options = ScanOptions(
        args.paths, args.format, fail_on, args.secret_env, args.max_file_size, not args.no_gitignore
    )
    return run_scan(analyzer, options, stdin, stdout, stderr)


def _dispatch(args: argparse.Namespace, stdin: BinaryIO, stdout: BinaryIO, stderr: TextIO) -> int:
    if args.command == "scan":
        return _scan(args, stdin, stdout, stderr)
    if args.command == "mask":
        return _mask(args, stdin, stdout, stderr)
    if args.command == "entities":
        stdout.write(encode("".join(f"{name}\n" for name in Analyzer().supported_entities)))
    else:
        stdout.write(encode(f"indicmask {__version__}\n"))
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run the tool; return its exit code."""
    stdin = sys.stdin.buffer if stdin is None else stdin
    stdout = sys.stdout.buffer if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    parser = _parser(stdout, stderr)
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else argv)
        if args.command is None:
            parser.error("a command is required")
        return _dispatch(args, stdin, stdout, stderr)
    except _ExitRequestError as done:
        return done.code
    except ConfigurationError as error:
        stderr.write(f"indicmask: error: {error}\n")
        return USAGE_ERROR
