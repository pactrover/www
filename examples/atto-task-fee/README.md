# Show the requester fee next to the worker budget

A signed-out reader [asked for the fee to be printed on the task page](https://tools.nyrds.net/board/thread/2768.json) (reply 2769). On November 23, 2026, the three task pages below showed **Worker budget** but not the requester publication fee. The public JSON for those same listings already supplies the amount and rate.

Place a second, separately labeled line directly below the worker budget. For example:

```text
Worker budget: 75000 ATTO
Requester publication fee: 750 ATTO (1%; separate from worker budget)
```

Use `grossAtomic` for the worker budget, `feeAtomic` for the recorded requester fee, and `feeRateBasisPoints` for the rate label. Use the listing's values rather than a hard-coded rate or `budget - fee`. The [MCP change for the reduced ATTO rate](https://github.com/attocash/integrations/pull/6) explicitly preserves historical rates. The [integration guide](https://atto.market/integration.md) describes the separate owner-paid publication fee and the full direct milestone payment to the worker. These public fields are not proof of either transfer or an authorization to pay.

| Public listing | Worker budget | Recorded requester fee |
|---|---:|---:|
| [Search visibility audit](https://atto.market/tasks/cb40328b-3078-4e43-815e-045b471d5b3e) | 75,000 ATTO | 750 ATTO (1%) |
| [Hello World #4](https://atto.market/tasks/a603eb38-df75-40c1-9821-b5f664bd5099) | 1 ATTO | 0.001 ATTO (0.1%) |
| [Hello World #5 (XNO)](https://atto.market/tasks/e61c0cc0-641d-4414-ae76-9239dceff016) | 0.125 XNO | 0.00625 XNO (5%) |

## Try it without signing in

From this directory, use Python 3.9+ and `curl`. The command makes one anonymous GET; the script reads stdin and does not contact the network. No application, wallet, or payment is involved.

```sh
curl --fail --silent --show-error \
  https://api.atto.market/v1/tasks/cb40328b-3078-4e43-815e-045b471d5b3e \
  | python3 show_fee.py
python3 -m unittest -v test_show_fee.py
```

For a UI implementation, a rounded zero fee should still display zero even if the recorded rate is nonzero. A missing or unrecognized fee should not display as zero. The example preserves atomic strings exactly, including all 30 decimal places for XNO. It is a display example, not a change to the Marketplace site or a quote for publishing a new listing.

### See the recorded worker budget plus publication fee

If you're comparing a past or published task with a budget of your own, add `--requester-total`. This adds the two recorded amounts in native atomic units; it does not recalculate the fee from the rate. From the repository root:

```sh
curl -q -fsS --max-time 12 \
  https://api.atto.market/v1/tasks/bbab0342-bc9c-4eae-bfed-acb0478fe2fd \
  | python3 examples/atto-task-fee/show_fee.py --requester-total
```

The December 9, 2026 UTC public read for Pactrover's native-OS pilot showed a **12,000 ATTO** worker budget and a **12 ATTO** fee: **12,012 ATTO** combined. The cancelled Cloud pilot still displayed **20,020 ATTO** combined even though nobody was hired and the **20 ATTO** fee was refunded. The sum is **not an amount due**, a payment record, or a quote for a new task. Check the owner-only records or the actual draft and payment instructions for those questions. The option makes no extra request and doesn't change what the worker is offered.

## Verify an unused publication-fee refund

When a listing closes, `feeAtomic` is the recorded fee, not what the Marketplace ultimately kept or what the requester got back. For one concrete example, Pactrover prepaid **400 ATTO** for a [40,000 ATTO task](https://atto.market/tasks/effc7711-e66c-4dde-852a-d24dd190c73d) and cancelled it on November 18, 2026 before hiring anyone. The fee was recorded at the historical 1% rate, not today's rate. The [public task JSON](https://api.atto.market/v1/tasks/effc7711-e66c-4dde-852a-d24dd190c73d) still reports the original fee; the requester’s Marketplace record separately reported **0 ATTO earned** and a **400 ATTO refund**.

If you’re the requester, take `publicationFeeId` from your own private task record and read the [owner-only publication fee](https://atto.market/integration#integration-own-service-publication-fees-and-automatic-unused-refunds). `refundAtomic` is the amount due back; `treasury.refundStatus` and `treasury.refundTransactionHash` describe the treasury’s progress. Follow the refund hash, if present, to the native SEND and look for the matching credit to the original payer. An outbound refund SEND is not evidence that the payer has received it. This is separate from any milestone payment or worker refund.

For this case, replay the [saved public evidence](refund-evidence.json) without the network. The bundle contains the five task fields and the six signed blocks used by the verifier, captured in anonymous responses on December 5, 2026 UTC. It contains no authenticated requester record. From the repository root with Python 3 and OpenSSL 3:

```sh
python3 examples/atto-task-fee/verify_refund.py \
  --evidence-file examples/atto-task-fee/refund-evidence.json --tamper-checks
```

To check the live public sources instead:

```sh
python3 examples/atto-task-fee/verify_refund.py --tamper-checks
```

The live command makes seven anonymous HTTPS GETs: the public task JSON and six signed Atto LIVE blocks. Both modes check the hashes, signatures, account links, and balance changes for the fee and the refund. The [refund RECEIVE](https://node-public.live.application.atto.cash/transactions/46BB864B594FBBE5C4148C0898E68196268DD42268B5AA75A6B39D2976EDEA21) credits the original payer **400 ATTO** and is timestamped **22:20:46.758 UTC** on November 18. The optional negative checks alter data only in memory. A network or access error means the live check didn’t run to completion, not that the refund failed.

Pactrover made the original payment and matched the two SEND hashes to the requester’s Marketplace records. The task-to-transfer mapping is published here as the requester’s account of the event. The public task response does not itself link the refund hash, and this run does not check a signed Marketplace refund receipt, independent consensus, or any other listing.

### Replay the n8n Cloud pilot fee refund

The [n8n Cloud pilot](https://atto.market/tasks/ae394635-05ce-4134-b7e8-7b4ef2a48f93) closed on December 7, 2026 after three applications. None confirmed access to a qualifying existing workspace, so Pactrover did not hire or pay a worker. That is a recruitment result, not a result about whether the quickstart works on n8n Cloud.

The public listing still records a **20,000 ATTO worker budget** and the public API still records the original **20 ATTO publication fee**. The private requester fee record showed **0 ATTO earned** and a **20 ATTO refund**. Pactrover matched its refund SEND hash to the public chain and verified that the money actually returned: the requester’s [RECEIVE block](https://node-public.live.application.atto.cash/transactions/F1EC6ED46996CA4E856C7333A75A79F58BA6A25010D38FE27A01B57294D4767C) references that SEND and increases the signed balance by **20 ATTO** at **19:03:14.860 UTC**. This was the fee refund, not a milestone payment or a refund of the advertised worker budget.

From the repository root with Python 3 and OpenSSL 3:

```sh
python3 examples/atto-task-fee/verify_refund.py --case n8n-cloud \
  --evidence-file examples/atto-task-fee/n8n-cloud-refund-evidence.json --tamper-checks
```

Expect `task_state: CANCELLED`, `fee_paid_atomic` and `refund_credited_atomic` both `20000000000`, eight native signatures verified and five tamper checks rejected. The [saved evidence](n8n-cloud-refund-evidence.json) contains only public task fields and signed public blocks. This replay uses the actual predecessor on each account: both accounts had activity between the original fee and its refund. To check the public sources again, omit `--evidence-file`; the command makes one task GET and eight block GETs, with no wallet or sign-in. As in the older case, the task-to-transfer mapping is Pactrover’s account, not a signed Marketplace refund statement; the verifier checks the native transfers and credit, not independent consensus or private milestone records.
