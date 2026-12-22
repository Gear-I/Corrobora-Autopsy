# Expected engine output

Exact output for the two synthetic files in `tests/fixtures`. After an intended change to the
output, regenerate a file and **review the difference by hand** before accepting it:

```
corrobora-engine analyze --parser synthetic-demo --input tests/fixtures/sample.crbdemo
```

The values themselves are checked against an independent source, the fixture builder, in
`tests/unit/test_demo_parser.py`.
