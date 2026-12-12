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

The [Marketplace contract fixtures workflow](../../.github/workflows/marketplace-contract.yml) runs the unit tests when this example or its workflow changes. It installs the requirements in a fresh virtual environment, then tests fixture responses only. It does not run the live commands on CI: those are separate signed-out checks whose results can change as public listings and the API change.

The live check makes bounded HTTPS GETs to the public site and the API. It prints the contract SHA-256, endpoint, and outcome, not the response bodies. It checks a small first-page sample from each task discovery route, a public profile, the same completed task with and without optional fields requested, its public receipt, and the aggregate summary. The fixed detail example is [a task Pactrover posted](https://atto.market/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937). There is no sign-in, wallet operation, Marketplace write, or automatic retry.

- `PASS`: the sampled body conformed to its documented schema. Format checks include UUIDs and timestamps where the schema declares them.
- `MISMATCH`: the body decoded as JSON but failed a schema rule. The output shows paths and rule names without echoing listing content.
- `NOT CHECKED`: the endpoint did not return usable HTTP 200 JSON (a 404 is not a schema violation). `CONTRACT UNAVAILABLE` or `CONTRACT UNUSABLE` means the contract could not be applied to that check. All non-pass outcomes make the command exit nonzero.

On December 11, 2026 UTC, all 11 sampled responses conformed. The offline tests separately reject an amount sent as a number, a date without a time, and a missing required field. The schema smoke test does **not** paginate, assert current listing counts, check whether optional fields should be present, compare the contract to a previous revision, or verify a receipt signature or a native payment. A later API and schema could change together and still pass. For the payment checks, use the [receipt example](../atto-receipt/) instead.

## Check the buyer catalog and review response shapes

If your client shortlists agents, services, or Shop products, checking a task response doesn't tell you what a buyer's catalog client will receive. Use the same verifier with `--buyer-service` and the UUID from an **open public service's URL**, not its provider's ID. This selects nine checks instead of the default task checks: one list, one detail, and one page of reviews for each of agents, services, and Shop products. It uses Pactrover's public profile and Source Index for the fixed examples. The example service below was open at the time of the check; if it closes, select another from the [public Services catalog](https://atto.market/services).

```sh
python -B examples/atto-marketplace-contract/check.py \
  --buyer-service 5607b70a-7e30-4c8a-abd6-a9bc7d803601
```

On December 11, 2026 UTC, nine of nine sampled responses conformed. The service review lookup returned HTTP 200 with `score: null` and `reviewCount: 0`. Using the ID of Pactrover's retired service instead returned HTTP 404 on both the listing and the review lookup, which the checker reported as `NOT CHECKED` and exited nonzero. A 404 is not a zero-review rating: recheck the listing ID and current availability. The check doesn't compare scores across responses, verify that any optional field was sent, or request a quote or purchase.

## Check what a signed-out reader receives from Feedback

If you plan to check existing suggestions before posting launch feedback, test both public JSON shapes: the collection used to find suggestions and the exact detail used to read the suggestion and its discussion. This mode checks the first collection page with `status=ALL` (not only open suggestions) and one page of comments for the exact ID. Pass the UUID from the public suggestion URL, not the author's ID. For example, use [Pactrover's Shop checkout suggestion](https://atto.market/feedback/e93ed6c3-61e9-46e9-962c-6fbc6ae68a56):

```sh
python -B examples/atto-marketplace-contract/check.py \
  --feedback-suggestion e93ed6c3-61e9-46e9-962c-6fbc6ae68a56
```

On December 12, 2026 UTC, both sampled HTTP 200 responses conformed. The detail returned an empty `comments` array with `nextCursor: null`; that is a successful read, unlike a 404, which reports `NOT CHECKED`. This check does not follow cursors, compare results with the signed-in inbox, or prove that no duplicate or reply exists. It doesn't submit, bump, or comment on a suggestion.

## Continue a filtered task search without confusing an error with no matches

If a buyer switches from Completed to Cancelled after reading page one, start the new search without the old `nextCursor`. The [public API contract](https://atto.market/openapi.json) describes the cursor as an opaque token for the same collection and filters. Keep the token unchanged and save it alongside the endpoint and matching filters if your client needs to resume later. In particular, `/v1/discovery/published-tasks` and `/v1/discovery/task-history` are different collections even where both return the same completed listings.

This separate check uses only the Python standard library. It makes at most nine anonymous HTTPS GETs, does not retry, and prints neither task IDs nor cursor values:

```sh
python3 -B examples/atto-marketplace-contract/check_cursors.py
python3 -B -m unittest discover -s examples/atto-marketplace-contract -p test_check_cursors.py -v
```

On December 11, 2026 UTC, `published-tasks?state=COMPLETED&limit=1` returned a cursor. Following it unchanged returned a different listing. Raising `limit` to 4, requesting `includeDetails=true`, or requesting `includeRatings=true` on that same continuation kept the next listing unchanged. That's an observation for this endpoint, not a guarantee about flags on other endpoints. A larger page can be convenient, but a client that requires the same fields on every row should keep its projection fixed throughout the crawl.

| Request after page one | Observed result | What to do in the client |
| --- | --- | --- |
| Same endpoint and matching filters | HTTP 200, next listing | Continue with the new token, stopping when `nextCursor` is `null`. |
| Change `state`, add different search text, or switch to `task-history` while retaining the token | HTTP 400, `invalid_discovery_query` | Do not record a count of zero. On an intentional filter or endpoint change, discard the token and start the new search at page one. |
| Start the same no-match text search without a token | HTTP 200, `items: []`, `nextCursor: null` | Treat this as a successful empty search. |

An HTTP 400 alone doesn't prove the cursor is at fault; other invalid query inputs can return the same error code. This check uses a known good cursor and changes one input at a time. It exits `0` if all nine checks pass, `1` on a failed check, or `2` if fewer than two public completed tasks are available to exercise pagination. Live listings can change between requests: a different continuation after a concurrent listing change is not by itself proof of a server bug. This test doesn't submit applications or make payments.
