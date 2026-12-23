"""The contract validator, checked against the reference jsonschema package."""

import copy
import json

import corrobora_schema_validator as contract
import jsonschema
import pytest
from conftest import FIXTURES, SCHEMAS

SCHEMA = json.loads((SCHEMAS / "result.schema.json").read_text("utf-8"))
REQUEST_SCHEMA = json.loads((SCHEMAS / "request.schema.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def document():
    from corrobora_engine import cli
    from corrobora_engine.parsers import get_parser
    from corrobora_engine.provenance import SourceDescription, SourceFile
    from corrobora_engine.utilities.limits import Limits
    from corrobora_engine.utilities.options import Options

    parser = get_parser("synthetic-demo")
    with SourceFile(FIXTURES / "damaged.crbdemo", 10**6) as source:
        outcome = parser.parse(source, Limits(), Options())
        described = source.to_dict(SourceDescription(), "not_checked")
    result = cli._result(
        status="partial",
        request_id="r",
        parser=parser,
        options=None,
        source=described,
        outcome=outcome,
    )
    return json.loads(cli._encode(result))


def _paths(value, path=()):
    yield path
    items = (
        value.items()
        if isinstance(value, dict)
        else enumerate(value)
        if isinstance(value, list)
        else ()
    )
    for key, item in items:
        yield from _paths(item, (*path, key))


def _replace(document, path, value):
    changed = copy.deepcopy(document)
    target = changed
    for key in path[:-1]:
        target = target[key]
    if value is _DELETE:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return changed


_DELETE = object()


def test_schemas_are_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    jsonschema.Draft202012Validator.check_schema(REQUEST_SCHEMA)


def test_agrees_with_jsonschema_on_mutated_documents(document):
    reference = jsonschema.Draft202012Validator(SCHEMA)
    assert reference.is_valid(document)
    assert contract.schema_errors(document, SCHEMA) == []
    replacements = (None, True, -1, 2**63, "", "zz", [], {}, {"extra": 1}, _DELETE)
    tried = 0
    for path in list(_paths(document))[1:]:
        for value in replacements:
            changed = _replace(document, path, value)
            mine = contract.schema_errors(changed, SCHEMA) == []
            assert mine == reference.is_valid(changed), (path, value)
            tried += 1
    assert tried > 1000


def test_unknown_schema_keywords_are_refused():
    with pytest.raises(contract.ContractError):
        contract.schema_errors({}, {"type": "object", "minProperties": 1})


@pytest.mark.parametrize(
    "text",
    ["", "{", '{"a":1,"a":2}', "NaN", "[Infinity]", "[" * 40 + "]" * 40, "[" * 200_000],
    ids=["empty", "cut", "duplicate", "nan", "infinity", "deep", "very-deep"],
)
def test_strict_loading_rejects(text):
    with pytest.raises(contract.ContractError):
        contract.load_json_strict(text)


def test_brackets_inside_strings_do_not_count_as_nesting():
    assert contract.load_json_strict(json.dumps(["[" * 500, '\\"{'])) == ["[" * 500, '\\"{']


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("records", 0, "provenance", "byte_offset"), 10**9),
        (("records", 0, "provenance", "byte_offset"), None),
        (("records", 0, "provenance", "availability"), "record_level"),
        (("records", 0, "fields", 0, "raw_hex"), "00"),
        (("records", 0, "fields", 0, "raw_hex"), None),
        (("records", 0, "fields", 0, "provenance", "byte_length"), None),
        (("records", 0, "fields", 0, "parsed_value"), "text"),
        (("records", 0, "fields", 2, "timestamp"), None),
        (("records", 0, "record_index"), 5),
        (("source", "hash_verification"), "match"),
        (("source", "expected_sha256"), "0" * 64),
        (("statistics", "records_returned"), 99),
        (("status",), "complete"),
        (("status",), "failed"),
        (("parser",), None),
        (("issues", 0, "byte_length"), None),
    ],
)
def test_cross_field_rules(document, path, value):
    assert contract.result_rule_errors(document) == []
    changed = _replace(document, path, value)
    assert contract.schema_errors(changed, SCHEMA) == []
    assert contract.result_rule_errors(changed)
