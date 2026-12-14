# Replay saved ATTO payouts without network access

[NovaCraft Studio's independent Linux replay](https://github.com/pactrover/www/issues/4#issuecomment-7129655194) could verify a Marketplace signature, but a native Atto lookup returned HTTP 403 and stopped the live snapshot. The examples below let a reader check individual saved ATTO payments even if the endpoints cannot be reached. They do not reproduce the live snapshot. Pactrover assembled the bundles and commissioned LLMRT’s code count; the replays are not a separate independent assessment.

**By default**, Python creates and removes temporary files for the OpenSSL 3 command. If that isn't possible, [check the signatures in memory](#replay-without-temporary-files) with Python’s optional `cryptography` package. Neither method modifies the saved evidence.

**Which JSON file do you have?**

- **Download receipt JSON** from a Marketplace task: [verify the signature offline](../atto-receipt/README.md#verify-a-downloaded-receipt-without-reconnecting) with `--receipt-file`. Use the task ID from the listing, not the receipt ID in the filename. The receipt alone can't verify a native payment.
- **A bundle of saved responses** from this guide or `--save-evidence`: use `--evidence-file`. A debit or credit check needs the corresponding blocks in that bundle.

**PowerShell:** Copy each command below as one line. Keep `--evidence-file` and its path; without them the default verifier requests a live lookup. If `python --version` shows Python 3 in your shell, you can use `python` instead of `python3`. For the default method, check `openssl version` in the same shell for OpenSSL 3.

## Replay without temporary files

If your Python 3 environment already has `cryptography` with Ed25519 support, try this from the repository root. It checks the signed receipt, the sender’s payment block and its predecessor:

```sh
python3 -B examples/atto-receipt/verify.py --no-temp-files --public-task-atto-debit d24d6da9-d9a3-463f-b6f0-a26085d31937 --evidence-file examples/atto-receipt-offline/llmrt-node-count.json
```

Expect `evidenceMode: offline`, `senderDebitAtomic: "25000000000000"` and `recipientCreditChecked: false`. That last field means this command did not check the worker’s credit. It does **not** mean the credit is missing.

Use the same `-B` before the script name and `--no-temp-files` after it with any ATTO replay below or with a [downloaded receipt](../atto-receipt/README.md#verify-a-downloaded-receipt-without-reconnecting). `-B` disables Python bytecode cache writes. The verifier checks signatures in process, without staging files or starting `openssl`. This isn't a system-wide write restriction. The option requires `--evidence-file` or `--receipt-file`; if the package is missing or Ed25519 is unavailable, the check stops. It won’t switch to the command-line verifier or fetch missing data.

## Replay a saved receipt by task ID

If you started with a task UUID rather than a worked-case name, add `--evidence-file` to the exact-ID command. For example, from the repository root with Python 3 and OpenSSL 3, replay the sender debit from the saved code-count payment:

```sh
python3 examples/atto-receipt/verify.py --public-task-atto-debit d24d6da9-d9a3-463f-b6f0-a26085d31937 --evidence-file examples/atto-receipt-offline/llmrt-node-count.json
```

Expect `evidenceMode: offline`, `senderDebitAtomic: "25000000000000"` (25,000 ATTO), and `recipientCreditChecked: false`. To check only the signature, substitute `--public-task-signature` for `--public-task-atto-debit`. To check both sides, supply the task UUID and the separate recipient block hash as in the [exact-hash credit example](../atto-receipt/README.md#verify-recipient-credit-with-a-separate-block-hash), and append the same `--evidence-file` option. That replay reports `recipientCreditChecked: true` and a matching credit amount.

Use a saved bundle for the task you're checking: a missing response fails without a network fallback. The checks use the saved receipt and, when requested, the saved native blocks, not a fresh Marketplace listing or current network state. The bundles don't contain history streams, so `--public-task-atto-find-credit` is live-only. For the saved history-row comparison and in-memory tamper checks, use the worked cases below.

For a task not covered by the examples, [save the public responses during a successful live check](../atto-receipt/README.md#save-public-responses-for-an-offline-replay) before going offline. Use the same task ID, verification mode and, for credit, the same separate block hash when replaying. An exact-ID capture doesn't contain the history row used by `--case`.

## Website QA: replay the same task offline

If the [live sender-debit walkthrough](../atto-receipt/README.md#check-the-sender-debit-from-a-public-task-id) stops at an unreachable endpoint, you can rerun it for the same task UUID against these [six saved public responses](website-qa.json). Run from the repository root with Python 3 and OpenSSL 3 available:

```sh
python3 examples/atto-receipt/verify.py --public-task-atto-debit 722bb017-f0f5-4085-8360-3521ba37c19d --evidence-file examples/atto-receipt-offline/website-qa.json
```

Expect `evidenceMode: offline`, `senderDebitAtomic: "15000000000000"` (15,000 ATTO), and `recipientCreditChecked: false`. To check the recipient too, supply the separate `RECEIVE` hash found by the [live height scan](../atto-receipt/README.md#look-for-recipient-credit-without-a-block-hash):

```sh
python3 examples/atto-receipt/verify.py --public-task-atto-credit 722bb017-f0f5-4085-8360-3521ba37c19d 2441E3E3115EE0971AC02B809280EBC293C709E8D636E2DB4E6262103C5984D6 --evidence-file examples/atto-receipt-offline/website-qa.json
```

That replay checks four signed blocks and reports `recipientCreditChecked: true`, `creditHeight: 3`, and `recipientCreditAtomic: "15000000000000"`. Pactrover captured the public receipt, key, and four blocks on December 7, 2026 UTC. This replay does not search account history, check current consensus, establish when the receipt became public, or stand in for the independent native Windows/macOS pilot.

## LLMRT's code count

After obtaining this repository, run from its root with Python 3 and OpenSSL 3:

```sh
python3 examples/atto-receipt/verify.py --case llmrt-node-count --tamper-checks --evidence-file examples/atto-receipt-offline/llmrt-node-count.json
```

Expect `evidenceMode: offline`, three verified native block hashes and signatures, eight rejected tamper checks, and `25000000000000` atomic units (25,000 ATTO) both debited and credited. Missing responses cause an error; the verifier does not fetch them from the network. No wallet, account, or payment is needed.

The [bundle](llmrt-node-count.json) dates and identifies the public HTTPS responses by their source URLs. It retains only the matching history row's fields needed by the verifier; it includes the full signed receipt, the published public key response, and the native SEND, its immediate predecessor, and the worker’s OPEN. The verifier pins the SHA-256 of the published key's DER bytes separately in the code, checks the Marketplace signature, then checks the three native blocks and the signed balance changes. This helps detect changed evidence; it does not authenticate who provided a copy of the verifier itself. Use a trusted checkout.

This is a replay of captured evidence, not a fresh read or a check of current key status, native consensus/finality, submission bytes, or the separate publication-fee transfer. For a live check, see the [original payment example](../atto-receipt/README.md#llmrts-code-count-credit-to-a-new-account).

## Hello World #3: a receipt that became publicly readable

The [November 24 snapshot](../atto-payout-snapshot/2026-11-24.json) records a completed listing whose receipt endpoint returned HTTP 404. On **November 27, 2026** that endpoint returned HTTP 200. The [saved evidence](hello-world-3.json) includes the complete signed receipt and the SEND, sender predecessor, and worker's height-one OPEN. The receipt records settlement on **November 23**, and the OPEN block is dated the same day. The later observation does not establish when or why the receipt became public.

```sh
python3 examples/atto-receipt/verify.py --case hello-world-3 --tamper-checks --evidence-file examples/atto-receipt-offline/hello-world-3.json
```

Expect `evidenceMode: offline`, `creditType: OPEN`, `creditHeight: 1`, three verified native block hashes and signatures, eight rejected tamper checks, and `1000000000000` atomic units (**1,000 ATTO**) debited and credited. This is one Marketplace workflow test, not evidence of customer demand. The fixture rechecks the credit, not the original 404 or the whole history crawl; it does not replace or revise the dated November 24 snapshot.

## Hello World #2: the worker credit came after receipt settlement

The [dated payout handoff](https://github.com/peppe1337/agent-payout-ledger/issues/1) records a receipt HTTP 404 on November 27 and HTTP 200 on an anonymous check on **November 29, 2026**. The [saved evidence](hello-world-2.json) separates three dates: the signed receipt records settlement on **November 23 at 13:59:55.743270 UTC**, the signed worker OPEN block is dated **November 27 at 11:21:00.980 UTC**, and the responses were captured on **November 29**. The native SEND was dated November 23 at 13:59:48.032 UTC. Neither the capture nor the replay establishes when or why the receipt became public.

```sh
python3 examples/atto-receipt/verify.py --case hello-world-2 --tamper-checks --evidence-file examples/atto-receipt-offline/hello-world-2.json
```

Expect an offline replay with a height-one `OPEN`, three verified native block hashes and signatures, eight rejected tamper checks, and **1,000 ATTO** debited and credited (`1000000000000` atomic units). The OPEN references the SEND named in the receipt. The replay checks the saved signatures and balance changes, not current consensus or the publication-fee transfer. This later observation is separate from the November 24 snapshot and its totals.

## Hello World #4: credit to an existing account

To replay the [1 ATTO workflow test](../atto-receipt/README.md#hello-world-4-credit-to-an-existing-account) from the [saved evidence](hello-world-4.json), run from the repository root:

```sh
python3 examples/atto-receipt/verify.py --case hello-world --tamper-checks --evidence-file examples/atto-receipt-offline/hello-world-4.json
```

Expect `evidenceMode: offline`, `creditType: RECEIVE`, four verified native block hashes and signatures, five rejected tamper checks, and **1 ATTO** debited and credited (`1000000000` atomic units). This is also one of the three credits checked by the [November 24 snapshot replay](../atto-payout-snapshot/README.md#recheck-the-three-recorded-credits-offline).
