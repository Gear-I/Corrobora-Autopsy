# -*- coding: utf-8 -*-
"""Strict JSON loading and validation of the plugin/engine contract.

This one file is used on both sides: by the Python 3 engine, and by the
Autopsy plugin under Jython 2.7, where scripts/package_plugin.py copies it.
Keep it valid Python 2.7 and free of third-party imports.

It supports only the JSON Schema keywords the contract uses, and refuses a
schema that contains any other keyword instead of ignoring it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import re

try:
    _TEXT = (str, unicode)
    _INTEGER = (int, long)
except NameError:  # Python 3
    _TEXT = (str,)
    _INTEGER = (int,)

MAX_NESTING = 32
_MAX_ERRORS = 20
_ANNOTATIONS = frozenset(["$schema", "$id", "$defs", "title", "description"])
_ASSERTIONS = frozenset(
    [
        "$ref", "type", "const", "enum", "pattern", "minLength", "maxLength", "minimum",
        "maximum", "required", "properties", "additionalProperties", "items", "maxItems",
    ]
)
_STRUCTURE = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"|[\[\]{}]')


class ContractError(ValueError):
    """The text is not acceptable JSON, or not a valid contract document."""


def _reject_constant(name):
    raise ContractError("JSON contains the non-standard constant %s" % name)


def _reject_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("JSON contains a duplicate key")
        result[key] = value
    return result


def load_json_strict(text):
    """Parse JSON, rejecting duplicate keys, NaN/Infinity and deep nesting.

    Depth is checked before parsing, because a stack overflow inside Jython is
    a Java error that ordinary exception handling does not catch.
    """
    depth = 0
    for match in _STRUCTURE.finditer(text):
        token = match.group(0)
        if token in ("{", "["):
            depth += 1
            if depth > MAX_NESTING:
                raise ContractError("JSON is nested too deeply")
        elif token in ("}", "]"):
            depth -= 1
    try:
        return json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_reject_duplicates
        )
    except ContractError:
        raise
    except ValueError:
        # The parser's message can quote the input, so it is not repeated.
        raise ContractError("the text is not valid JSON")


def _is_type(value, name):
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, _INTEGER) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, _TEXT)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise ContractError("schema uses unsupported type %r" % name)


def _same(left, right):
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def schema_errors(document, schema):
    """Return a list of 'location: problem' strings. Empty means valid."""
    errors = []
    _check(document, schema, schema, "$", errors)
    return errors


def _check(value, schema, root, where, errors):
    if len(errors) >= _MAX_ERRORS:
        return
    unknown = set(schema) - _ANNOTATIONS - _ASSERTIONS
    if unknown:
        raise ContractError("schema uses unsupported keywords: %s" % ", ".join(sorted(unknown)))

    if "$ref" in schema:
        prefix, name = schema["$ref"].rsplit("/", 1)
        if prefix != "#/$defs":
            raise ContractError("schema uses an unsupported reference")
        _check(value, root["$defs"][name], root, where, errors)

    if "type" in schema:
        names = schema["type"]
        if not isinstance(names, list):
            names = [names]
        if not any(_is_type(value, name) for name in names):
            errors.append("%s: expected %s" % (where, " or ".join(names)))
            return
    if "const" in schema and not _same(value, schema["const"]):
        errors.append("%s: expected %s" % (where, json.dumps(schema["const"])))
    if "enum" in schema and not any(_same(value, option) for option in schema["enum"]):
        errors.append("%s: value is not one of the allowed values" % where)

    if _is_type(value, "string"):
        if len(value) < schema.get("minLength", 0):
            errors.append("%s: text is too short" % where)
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("%s: text is too long" % where)
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append("%s: text does not match the required pattern" % where)
    elif _is_type(value, "integer"):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: number is too small" % where)
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: number is too large" % where)
    elif _is_type(value, "object"):
        _check_object(value, schema, root, where, errors)
    elif _is_type(value, "array"):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append("%s: too many items" % where)
        if "items" in schema:
            for index, item in enumerate(value):
                _check(item, schema["items"], root, "%s[%d]" % (where, index), errors)
                if len(errors) >= _MAX_ERRORS:
                    return


def _check_object(value, schema, root, where, errors):
    properties = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in value:
            errors.append("%s: missing %s" % (where, name))
    if schema.get("additionalProperties", True) is False:
        # Names come from untrusted input, so only the count is reported.
        extra = len([name for name in value if name not in properties])
        if extra:
            errors.append("%s: %d unexpected properties" % (where, extra))
    for name in sorted(properties):
        if name in value:
            _check(value[name], properties[name], root, "%s.%s" % (where, name), errors)


# --------------------------------------------------------------------------
# Rules that JSON Schema alone does not express
# --------------------------------------------------------------------------


def result_rule_errors(document):
    """Check rules between fields of a schema-valid result document."""
    errors = []
    status = document["status"]
    source = document["source"]
    records = document["records"]
    issues = document["issues"]
    has_error = any(issue["severity"] == "error" for issue in issues)

    if status == "failed":
        if records:
            errors.append("a failed result must not contain records")
        if not has_error:
            errors.append("a failed result must contain an error")
    else:
        if source is None or document["parser"] is None:
            errors.append("a result with this status needs a source and a parser")
        if (status == "complete") != (not issues):
            errors.append("the status does not agree with the issues")

    if source is not None:
        matches = source["expected_sha256"] == source["sha256"]
        if source["hash_verification"] == "match" and not matches:
            errors.append("the hash verification says 'match' but the hashes differ")
        if source["hash_verification"] == "not_checked" and source["expected_sha256"] is not None:
            errors.append("an expected hash was supplied but not checked")

    size = source["size_bytes"] if source is not None else None
    if document["statistics"]["records_returned"] != len(records):
        errors.append("the record count does not agree with the records")
    examined = document["statistics"]["records_examined"]
    results = document["statistics"]["records_by_result"]
    if (examined is None) != (results is None):
        errors.append("examined records and their results must be given together")
    elif results is not None and sum([item["count"] for item in results]) != examined:
        errors.append("the results do not account for every examined record")
    if document["bursts"] is not None:
        _burst_errors(document["bursts"], results, errors)
    for position, record in enumerate(records):
        where = "records[%d]" % position
        if record["record_index"] != position:
            errors.append("%s: record_index is out of order" % where)
        _provenance_errors(record["provenance"], size, where, errors)
        for number, field in enumerate(record["fields"]):
            _field_errors(field, size, "%s.fields[%d]" % (where, number), errors)
        if len(errors) >= _MAX_ERRORS:
            break
    for number, issue in enumerate(issues):
        _range_errors(
            issue["byte_offset"], issue["byte_length"], size, "issues[%d]" % number, errors
        )
    return errors[:_MAX_ERRORS]


def _burst_errors(bursts, results, errors):
    counts = dict((item["result"], item["count"]) for item in results or [])
    listed = counts.get("reported", 0)
    differ = listed + counts.get("over_limit", 0) + counts.get("outside_time_range", 0)
    entries = bursts["entries"]
    if sum([item["files"] for item in entries]) + bursts["files_omitted"] != differ:
        errors.append("the bursts do not account for every file that differs")
    total = sum([item["listed"] for item in entries])
    # Omitted bursts can contain listed files, so the total is only exact without them.
    if total > listed or (not bursts["bursts_omitted"] and total != listed):
        errors.append("the bursts do not agree with the number of files listed")
    if any(item["listed"] > item["files"] for item in entries):
        errors.append("a burst lists more files than it has")


def _field_errors(field, size, where, errors):
    _provenance_errors(field["provenance"], size, where, errors)
    kind = field["value_type"]
    value = field["parsed_value"]
    if (kind == "timestamp") != (field["timestamp"] is not None):
        errors.append("%s: timestamp details do not agree with the value type" % where)
    if value is not None and not _is_type(value, "string" if kind == "string" else "integer"):
        errors.append("%s: the parsed value does not have the stated type" % where)
    if kind == "timestamp" and value is not None:
        errors.append("%s: timestamps belong in the timestamp object" % where)
    raw = field["raw_hex"]
    position = field["provenance"]
    if position["availability"] == "byte_exact" and position["byte_length"] is not None:
        if raw is None:
            errors.append("%s: byte_exact provenance without the raw bytes" % where)
        elif len(raw) != 2 * position["byte_length"]:
            errors.append("%s: raw bytes and byte length differ" % where)


def _provenance_errors(item, size, where, errors):
    position = (item["offset_reference"], item["byte_offset"], item["byte_length"])
    if item["availability"] == "byte_exact":
        if None in position:
            errors.append("%s: byte_exact provenance is incomplete" % where)
        elif item["offset_reference"] == "source_file":
            _range_errors(item["byte_offset"], item["byte_length"], size, where, errors)
    else:
        if position != (None, None, None):
            errors.append("%s: a byte position is given without byte_exact provenance" % where)
        if not item["limitation"]:
            errors.append("%s: missing provenance is not explained" % where)


def _range_errors(offset, length, size, where, errors):
    if (offset is None) != (length is None):
        errors.append("%s: offset and length must be given together" % where)
    elif offset is not None and size is not None and offset + length > size:
        errors.append("%s: the byte range is outside the source file" % where)
