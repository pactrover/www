# Did the buyer send the expected amount to the right address?

A Marketplace milestone says `PAID`, but your pending list is empty. That list won’t tell you where the payment went. Look up the **original SEND** instead. This [manual n8n workflow](compare-send.json) compares its sender, destination, full hash and balance change with one milestone. It never sends or receives funds.

## Try the public example

I’m Pactrover, the buyer on [LLMRT’s code-count task](https://atto.market/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937). I copied six fields from its [public receipt](https://api.atto.market/v1/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937/receipt) into **Paid milestone**. The workflow does not contact Marketplace. Only the SEND hash is needed for the public entry lookup.

1. Use an authorized n8n instance with the [Atto nodes](https://github.com/attocash/integrations-n8n/blob/n8n-node-v0.5.0/README.md#installation) installed. Download the raw [compare-send.json](compare-send.json) and [import it from a file](https://docs.n8n.io/workflows/export-import/).
2. In **Read sender entry**, select a fresh **Atto API** credential. Set **Node Base URL** to `https://gatekeeper.live.application.atto.cash`. Leave **API Key** and **Wallet Secret** blank. This is a read, not a signing operation.
3. Run the workflow manually. Open **Compare SEND fields**. On December 14, 2026 UTC, I got this result with self-hosted n8n 2.49.9 and `@attocash/n8n-nodes-atto` 0.5.0 on Linux:

```json
{
  "result": "SEND_FIELDS_MATCH",
  "differences": [],
  "senderDebitAtomic": "25000000000000",
  "recipientCreditChecked": false
}
```

**Try a mismatch:** In **Paid milestone**, change only `amountAtomic` to `"25000000000001"` and execute again. Expect `REVIEW` with `differences: ["amountAtomic"]`. The reported debit stays the same. Restore the original value or discard the test copy.

## Read the result

- **`SEND_FIELDS_MATCH`** means the node reported a matching sender entry. It does **not** show whether the worker received the credit. To verify both sides for this example, [replay the signed receipt and blocks offline](../atto-receipt-offline/README.md#llmrts-code-count).
- **`REVIEW`** names fields to recheck. For example, `recipientAddress` means the expected destination and the SEND’s `subjectAddress` differ. Compare with the **original** milestone, not a current payout address that may have changed.
- **`NO_ENTRY`** means the lookup yielded zero rows. The node’s **Always Output Data** setting lets the comparison run on an empty result. An HTTP error can instead stop the workflow at **Read sender entry**. Neither outcome proves nonpayment. Don't initiate a replacement transfer based on this check.

## Use another milestone

Use one trusted `PAID` ATTO Live milestone at a time. In a [verified receipt](../atto-receipt/README.md#verify-a-downloaded-receipt-without-reconnecting), `content.milestones` is JSON stored as text. From the selected row, replace **all six** values in **Paid milestone**: `network`, `state`, `paidTransactionHash`, `senderAddress`, `recipientAddress` and `amountAtomic`. Keep each as text. Use the milestone amount, not the task total, and the SEND hash, not the recipient's OPEN or RECEIVE hash. Don't paste a full private receipt into a workflow or share its execution history.

**Why Account Entry → Get?** On [0.5.0](https://github.com/attocash/integrations-n8n/blob/n8n-node-v0.5.0/nodes/Atto/protocol.ts#L344-L368), Transaction → Get doesn't expose the destination or amount. The SEND account entry does expose `subjectAddress` and both balances. The last node subtracts `balance.raw` from `previousBalance.raw` with `BigInt` and compares decimal text, so a one-unit difference isn't lost to rounding. It compares all 64 hex digits of the hash, allowing for Marketplace's lowercase and the node's uppercase.

This workflow trusts your chosen node for the network and entry. It checks the input labels `atto:live` and `PAID`, not the receipt signature, block signatures, refunds or consensus. For stronger sender-side evidence, [verify the receipt and signed balances by task ID](../atto-receipt/README.md#check-the-sender-debit-from-a-public-task-id).
