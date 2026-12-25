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
import re
import time

import corrobora_schema_validator as contract

PLUGIN_VERSION = "0.3.0"
SCHEMA_VERSION = "1.2.0"
MFT_PARSER = "ntfs-mft"
DEMO_PARSER = "synthetic-demo"
FILE_SUFFIX = ".crbdemo"
# Patterns for Autopsy's file search. parser_for() then decides by the exact name.
FILE_SEARCHES = ("$MFT", "%" + FILE_SUFFIX)

RECORD_TYPE = ("CORROBORA_SYNTHETIC_DEMO", "Corrobora SYNTHETIC Demo Record (Not Evidence)")
MFT_TYPE = ("CORROBORA_MFT_CREATED_DIFFERENCE", "Corrobora $MFT Created Time Difference")
MFT_SUMMARY_TYPE = ("CORROBORA_MFT_SUMMARY", "Corrobora $MFT Summary")
MFT_BURST_TYPE = ("CORROBORA_MFT_BURST", "Corrobora $MFT Burst of Differences")
ISSUE_TYPE = ("CORROBORA_PROCESSING_ISSUE", "Corrobora Processing Issue")
SYNTHETIC_NOTICE = (
    "SYNTHETIC DEMONSTRATION DATA in a format invented by the Corrobora project. "
    "Not a forensic finding."
)
MFT_NOTICE = (
    "Observation, not a sign of manipulation by itself. Extracting archives, installers, and copy "
    "or synchronisation tools also cause this difference."
)
BURST_NOTICE = (
    "Calculated, not read from the disk: files that differ and were created close together, going "
    "by $FILE_NAME. Installing or updating software causes such bursts. A changed file can be "
    "part of a large burst."
)
_MFT_RESULTS = {
    "reported": "reported",
    "within_tolerance": "created times equal within 2 seconds",
    "over_limit": "differ, but left out because of the configured limit",
    "outside_time_range": "differ, but outside the configured time range",
    "created_time_not_set": "a created time is not set",
    "no_file_name": "no file name in the record",
    "no_standard_information": "no $STANDARD_INFORMATION in the record",
    "extension_record": "continuation of another record",
    "never_used": "never used",
    "damaged": "damaged, not parsed",
}
_MFT_TIMES = ("created", "modified", "record_changed", "accessed")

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
    "mft_burst_gap_seconds": 31536000,
}
# Set by the examiner to choose what is listed. The time ends may be null.
_GAP_SETTING = "mft_burst_gap_seconds"
_RANGE_SETTINGS = ("mft_created_from", "mft_created_to")
_UTC = re.compile(
    "^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})([.][0-9]{1,7})?Z$")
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
    "CORROBORA_MFT_PATH": ("string", "Path (from $MFT)"),
    "CORROBORA_MFT_DIFFERENCE": ("string", "Created Time Difference"),
    "CORROBORA_MFT_DIFFERENCE_SECONDS": ("long", "Created Time Difference (s, SI minus FN)"),
    "CORROBORA_MFT_SI_CREATED": ("string", "SI Created (UTC)"),
    "CORROBORA_MFT_SI_MODIFIED": ("string", "SI Modified (UTC)"),
    "CORROBORA_MFT_SI_RECORD_CHANGED": ("string", "SI Record Changed (UTC)"),
    "CORROBORA_MFT_SI_ACCESSED": ("string", "SI Accessed (UTC)"),
    "CORROBORA_MFT_FN_CREATED": ("string", "FN Created (UTC)"),
    "CORROBORA_MFT_FN_MODIFIED": ("string", "FN Modified (UTC)"),
    "CORROBORA_MFT_FN_RECORD_CHANGED": ("string", "FN Record Changed (UTC)"),
    "CORROBORA_MFT_FN_ACCESSED": ("string", "FN Accessed (UTC)"),
    "CORROBORA_MFT_BURST_FILES": ("long", "Files in Same Burst"),
    "CORROBORA_MFT_BURST_START": ("string", "Burst Start (UTC)"),
    "CORROBORA_MFT_BURST_END": ("string", "Burst End (UTC)"),
    "CORROBORA_MFT_BURST_LISTED": ("long", "Files Listed From Burst"),
    "CORROBORA_MFT_SETTINGS": ("string", "Settings Used"),
    "CORROBORA_MFT_RECORDS_EXAMINED": ("long", "MFT Records Examined"),
    "CORROBORA_MFT_FILES_REPORTED": ("long", "MFT Records Reported"),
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

# Autopsy lists columns in the order in which attributes are added. These come first.
_MFT_FIRST = ("CORROBORA_MFT_PATH", "CORROBORA_MFT_DIFFERENCE", "CORROBORA_MFT_SI_CREATED",
              "CORROBORA_MFT_FN_CREATED", "TSK_COMMENT", "CORROBORA_RECOVERY_STATUS",
              "CORROBORA_MFT_BURST_FILES")
_DEMO_FIRST = ("CORROBORA_RECORD_LABEL", "CORROBORA_TIME_UTC", "TSK_COMMENT",
               "CORROBORA_RECOVERY_STATUS")
_BURST_FIRST = ("CORROBORA_MFT_BURST_FILES", "CORROBORA_MFT_BURST_START",
                "CORROBORA_MFT_BURST_END", "CORROBORA_MFT_BURST_LISTED")
_SUMMARY_FIRST = ("CORROBORA_MFT_RECORDS_EXAMINED", "CORROBORA_MFT_FILES_REPORTED")
_ISSUE_FIRST = ("CORROBORA_ISSUE_SEVERITY",)


def parser_for(file_name):
    """Return the parser for a file name, or None. The engine then checks the content."""
    if file_name == "$MFT":
        return MFT_PARSER
    if file_name.lower().endswith(FILE_SUFFIX):
        return DEMO_PARSER
    return None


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
    names = set(_SETTING_LIMITS) | set(_RANGE_SETTINGS)
    if not isinstance(settings, dict) or set(settings) != names:
        raise BridgeError("settings_invalid", "config/plugin.json has missing or unknown settings.")
    for name, highest in _SETTING_LIMITS.items():
        value = settings[name]
        whole = isinstance(value, contract._INTEGER) and not isinstance(value, bool)
        if not whole or not 1 <= value <= highest:
            raise BridgeError(
                "settings_invalid", "%s must be a whole number from 1 to %d." % (name, highest)
            )
    ends = [_time_key(name, settings[name]) for name in _RANGE_SETTINGS]
    if None not in ends and ends[0] > ends[1]:
        raise BridgeError("settings_invalid", "mft_created_from is later than mft_created_to.")
    return settings


def _time_key(name, value):
    """Check a UTC time and return it in a form that sorts by time. The engine checks it too."""
    if value is None:
        return None
    match = _UTC.match(value) if contract._is_type(value, "string") else None
    if match is None:
        raise BridgeError(
            "settings_invalid",
            "%s must be null or a UTC time like 2024-01-31T13:45:00.1234567Z." % name)
    return match.group(1), (match.group(2) or ".").ljust(8, "0")


def mft_options(settings):
    return {
        "burst_gap_seconds": settings[_GAP_SETTING],
        "created_from": settings[_RANGE_SETTINGS[0]],
        "created_to": settings[_RANGE_SETTINGS[1]],
    }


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


def write_request(path, request_id, source, input_path, settings, parser):
    """Write the engine request. Evidence names go here, never on a command line."""
    request = {
        "schema": "corrobora-autopsy/request",
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "parser": parser,
        "input_path": input_path,
        "source": source,
        "limits": dict((name, settings[name]) for name in _REQUEST_LIMITS),
        "options": mft_options(settings),
    }
    with io.open(path, "wb") as stream:
        stream.write(_canonical(request).encode("ascii"))


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------


def read_result(path, exit_code, schema, request_id, source, settings, parser):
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
    used = document["parser"]
    if used["name"] != parser or used["synthetic"] != (parser == DEMO_PARSER):
        raise BridgeError("result_mismatch", "The engine used an unexpected parser.")
    if document["options"] != (mft_options(settings) if parser == MFT_PARSER else None):
        raise BridgeError("result_mismatch", "The engine used other settings.")
    return document


def _visible(text):
    """Show NUL characters, which some case databases cannot store."""
    return text.replace("\x00", "\\0")


def _with_key(kind, attributes, first):
    """Add a key that is equal only for the same result from the same bytes.

    The key covers the attributes in the order given. ``first`` only changes the
    order for display. Changing the order before the key is made would give new
    keys, and a repeated run would then add every result a second time.
    """
    text = _canonical([kind, attributes])
    key = hashlib.sha256(text.encode("ascii")).hexdigest()
    shown = sorted(attributes, key=lambda item: (
        first.index(item[0]) if item[0] in first else len(first)))
    return shown + [["CORROBORA_RECORD_KEY", key]]


def key_of(attributes):
    """Return the key that _with_key added."""
    return dict(attributes)["CORROBORA_RECORD_KEY"]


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


def _text(field):
    value = field["parsed_value"]
    return "(not decodable, see field details)" if value is None else _visible(value)


def _parser_text(document):
    return "%s %s (engine %s)" % (
        document["parser"]["name"], document["parser"]["version"], document["engine"]["version"])


def record_attributes(document, record, allocation):
    """Turn one engine record into ordered [attribute type, value] pairs."""
    source = document["source"]
    fields = dict((field["name"], field) for field in record["fields"])
    warnings = list(record["warnings"])
    for field in record["fields"]:
        warnings += field["warnings"]

    if document["parser"]["name"] == MFT_PARSER:
        attributes = _mft_values(record, fields)
    else:
        attributes = _demo_values(record, fields)
    attributes += [
        ["CORROBORA_RECOVERY_STATUS", record["recovery_status"]],
        ["CORROBORA_SOURCE_SHA256", source["sha256"]],
        ["CORROBORA_HASH_VERIFICATION",
         "Exported copy matches the bytes read through Autopsy"],
        ["CORROBORA_SOURCE_ALLOCATION", allocation],
    ]
    attributes += _position(record["provenance"])
    attributes += [
        ["CORROBORA_FIELD_DETAILS", _canonical(record["fields"])],
        ["CORROBORA_PARSER", _parser_text(document)],
        ["CORROBORA_WARNINGS", "; ".join(warnings) or "None reported"],
    ]
    return _with_key("record", attributes, _MFT_FIRST if document["parser"]["name"] == MFT_PARSER
                     else _DEMO_FIRST)


def _demo_values(record, fields):
    time = fields["timestamp"]["timestamp"]
    return [
        ["TSK_COMMENT", SYNTHETIC_NOTICE],
        ["CORROBORA_RECORD_ID", record["record_identifier"]],
        ["CORROBORA_RECORD_LABEL", _text(fields["label"])],
        ["CORROBORA_TIME_ORIGINAL",
         "%s (%s)" % (time["original_value"], time["original_encoding"])],
        ["CORROBORA_TIME_UTC", time["normalized_utc"] or "Not available"],
        ["CORROBORA_TIME_INTERPRETATION", time["interpretation"]],
    ]


def _mft_values(record, fields):
    attributes = [
        ["TSK_COMMENT", MFT_NOTICE],
        ["CORROBORA_RECORD_ID", record["record_identifier"]],
        ["CORROBORA_RECORD_LABEL", _text(fields["file_name"])],
        ["CORROBORA_MFT_PATH", _text(fields["path"])],
        ["CORROBORA_MFT_DIFFERENCE", _text(fields["created_difference"])],
    ]
    ticks = fields["created_difference_ticks"]["parsed_value"]
    if ticks is not None:
        # Rounded towards zero. The full precision is in the text and the field details.
        seconds = abs(ticks) // 10000000
        attributes.append(["CORROBORA_MFT_DIFFERENCE_SECONDS", -seconds if ticks < 0 else seconds])
    for prefix in ("si", "fn"):
        for name in _MFT_TIMES:
            time = fields[prefix + "_" + name]["timestamp"]
            text = time["normalized_utc"] or "Not available: " + time["interpretation"]
            attributes.append(
                ["CORROBORA_MFT_%s_%s" % (prefix.upper(), name.upper()), text])
    attributes += [
        ["CORROBORA_MFT_BURST_FILES", fields["burst_files"]["parsed_value"]],
        ["CORROBORA_MFT_BURST_START", _text(fields["burst_start"])],
    ]
    return attributes


def _has_range(options):
    return options["created_from"] is not None or options["created_to"] is not None


def _settings_text(options):
    text = "Longest pause within a burst: %d s. " % options["burst_gap_seconds"]
    if not _has_range(options):
        return text + "No time range. Files from the smallest bursts are listed first."
    return text + "Only files with a $FILE_NAME created time from %s to %s, in order of time." % (
        options["created_from"] or "the start", options["created_to"] or "the end")


def burst_attributes(document, burst):
    ends = [burst[name]["normalized_utc"] or "Not available: " + burst[name]["interpretation"]
            for name in ("first", "last")]
    return _with_key("burst", [
        ["TSK_COMMENT", BURST_NOTICE],
        ["CORROBORA_MFT_BURST_FILES", burst["files"]],
        ["CORROBORA_MFT_BURST_LISTED", burst["listed"]],
        ["CORROBORA_MFT_BURST_START", ends[0]],
        ["CORROBORA_MFT_BURST_END", ends[1]],
        ["CORROBORA_MFT_SETTINGS", _settings_text(document["options"])],
        ["CORROBORA_SOURCE_SHA256", document["source"]["sha256"]],
        ["CORROBORA_PARSER", _parser_text(document)],
    ], _BURST_FIRST)


def summary_attributes(document):
    """Say what became of every record that was examined, so nothing is left out silently."""
    counts = [(item["result"], item["count"])
              for item in document["statistics"]["records_by_result"]]
    lines = ["%s: %d" % (_MFT_RESULTS.get(name, name), count) for name, count in counts]
    comment = "Every record is counted once. " + "; ".join(lines) + "."
    if _has_range(document["options"]):
        comment += " Burst entries are only added by a run without a time range."
    return _with_key("summary", [
        ["TSK_COMMENT", comment],
        ["CORROBORA_MFT_SETTINGS", _settings_text(document["options"])],
        ["CORROBORA_MFT_RECORDS_EXAMINED", document["statistics"]["records_examined"]],
        ["CORROBORA_MFT_FILES_REPORTED", dict(counts).get("reported", 0)],
        ["CORROBORA_SOURCE_SHA256", document["source"]["sha256"]],
        ["CORROBORA_PARSER", _parser_text(document)],
        ["CORROBORA_WARNINGS", " ".join(document["limitations"]) or "None reported"],
    ], _SUMMARY_FIRST)


def issue_attributes(parser, code, message, severity, sha256, offset=None, length=None):
    """Turn a problem into attributes, so it stays in the case and not only in a log."""
    attributes = [
        ["TSK_COMMENT", _visible(message)],
        ["CORROBORA_ISSUE_SEVERITY", severity],
        ["CORROBORA_ISSUE_CODE", code],
        ["CORROBORA_SOURCE_SHA256", sha256 or "Not available"],
        ["CORROBORA_PARSER", "%s (plugin %s)" % (parser, PLUGIN_VERSION)],
    ]
    if offset is not None:
        attributes += [
            ["CORROBORA_OFFSET_REFERENCE", "source_file"],
            ["CORROBORA_BYTE_OFFSET", offset],
            ["CORROBORA_BYTE_LENGTH", length],
        ]
    return _with_key("issue", attributes, _ISSUE_FIRST)


def counted_as(type_name):
    """What an artifact counts as in the closing message. None: summaries and bursts.

    New artifacts and those already in the case use the same rule, so that the
    totals of a repeated run agree with the first one.
    """
    if type_name == ISSUE_TYPE[0]:
        return "issues"
    if type_name in (MFT_SUMMARY_TYPE[0], MFT_BURST_TYPE[0]):
        return None
    return "records"


def has_room(size, usable, settings):
    """Whether a copy of the file and the largest allowed result both fit."""
    return usable >= size + settings["max_result_bytes"]


def closing_message(found, examined, skipped, counts, cancelled, case_drive_full=False):
    """Return (problems, subject, details) for the message at the end of a run."""
    details = ("Files examined: %d. Records added: %d. Records already in the case: %d. "
               "Processing issues added: %d. Processing issues already in the case: %d. "
               "Files not processed: %d. Files skipped at the configured limit: %d."
               % (examined, counts["new records"], counts["old records"],
                  counts["new issues"], counts["old issues"], counts["failed"], skipped))
    if counts["not recorded"]:
        details += (" Failures that could not be added to the case: %d."
                    % counts["not recorded"])
    if case_drive_full:
        details += (" The drive with the case is full. The case log can be incomplete too. "
                    "Free some space, then run the module again.")
    if cancelled:
        return True, "Cancelled: results are incomplete", (
            "The run was cancelled after %d of %d files. The results in the case are incomplete. "
            "The file being processed at that moment can have some of its results in the case. "
            "Run the module again to add the missing results. " % (examined, found) + details)
    problems = bool(counts["failed"] or counts["new issues"] or skipped)
    return problems, "Finished with problems" if problems else "Finished", details


def result_items(document, allocation):
    """Yield (artifact type, attributes) for the summary, bursts, records and issues."""
    parser = document["parser"]["name"]
    if document["statistics"]["records_by_result"] is not None:
        yield MFT_SUMMARY_TYPE, summary_attributes(document)
    # With a time range the number listed says nothing about the other bursts.
    if document["bursts"] is not None and not _has_range(document["options"]):
        for burst in document["bursts"]["entries"]:
            yield MFT_BURST_TYPE, burst_attributes(document, burst)
    for record in document["records"]:
        yield (MFT_TYPE if parser == MFT_PARSER else RECORD_TYPE,
               record_attributes(document, record, allocation))
    for issue in document["issues"]:
        yield ISSUE_TYPE, issue_attributes(
            parser, issue["code"], issue["message"], issue["severity"],
            document["source"]["sha256"],
            issue["byte_offset"], issue["byte_length"],
        )
