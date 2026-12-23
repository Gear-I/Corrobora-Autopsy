"""Run under Jython 2.7 by test_jython.py. Prints the attributes as ASCII JSON."""
import json
import sys

sys.path[:0] = sys.argv[1:3]
import corrobora_bridge as bridge  # noqa: E402

plugin, schemas, result, sha256, exit_code, parser = sys.argv[1:]
schema = bridge._read_json(schemas + "/result.schema.json", 1024 * 1024, "schema")
source = {"autopsy_content_id": 42, "original_name": u"x.crbdemo", "original_path": u"/x",
          "expected_sha256": sha256}
document = bridge.read_result(
    result, int(exit_code), schema, "id-1", source, bridge.load_settings(plugin), parser)
try:
    bridge.contract.load_json_strict(u"[" * 200000)
    raise SystemExit("deep nesting was accepted")
except bridge.contract.ContractError:
    pass
print(json.dumps(list(bridge.result_items(document, u"Allocated")), sort_keys=True))
