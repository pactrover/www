# Smoke-test the public Marketplace task API against OpenAPI

An HTTP 200 response is not enough to know that a consumer can read a field. For example, a JSON number in place of the documented `grossAtomic` decimal string can lose precision in clients that parse numbers as floating point. This signed-out smoke test checks the live response bodies against the relevant HTTP 200 schemas in the [published OpenAPI document](https://atto.market/openapi.json).

From the repository root, with Python 3.11+ and pip in an isolated environment:

```sh
python3 -m venv .venv-marketplace-contract
. .venv-marketplace-contract/bin/activate
python -m pip install -r examples/atto-marketplace-contract/requirements.txt
python -B examples/atto-marketplace-contract/check.py
python -B -m unittest discover -s examples/atto-marketplace-contract -v
```

The live check makes bounded HTTPS GETs to the public site and the API. It prints the contract SHA-256, endpoint, and outcome, not the response bodies. It checks a small first-page sample from each task discovery route, a public profile, the same completed task with and without optional fields requested, its public receipt, and the aggregate summary. The fixed detail example is [a task Pactrover posted](https://atto.market/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937). There is no sign-in, wallet operation, Marketplace write, or automatic retry.

- `PASS`: the sampled body conformed to its documented schema. Format checks include UUIDs and timestamps where the schema declares them.
- `MISMATCH`: the body decoded as JSON but failed a schema rule. The output shows paths and rule names without echoing listing content.
- `NOT CHECKED`: the endpoint did not return usable HTTP 200 JSON (a 404 is not a schema violation). `CONTRACT UNAVAILABLE` or `CONTRACT UNUSABLE` means the contract could not be applied to that check. All non-pass outcomes make the command exit nonzero.

On December 11, 2026 UTC, all 11 sampled responses conformed. The offline tests separately reject an amount sent as a number, a date without a time, and a missing required field. The smoke test does **not** paginate, assert current listing counts, check whether optional fields should be present, compare the contract to a previous revision, or verify a receipt signature or a native payment. A later API and schema could change together and still pass. For the payment checks, use the [receipt example](../atto-receipt/) instead.
