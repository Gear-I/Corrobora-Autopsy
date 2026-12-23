"""Command-line interface of the processing engine.

Standard output carries exactly one JSON document per run (``--version`` and
``--help`` excepted). Diagnostics go to standard error.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from corrobora_engine import ENGINE_NAME, __version__
from corrobora_engine.models import Issue, ParseOutcome, Severity
from corrobora_engine.parsers import PARSERS, ArtifactParser, get_parser
from corrobora_engine.provenance import SourceDescription, SourceFile
from corrobora_engine.schemas import (
    RESULT_SCHEMA_NAME,
    SCHEMA_VERSION,
    load_schema,
    validator,
)
from corrobora_engine.utilities import diagnostics
from corrobora_engine.utilities.errors import EngineError, ExitCode
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options

_LOG = logging.getLogger("corrobora_engine.cli")
_MAX_REQUEST_BYTES = 1024 * 1024
_ENGINE = {"name": ENGINE_NAME, "version": __version__}


def _encode(document: dict[str, Any]) -> bytes:
    """Deterministic, pure-ASCII JSON, so no code page can alter it."""
    text = json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return text.encode("ascii") + b"\n"


def _write(payload: bytes) -> None:
    sys.stdout.buffer.write(payload)
    sys.stdout.buffer.flush()


def _read_bounded(path: Path, limit: int) -> str:
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError as error:
        raise EngineError(
            "document_unreadable",
            f"The JSON document could not be read ({type(error).__name__}).",
            ExitCode.INPUT_ERROR,
        ) from error
    if len(data) > limit:
        raise EngineError(
            "document_too_large", "The JSON document is too large.", ExitCode.LIMIT_EXCEEDED
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise EngineError(
            "document_invalid", "The JSON document is not UTF-8.", ExitCode.INVALID_DOCUMENT
        ) from error


def _contract_errors(document: Any) -> list[str]:
    errors = validator.schema_errors(document, load_schema("result"))
    return errors or validator.result_rule_errors(document)


def _result(
    *,
    status: str,
    request_id: str | None,
    parser: ArtifactParser | None,
    options: Options | None,
    source: dict[str, Any] | None,
    outcome: ParseOutcome,
) -> dict[str, Any]:
    return {
        "schema": RESULT_SCHEMA_NAME,
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "engine": _ENGINE,
        "status": status,
        "parser": parser.describe() if parser else None,
        "options": options.to_dict() if options and parser and parser.uses_options else None,
        "source": source,
        "records": [record.to_dict() for record in outcome.records],
        "issues": [issue.to_dict() for issue in outcome.issues],
        "statistics": {
            "records_declared": outcome.records_declared,
            "records_returned": len(outcome.records),
            "bytes_not_parsed": outcome.bytes_not_parsed,
            "records_examined": outcome.records_examined,
            "records_by_result": (
                None
                if outcome.records_by_result is None
                else [{"result": name, "count": n} for name, n in outcome.records_by_result]
            ),
        },
        "bursts": outcome.bursts.to_dict() if outcome.bursts else None,
        "limitations": list(parser.limitations) if parser else [],
    }


def _load_request(path: Path) -> dict[str, Any]:
    text = _read_bounded(path, _MAX_REQUEST_BYTES)
    try:
        request = validator.load_json_strict(text)
        errors = validator.schema_errors(request, load_schema("request"))
    except validator.ContractError as error:
        raise EngineError(
            "request_invalid", f"Invalid request: {error}", ExitCode.INVALID_DOCUMENT
        ) from error
    if errors:
        raise EngineError(
            "request_invalid", "Invalid request: " + "; ".join(errors), ExitCode.INVALID_DOCUMENT
        )
    return request


def _command_analyze(args: argparse.Namespace) -> ExitCode:
    request_id: str | None = None
    parser: ArtifactParser | None = None
    options: Options | None = None
    source: dict[str, Any] | None = None
    try:
        if args.request is not None:
            request = _load_request(args.request)
            request_id = request["request_id"]
            limits = Limits(**request["limits"])
            parser = get_parser(request["parser"])
            options = Options(**request["options"])
            path = Path(request["input_path"])
            description = SourceDescription(**request["source"])
        else:
            if args.parser is None:
                raise EngineError(
                    "usage", "--parser is required together with --input.", ExitCode.USAGE
                )
            limits = Limits()
            parser = get_parser(args.parser)
            options = Options(
                burst_gap_seconds=args.burst_gap_seconds,
                created_from=args.created_from,
                created_to=args.created_to,
            )
            path = args.input
            description = SourceDescription(original_name=path.name)

        with SourceFile(path, limits.max_input_bytes) as source_file:
            verification = source_file.verify_expected(description.expected_sha256)
            source = source_file.to_dict(description, verification)
            outcome = parser.parse(source_file, limits, options)
            source_file.verify_unchanged()

        document = _result(
            status="partial" if outcome.issues else "complete",
            request_id=request_id,
            parser=parser,
            options=options,
            source=source,
            outcome=outcome,
        )
        payload = _encode(document)
        if len(payload) > limits.max_result_bytes:
            raise EngineError(
                "result_too_large",
                f"The result exceeds the limit of {limits.max_result_bytes} bytes.",
                ExitCode.LIMIT_EXCEEDED,
            )
        errors = _contract_errors(document)
        if errors:
            _LOG.error("the engine produced an invalid result: %s", "; ".join(errors))
            raise EngineError(
                "invalid_engine_result",
                "The engine produced a result that breaks its own contract.",
                ExitCode.INTERNAL_ERROR,
            )
        _LOG.info(
            "%s: %d records, %d issues",
            document["status"],
            len(outcome.records),
            len(outcome.issues),
        )
        _write(payload)
        return ExitCode.PARTIAL if outcome.issues else ExitCode.OK
    except EngineError as error:
        failure = error
        _LOG.error("analysis failed: %s", error.code)
    except Exception as error:
        _LOG.exception("unexpected error")
        failure = EngineError(
            "internal_error",
            f"Unexpected internal error ({type(error).__name__}).",
            ExitCode.INTERNAL_ERROR,
        )

    issue = Issue(Severity.ERROR, failure.code, failure.message[:4096])
    unparsed = source["size_bytes"] if source else 0
    _write(
        _encode(
            _result(
                status="failed",
                request_id=request_id,
                parser=parser,
                options=options,
                source=source,
                outcome=ParseOutcome(issues=[issue], bytes_not_parsed=unparsed),
            )
        )
    )
    return failure.exit_code


def _command_list_parsers(args: argparse.Namespace) -> ExitCode:
    listing = [
        {
            **cls.describe(),
            "description": cls.description,
            "file_patterns": list(cls.file_patterns),
            "limitations": list(cls.limitations),
        }
        for _, cls in sorted(PARSERS.items())
    ]
    _write(_encode({"engine": _ENGINE, "parsers": listing}))
    return ExitCode.OK


def _command_inspect(args: argparse.Namespace) -> ExitCode:
    with SourceFile(args.input, Limits().max_input_bytes) as source_file:
        matching = [name for name, cls in sorted(PARSERS.items()) if cls().matches(source_file)]
        document = {
            "engine": _ENGINE,
            "size_bytes": source_file.size,
            "sha256": source_file.sha256,
            "matching_parsers": matching,
        }
    _write(_encode(document))
    return ExitCode.OK


def _command_validate(args: argparse.Namespace) -> ExitCode:
    try:
        text = _read_bounded(args.document, Limits().max_result_bytes)
        errors = _contract_errors(validator.load_json_strict(text))
    except validator.ContractError as error:
        errors = [str(error)]
    _write(_encode({"valid": not errors, "errors": errors}))
    return ExitCode.INVALID_DOCUMENT if errors else ExitCode.OK


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=ENGINE_NAME,
        description="Corrobora forensic processing engine (Pre-Alpha). Runs offline, read-only.",
    )
    parser.add_argument("--version", action="version", version=f"{ENGINE_NAME} {__version__}")
    parser.add_argument("--verbose", action="store_true", help="more diagnostics on stderr")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list-parsers", help="list the available parsers")
    listing.set_defaults(run=_command_list_parsers)

    inspect = commands.add_parser("inspect", help="hash a file and identify its format")
    inspect.add_argument("input", type=Path)
    inspect.set_defaults(run=_command_inspect)

    analyze = commands.add_parser("analyze", help="parse one file and print a result document")
    given = analyze.add_mutually_exclusive_group(required=True)
    given.add_argument("--request", type=Path, help="JSON request, as written by the plugin")
    given.add_argument("--input", type=Path, help="file to parse; needs --parser")
    analyze.add_argument("--parser", help="parser name, see list-parsers")
    listing_options = analyze.add_argument_group("options of ntfs-mft, only with --input")
    listing_options.add_argument(
        "--burst-gap-seconds",
        type=int,
        default=Options().burst_gap_seconds,
        help="longest pause within one burst (default: %(default)s)",
    )
    listing_options.add_argument("--created-from", help="list only files from this UTC time on")
    listing_options.add_argument("--created-to", help="list only files up to this UTC time")
    analyze.set_defaults(run=_command_analyze)

    validate = commands.add_parser("validate", help="check a result document")
    validate.add_argument("document", type=Path)
    validate.set_defaults(run=_command_validate)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    diagnostics.configure(args.verbose)
    try:
        return int(args.run(args))
    except EngineError as error:
        _LOG.error("%s failed: %s", args.command, error.code)
        _write(_encode({"error": {"code": error.code, "message": error.message}}))
        return int(error.exit_code)
