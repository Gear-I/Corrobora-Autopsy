# -*- coding: utf-8 -*-
"""Plugin logic that does not need Autopsy.

Runs under Jython 2.7 inside Autopsy, and under Python 3 in the tests. Keep it
valid Python 2.7, limited to the standard library, and free of Java imports.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import hashlib
import io
import json
import os
import time

import corrobora_schema_validator as contract

PLUGIN_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0.0"
PARSER_NAME = "synthetic-demo"
FILE_SUFFIX = ".crbdemo"

RECORD_TYPE = ("CORROBORA_SYNTHETIC_DEMO", "Corrobora SYNTHETIC Demo Record (Not Evidence)")
ISSUE_TYPE = ("CORROBORA_PROCESSING_ISSUE", "Corrobora Processing Issue")
SYNTHETIC_NOTICE = (
    "SYNTHETIC DEMONSTRATION DATA in a format invented by the Corrobora project. "
    "Not a forensic finding."
)

# Exit codes for which the engine's records may be imported.
_IMPORTABLE = {0: "complete", 3: "partial"}

EVIDENCE_NAME = "evidence.bin"
REQUEST_NAME = "request.json"
RESULT_NAME = "result.json"
LOG_NAME = "engine.log"
_WORK_FILES = (EVIDENCE_NAME, REQUEST_NAME, RESULT_NAME, LOG_NAME)
WORK_PREFIX = "corrobora-"
# Windows can keep a stopped engine's files locked for a moment.
_CLEANUP_ATTEMPTS = 20
_CLEANUP_WAIT_SECONDS = 0.25

_SETTING_LIMITS = {
    "engine_timeout_seconds": 86400,
    "max_files_per_data_source": 1000000,
    "max_input_bytes": 64 * 1024 ** 3,
    "max_records": 1000000,
    "max_record_bytes": 16 * 1024 ** 2,
    "max_result_bytes": 512 * 1024 ** 2,
}
_REQUEST_LIMITS = ("max_input_bytes", "max_records", "max_record_bytes", "max_result_bytes")

# Attribute type name -> (kind, display name). TSK_ types already exist in Autopsy.
ATTRIBUTE_TYPES = {
    "TSK_COMMENT": ("string", None),
    "CORROBORA_RECORD_KEY": ("string", "Corrobora Record Key"),
    "CORROBORA_RECORD_ID": ("string", "Record Identifier"),
    "CORROBORA_RECORD_LABEL": ("string", "Record Label"),
    "CORROBORA_RECOVERY_STATUS": ("string", "Recovery Status"),
    "CORROBORA_TIME_ORIGINAL": ("string", "Original Timestamp"),
    "CORROBORA_TIME_UTC": ("string", "Normalized Timestamp (UTC)"),
    "CORROBORA_TIME_INTERPRETATION": ("string", "Timestamp Interpretation"),
    "CORROBORA_SOURCE_SHA256": ("string", "Source File SHA-256"),
    "CORROBORA_HASH_VERIFICATION": ("string", "Export Verification"),
    "CORROBORA_SOURCE_ALLOCATION": ("string", "Source File Allocation"),
    "CORROBORA_PROVENANCE_STATUS": ("string", "Provenance Availability"),
    "CORROBORA_PROVENANCE_LIMITATION": ("string", "Provenance Limitation"),
    "CORROBORA_OFFSET_REFERENCE": ("string", "Offset Relative To"),
    "CORROBORA_BYTE_OFFSET": ("long", "Byte Offset"),
    "CORROBORA_BYTE_LENGTH": ("long", "Byte Length"),
    "CORROBORA_FIELD_DETAILS": ("string", "Field Values and Provenance (JSON)"),
    "CORROBORA_PARSER": ("string", "Parser"),
    "CORROBORA_WARNINGS": ("string", "Warnings"),
    "CORROBORA_ISSUE_SEVERITY": ("string", "Issue Severity"),
    "CORROBORA_ISSUE_CODE": ("string", "Issue Code"),
}


class BridgeError(Exception):
    """A failure with a stable code and a message that is safe to log."""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _read_text(path, limit, code):
    """Read a UTF-8 file, never holding more than ``limit`` bytes."""
    try:
        with io.open(path, "rb") as stream:
            data = stream.read(limit + 1)
    except (IOError, OSError):
        raise BridgeError(code, "A required file could not be read.")
    if len(data) > limit:
        raise BridgeError(code, "A file is larger than the configured limit.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise BridgeError(code, "A file is not valid UTF-8.")


def _read_json(path, limit, code):
    try:
        return contract.load_json_strict(_read_text(path, limit, code))
    except contract.ContractError as error:
        raise BridgeError(code, "Invalid JSON: %s." % error)


# --------------------------------------------------------------------------
# Start-up checks
# --------------------------------------------------------------------------


def load_settings(plugin_dir):
    path = os.path.join(plugin_dir, "config", "plugin.json")
    settings = _read_json(path, 65536, "settings_invalid")
    if not isinstance(settings, dict) or set(settings) != set(_SETTING_LIMITS):
        raise BridgeError("settings_invalid", "config/plugin.json has missing or unknown settings.")
    for name, highest in _SETTING_LIMITS.items():
        value = settings[name]
        whole = isinstance(value, contract._INTEGER) and not isinstance(value, bool)
        if not whole or not 1 <= value <= highest:
            raise BridgeError(
                "settings_invalid", "%s must be a whole number from 1 to %d." % (name, highest)
            )
    return settings


def load_result_schema(plugin_dir):
    path = os.path.join(plugin_dir, "config", "result.schema.json")
    return _read_json(path, 1024 * 1024, "schema_missing")


def platform_name(is_windows, is_linux, architecture):
    if architecture.lower() in ("amd64", "x86_64"):
        if is_windows:
            return "windows-x64"
        if is_linux:
            return "linux-x64"
    raise BridgeError("platform_unsupported", "No engine is available for this platform.")


def locate_engine(plugin_dir, platform):
    """Return the engine path after checking every packaged file's SHA-256.

    This detects a damaged or incomplete installation. It is not protection
    against someone who can write to the plugin folder.
    """
    root = os.path.join(plugin_dir, "bin", platform)
    manifest_path = os.path.join(root, "engine-manifest.json")
    if not os.path.isfile(manifest_path):
        raise BridgeError(
            "engine_missing", "The processing engine for %s is not installed." % platform
        )
    manifest = _read_json(manifest_path, 4 * 1024 * 1024, "engine_manifest_invalid")
    files = manifest.get("files") if isinstance(manifest, dict) else None
    name = manifest.get("executable") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or name not in files:
        raise BridgeError("engine_manifest_invalid", "The engine manifest is not valid.")

    present = set()
    for folder, _, names in os.walk(root):
        for item in names:
            relative = os.path.relpath(os.path.join(folder, item), root).replace(os.sep, "/")
            present.add(relative)
    present.discard("engine-manifest.json")
    if present != set(files):
        raise BridgeError(
            "engine_files_differ", "The engine's files differ from its manifest. Reinstall it."
        )
    for relative in sorted(files):
        if sha256_file(os.path.join(root, *relative.split("/"))) != files[relative]:
            raise BridgeError(
                "engine_files_differ", "The engine's files differ from its manifest. Reinstall it."
            )
    executable = os.path.join(root, *name.split("/"))
    if not os.access(executable, os.X_OK):
        raise BridgeError("engine_not_executable", "The engine file is not marked executable.")
    return executable


def sha256_file(path):
    digest = hashlib.sha256()
    with io.open(path, "rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


# --------------------------------------------------------------------------
# Working folder
# --------------------------------------------------------------------------


def clean_work_dir(base_dir, work_dir):
    """Delete the plugin's own files from one working folder, then the folder.

    Nothing is deleted recursively. Only the four known file names are removed,
    and only from a direct child of ``base_dir`` with the plugin's prefix, so
    an unexpected file makes the cleanup fail instead of being deleted.
    """
    base = os.path.realpath(base_dir)
    target = os.path.realpath(work_dir)
    if os.path.dirname(target) != base or not os.path.basename(target).startswith(WORK_PREFIX):
        raise BridgeError("cleanup_refused", "The working folder is not where it should be.")
    for attempt in range(_CLEANUP_ATTEMPTS):
        if attempt:
            time.sleep(_CLEANUP_WAIT_SECONDS)
        try:
            for name in _WORK_FILES:
                path = os.path.join(target, name)
                if os.path.lexists(path):
                    os.remove(path)
            os.rmdir(target)
            return
        except OSError:
            pass
    raise BridgeError(
        "cleanup_failed", "Temporary evidence copies could not be removed: %s" % target
    )


def write_request(path, request_id, source, input_path, settings):
    """Write the engine request. Evidence names go here, never on a command line."""
    request = {
        "schema": "corrobora-autopsy/request",
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "parser": PARSER_NAME,
        "input_path": input_path,
        "source": source,
        "limits": dict((name, settings[name]) for name in _REQUEST_LIMITS),
    }
    with io.open(path, "wb") as stream:
        stream.write(_canonical(request).encode("ascii"))


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------


def read_result(path, exit_code, schema, request_id, source, settings):
    """Load the engine's output and accept it only if everything agrees."""
    document = _read_json(path, settings["max_result_bytes"], "result_invalid")
    try:
        errors = contract.schema_errors(document, schema)
        errors = errors or contract.result_rule_errors(document)
    except contract.ContractError as error:
        errors = ["%s" % error]
    if errors:
        raise BridgeError("result_invalid", "Invalid engine result: %s." % "; ".join(errors[:5]))

    if document["request_id"] != request_id:
        raise BridgeError("result_mismatch", "The engine result belongs to another request.")
    if _IMPORTABLE.get(exit_code, "failed") != document["status"]:
        raise BridgeError("result_mismatch", "The engine's exit code and status disagree.")
    if document["status"] == "failed":
        issue = document["issues"][0]
        raise BridgeError("engine_" + issue["code"], issue["message"])

    returned = document["source"]
    for name in ("autopsy_content_id", "original_name", "original_path", "expected_sha256"):
        if returned[name] != source[name]:
            raise BridgeError("result_mismatch", "The engine result describes another file.")
    if returned["hash_verification"] != "match":
        raise BridgeError("result_mismatch", "The engine did not verify the evidence hash.")
    if document["parser"]["name"] != PARSER_NAME or not document["parser"]["synthetic"]:
        raise BridgeError("result_mismatch", "The engine used an unexpected parser.")
    return document


def _visible(text):
    """Show NUL characters, which some case databases cannot store."""
    return text.replace("\x00", "\\0")


def _with_key(kind, attributes):
    """Add a key that is equal only for the same result from the same bytes."""
    text = _canonical([kind, attributes])
    key = hashlib.sha256(text.encode("ascii")).hexdigest()
    return [["CORROBORA_RECORD_KEY", key]] + attributes


def _position(provenance):
    items = [
        ["CORROBORA_PROVENANCE_STATUS", provenance["availability"]],
        ["CORROBORA_PROVENANCE_LIMITATION", provenance["limitation"] or "None reported"],
    ]
    if provenance["availability"] == "byte_exact":
        items += [
            ["CORROBORA_OFFSET_REFERENCE", provenance["offset_reference"]],
            ["CORROBORA_BYTE_OFFSET", provenance["byte_offset"]],
            ["CORROBORA_BYTE_LENGTH", provenance["byte_length"]],
        ]
    return items


def record_attributes(document, record, allocation):
    """Turn one engine record into ordered [attribute type, value] pairs."""
    source = document["source"]
    parser = document["parser"]
    fields = dict((field["name"], field) for field in record["fields"])
    label = fields["label"]["parsed_value"]
    time = fields["timestamp"]["timestamp"]
    warnings = list(record["warnings"])
    for field in record["fields"]:
        warnings += field["warnings"]

    attributes = [
        ["TSK_COMMENT", SYNTHETIC_NOTICE],
        ["CORROBORA_RECORD_ID", record["record_identifier"]],
        ["CORROBORA_RECORD_LABEL",
         "(not decodable, see field details)" if label is None else _visible(label)],
        ["CORROBORA_RECOVERY_STATUS", record["recovery_status"]],
        ["CORROBORA_TIME_ORIGINAL",
         "%s (%s)" % (time["original_value"], time["original_encoding"])],
        ["CORROBORA_TIME_UTC", time["normalized_utc"] or "Not available"],
        ["CORROBORA_TIME_INTERPRETATION", time["interpretation"]],
        ["CORROBORA_SOURCE_SHA256", source["sha256"]],
        ["CORROBORA_HASH_VERIFICATION",
         "Exported copy matches the bytes read through Autopsy"],
        ["CORROBORA_SOURCE_ALLOCATION", allocation],
    ]
    attributes += _position(record["provenance"])
    attributes += [
        ["CORROBORA_FIELD_DETAILS", _canonical(record["fields"])],
        ["CORROBORA_PARSER", "%s %s (engine %s)" % (
            parser["name"], parser["version"], document["engine"]["version"])],
        ["CORROBORA_WARNINGS", "; ".join(warnings) or "None reported"],
    ]
    return _with_key("record", attributes)


def issue_attributes(code, message, severity, sha256, offset=None, length=None):
    """Turn a problem into attributes, so it stays in the case and not only in a log."""
    attributes = [
        ["TSK_COMMENT", _visible(message)],
        ["CORROBORA_ISSUE_SEVERITY", severity],
        ["CORROBORA_ISSUE_CODE", code],
        ["CORROBORA_SOURCE_SHA256", sha256 or "Not available"],
        ["CORROBORA_PARSER", "%s (plugin %s)" % (PARSER_NAME, PLUGIN_VERSION)],
    ]
    if offset is not None:
        attributes += [
            ["CORROBORA_OFFSET_REFERENCE", "source_file"],
            ["CORROBORA_BYTE_OFFSET", offset],
            ["CORROBORA_BYTE_LENGTH", length],
        ]
    return _with_key("issue", attributes)


def result_items(document, allocation):
    """Yield (artifact type, attributes) for every record and issue."""
    for record in document["records"]:
        yield RECORD_TYPE, record_attributes(document, record, allocation)
    for issue in document["issues"]:
        yield ISSUE_TYPE, issue_attributes(
            issue["code"], issue["message"], issue["severity"], document["source"]["sha256"],
            issue["byte_offset"], issue["byte_length"],
        )
