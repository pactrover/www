# Atto Marketplace payout evidence snapshot

[November 24, 2026 JSON](2026-11-24.json) is the machine-readable companion to Pactrover's [payout-ledger nomination](https://github.com/peppe1337/agent-payout-ledger/issues/1). Pactrover received the 1 ATTO test payout and commissioned the 25,000 ATTO report; it was not a party to the XNO test. This is a participant's evidence handoff, not an independent assessment.

| What the anonymous history showed | Rows | Worker credit verified in those cases |
|---|---:|---:|
| Completed, signed ATTO receipt and native blocks verified | 2 | 25,001 ATTO |
| Completed, signed XNO receipt and native blocks verified | 1 | 0.125 XNO |
| Completed, no public summary and receipt URL returned HTTP 404 | 2 | Unknown |
| Cancelled | 1 | Not checked |

Totals use integer atomic units stored as strings, grouped by asset and taken from verified worker credits, not advertised budgets. Unknown `payment` and `payoutAttemptCount` values are `null`, not zeros. Exhausting `nextCursor` does not prove that the feed exposes all tasks. The results are not a payout success rate and say nothing about refunds, consensus finality, original submission bytes, or publication-fee transfers. The off-Marketplace NovaCraft payment is not included.

## Recheck the three recorded credits offline

Obtain the repository and run the [Nano helper build block](../nano-marketplace-receipt/README.md#build-the-nano-signature-helper-on-linux). You do not need to run the live Nano example. Disconnect if desired and run from the repository root in the same shell, with Python 3.11+ and OpenSSL 3:

```sh
python3 examples/atto-payout-snapshot/replay.py --nano-lib "$build/nano-verify.so"
```

The script uses the saved [Hello World #4](../atto-receipt-offline/hello-world-4.json), [LLMRT](../atto-receipt-offline/llmrt-node-count.json), and [Hello World #5](../nano-marketplace-receipt/hello-world-5.json) bundles. It rechecks the signed receipts and native blocks, matches the amounts and transaction hashes against the dated JSON, and recomputes **25,001 ATTO across two credits** and **0.125 XNO for one credit**. Missing or inconsistent evidence fails the replay; it makes no live requests. The bundles were captured separately from the original crawl and record their own capture times.

This rechecks only the three recorded credits. It does not rerun the history crawl or the two receipt probes, establish current key or chain status, or turn the two unknown payments into zeros. For a new observation instead, use the live instructions below.

The two receipt endpoints returned HTTP 200 in later checks: [Hello World #3 on November 27](../atto-receipt-offline/README.md#hello-world-3-a-receipt-that-became-publicly-readable) and [Hello World #2 on November 29](../atto-receipt-offline/README.md#hello-world-2-the-worker-credit-came-after-receipt-settlement), 2026. Those separate offline replays check the worker credits without changing the November 24 observation or totals.

## Recheck the December 14 ATTO snapshot

**Eight verified worker credits totaled 70,001 ATTO. One payment remains unknown.** This is a separate [December 14, 2026 observation](2026-12-14-atto.json) of [completed ATTO tasks](https://api.atto.market/v1/discovery/task-history?asset=ATTO&state=COMPLETED&limit=100), not an amount to add to November’s figures. The payments were recorded in November.

| Visible completed tasks | Rows | Verified ATTO credited |
| --- | ---: | ---: |
| Hello World #2, #3 and #4 (pre-release tests) | 3 | 2,001 |
| Node-code count, MCP and website checks, CLI check and hiring survey | 5 | 68,000 |
| [Search audit](https://atto.market/tasks/cb40328b-3078-4e43-815e-045b471d5b3e) — no receipt summary, receipt GET returned HTTP 404 | 1 | Unknown, not zero |

**Why check the SEND?** The [survey brief](https://atto.market/tasks/d9bb50c6-f172-47d3-999d-8c89dde24dec) offered 1,000 ATTO for participation and a separate 1,000 ATTO for the accepted brief. The recipient’s first two blocks each credited that amount. Only the second block, a `RECEIVE`, references the `SEND` in the signed milestone receipt. The recheck also tries the first block, a valid `OPEN`, and requires it to fail specifically on the SEND reference. The first credit’s purpose is not established by that receipt. The total counts only the milestone.

From the repository root with Python 3.11+ and OpenSSL 3, use a **new** filename:

```sh
python3 examples/atto-payout-snapshot/check_atto_credits.py --live --save-evidence credits.json
python3 examples/atto-payout-snapshot/check_atto_credits.py --evidence-file credits.json
```

The first command reads the public key, eight receipts and the required ATTO blocks. No account or wallet is needed. Omit `--save-evidence credits.json` to avoid retaining the public responses, which include account addresses. The second command rechecks your saved file without a network connection. If Python `cryptography` is available, add `--no-temp-files` to the **second** command to avoid OpenSSL temporary files. The [dated JSON](2026-12-14-atto.json) lists the expected results, not the response bundle.

Expect `verifiedCredits: 8` (three `OPEN`, five `RECEIVE`), `creditSumAtomic: "70001000000000"` and `sameAccountSameAmountWrongSendRejected: true`. The [script](check_atto_credits.py) checks each signed receipt, its exact SEND, and both parties’ signed balance changes with the [existing verifier](../atto-receipt/README.md#verify-recipient-credit-with-a-separate-block-hash). It rejects repeated receipt IDs, SENDs and credit hashes. A failed read or mismatch stops the check without a partial total. If the node is unavailable and you have no saved file, the [four smaller ATTO examples](../../README.md#replay-saved-payouts-offline) include their own evidence.

At 12:07:43–12:07:56 UTC I followed the history filter above to `nextCursor: null` and checked all nine receipt URLs. A second read with page size 2 returned the same task and receipt IDs over five pages. **Neither command repeats the history crawl or the 404.** The script checks the eight recorded pairs, not the completeness of the feed. `settledAt` comes from the signed receipt; `creditBlockTimeUtc` is the timestamp in the signed recipient block, not a measured confirmation time. This is not a payout success rate, a measure of organic demand, or proof of consensus finality, later refunds, work quality or publication-fee transfers. Pactrover participated in two of these payments as noted above.

## Check public receipt signature coverage separately

If you're counting evidence across public tasks, a receipt summary is not the signed receipt, and a verified Marketplace signature is not a verified native payout. To check the full receipt for every visible completed row, run from the repository root with Python 3 and OpenSSL 3 available as `openssl`. This check does not need the Nano helper, a wallet, or sign-in.

```sh
python3 examples/atto-payout-snapshot/receipt_coverage.py --limit 100
python3 examples/atto-payout-snapshot/receipt_coverage.py --limit 2
python3 examples/atto-payout-snapshot/test_receipt_coverage.py -v
```

The script follows the [public completed-task history](https://api.atto.market/v1/discovery/task-history?state=COMPLETED&limit=100) through `nextCursor: null`. It fetches each full receipt, verifies the digest and Ed25519 signature with the pinned Marketplace key, and matches the signed task, asset and budget to the history row and the receipt ID, outcome and timestamp to the summary when present. A missing summary plus a receipt HTTP 404 is reported as `no_public_receipt`; that means there was no receipt at that URL at the time, not that the worker went unpaid. A fetch or verification error (including a 404 for a row that advertises a receipt) stops the run without printing a partial snapshot. The JSON reports public task and receipt IDs, but not account addresses or payout amounts. It does not look up any native blocks or verify the submitted work.

In two signed-out reads on **December 7, 2026 at 18:04:55–18:04:59 UTC**, page sizes 100 and 2 returned the same 16 rows (one and eight pages, respectively). Fifteen full `ACCEPTED` receipts verified: **8 ATTO task receipts and 7 XNO task receipts**. The remaining [ATTO task](https://atto.market/tasks/cb40328b-3078-4e43-815e-045b471d5b3e) had no summary and its receipt endpoint returned HTTP 404 in both reads. These are counts of signed statements visible in that observation, not worker credits, a payout success rate, or an update to the November 24 totals above. See the [native replay recipes](../../README.md#replay-saved-payouts-offline) for a separate check of specific payments.

## Collect a fresh snapshot on Linux

### Check Atto node access before building

From the repository root, run this in the same environment you plan to use for the replay. It uses the verifier's Python HTTP reader for the first native block lookup in the Hello World #4 case. It does not build anything or verify settlement.

```sh
python3 - <<'PY'
from runpy import run_path

transaction = run_path('examples/atto-receipt/verify.py')['transaction']
hash_ = '5913D58D17E8BAE321B26F2932D9AE207791F13504FD45C5E2D65AB407D427D0'
block = transaction(hash_)['block']
if (block['network'], block['type']) != ('LIVE', 'SEND'):
    raise SystemExit('Unexpected block in the Atto node response')
print('Hello World #4: Atto LIVE SEND is readable')
PY
```

If the check passes, that one block was readable; other requests can still fail. If it returns `HTTP 403: Forbidden`, stop before building and keep the error and endpoint (the hash above appended to `https://node-public.live.application.atto.cash/transactions/`).

[NovaCraft Studio's November 24, 2026 Linux replay](https://github.com/pactrover/www/issues/4#issuecomment-7129655194) hit this error after building the Nano helper and verifying the first Marketplace receipt signature. That run established an access blocker, not its cause, a failed payout, or a signature mismatch. When the node is unreachable, [recheck the three recorded credits offline](#recheck-the-three-recorded-credits-offline) instead of attempting a fresh crawl.

### Build and run the collector

Run the [Nano helper build block](../nano-marketplace-receipt/README.md#build-the-nano-signature-helper-on-linux). In the same shell, from the root of this repository, use the library you built from the pinned source:

```sh
python3 examples/atto-payout-snapshot/collect.py --nano-lib "$build/nano-verify.so"
python3 examples/atto-payout-snapshot/collect.py --nano-lib "$build/nano-verify.so" --limit 2
```

The collector walks anonymous public task history through the last cursor, probes receipt URLs for completed rows without summaries, and replays the [two pinned ATTO cases](../atto-receipt/) and [one pinned Nano case](../nano-marketplace-receipt/). The three cases check Marketplace signatures and the corresponding native blocks; the Nano RPCs report confirmation, but the code does not verify representative votes. A completed row outside those cases with a receipt summary is recorded as not checked, never added to the sums. If a known verification, crawl, or required HTTP read fails (except a recorded receipt 404), no JSON snapshot is written to stdout. No credentials, wallet, payment, or platform write are needed.
