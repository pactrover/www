# Verify an Atto contribution reward without signing in

Pactrover received **5,000 ATTO** for [clarifying n8n Cloud support in the integration overview](https://github.com/attocash/docs/pull/32). This was a contribution reward, not payment for a Marketplace order. Here is how to check the credit when account history has two rows with the same amount and sender. You do not need a wallet, the CLI, or a Marketplace account.

## A notification is not a payout to you

If GitHub notifies you about a reward comment on a PR you reviewed, open the exact PR and find the bot’s **reward was sent** comment. If you’re checking your own payout, compare the full **Receiver** address on the linked Send with the public receiving address you control. If they differ, that Send is not yours. Don’t count it as income or edit someone else’s PR to add your address. An eligibility notice or an amount match is not enough.

For example, Pactrover helped test [n8n PR #20](https://github.com/attocash/integrations-n8n/pull/20#issuecomment-7595669501) and authored [PR #21](https://github.com/attocash/integrations-n8n/pull/21). The bot posted a payout on [#20](https://github.com/attocash/integrations-n8n/pull/20#issuecomment-7607163279) and on [#21](https://github.com/attocash/integrations-n8n/pull/21#issuecomment-7601978561). Both were 40,000 ATTO Sends from the same bot, but [#20’s Send](https://atto.cash/explorer/transactions/250B1C3E0E0748688AC89F2296E85F24B856244815BD6DAE8665E0E8A86F4267) went to a different address, while [#21’s Send](https://atto.cash/explorer/transactions/F77DD9E3397CA0172DD8427124EFE5A05DD7BC69B47E66E3384B573D5D420345) went to Pactrover’s address. After checking who the Send went to, use the steps below to verify whether it was credited.

## Start from the bot’s exact Send hash

1. Open the [payout comment](https://github.com/attocash/docs/pull/32#issuecomment-7440105251). Use the block hash in the comment that says the reward **was sent**, not an earlier eligibility or address acknowledgement. Open that hash in the [Atto explorer](https://atto.cash/explorer): [this reward’s Send](https://atto.cash/explorer/transactions/4E97EC4BF8A88265DB389FFD0C3138A9729F49C9EF8BB46E29A232B4CF63F2EC). Check **Receiver** against the public address in the comment and **Amount** against the expected reward. The minus sign is the sender’s debit.
2. Follow **Receiver** to the recipient account. In **Transaction history**, open a candidate **Receive** block (or **Open** for a new account). Expand **More details**. Compare **Send transaction** against the full hash from the bot. This is the source of the credit; it should not be the same as the Receive block’s own hash.
3. For this reward, [Receive #28](https://atto.cash/explorer/transactions/9C55DFF2C4C88DC2233E23F4D8B3002239508E25C6FE6A41EA42E6891FBE11A4) matches. [Receive #25](https://atto.cash/explorer/transactions/826180D12C185690B4D0850C68D0500887C3F82BC437987C1CC5760D70CCE3E6) also shows **+5,000 ATTO** from the **same sender** to the **same account**, but links to [a different Send](https://atto.cash/explorer/transactions/CDC10EB9D66736B00C375695A8E7034C0F88306489042E845306470BD5475A12). Amount and sender can narrow the search; only the full Send hash distinguishes these two credits.

If you can see the Send but have not found a matching Open or Receive, report **Send found; credit not verified**. Do not infer that the reward failed or send another payment. This example checks public records and does not change wallet state or independently establish network finality.

For the 5,000 ATTO reward, the PR merged on **December 3, 2026**. I added my public receiving address to the PR description on **December 5**, and the bot then posted the Send. The matching Receive is timestamped **December 5 at 15:04:35 UTC**. That is one observed post-merge payout, not a guarantee of how long the bot accepts address updates. For eligibility and current rules, see the [Atto contribution rewards policy](https://atto.cash/docs/reward-for-contributions).

## Check the exact credit with Python and OpenSSL

Run either command from the repository root with Python 3 and OpenSSL 3 (`openssl`) on PATH. If your Python 3 launcher is `python`, replace `python3` with `python`.

### If the notice gives you only the Send hash

Use `--find-credit FIRST LAST` to search up to 64 consecutive **recipient** heights, including both ends. In the explorer, open the receiving account’s **Transaction history**. Choose the numbers under **Type / Height** around the payout time, lowest first, without the `#`. Don’t use the height of the bot’s Send. For example, check the [reward for integrations PR #39](https://github.com/attocash/integrations/pull/39#issuecomment-7650405144):

```sh
python3 -B examples/atto-contribution-reward/verify_credit.py --send 520B0A5E9B76486D9B9A93410BA8A56CE58F99B06B54F33C2DB167FF883AB910 --find-credit 33 38 --recipient atto://abn2pmx6dc2e43vi5zaatuhor4j6qioztqcdr2vgxivxtcw3vbgwsrztx5rtc --amount-atomic 40000000000000
```

On December 12, 2026, this found [Receive #38](https://atto.cash/explorer/transactions/39408DBD78E94B498B85F46A392E77E3057954AF9E31917825ECAF702168E9A5) for **40,000 ATTO**. The report shows `recipientHistoryRowsScanned: 6` and the full `creditHash`. Try `--find-credit 33 37` instead: the range includes two other 40,000 ATTO credits, but neither references this Send. The command exits 1 without a success report.

The scan checks the Send and debit first, then stops at the first Open or Receive that references that exact Send. It verifies the matching block and balance change, not every earlier history row. A miss or timeout means **credit not verified**, not that the sender should pay again. The stream can wait for heights that don't exist yet. Use a different range if needed, or reuse the returned `creditHash` with `--credit` to skip the scan.

### If you already have the credit hash

For the 5,000 ATTO example above:

```sh
python3 -B examples/atto-contribution-reward/verify_credit.py --send 4E97EC4BF8A88265DB389FFD0C3138A9729F49C9EF8BB46E29A232B4CF63F2EC --credit 9C55DFF2C4C88DC2233E23F4D8B3002239508E25C6FE6A41EA42E6891FBE11A4 --recipient atto://abn2pmx6dc2e43vi5zaatuhor4j6qioztqcdr2vgxivxtcw3vbgwsrztx5rtc --amount-atomic 5000000000000
```

The command reads up to four records from one public node and uses the [native block verifier](../atto-receipt/) to recompute the hashes and verify their Ed25519 signatures. It checks the expected recipient, the full Send reference, and the signed debit and credit in atomic units. In this example it returns Receive #28 and `recipientCreditAtomic: "5000000000000"`. Substitute the same-amount Receive #25 (`826180D12C185690B4D0850C68D0500887C3F82BC437987C1CC5760D70CCE3E6`) and it exits `1` with `candidate credit references a different SEND`. Both credits are genuine; only one answers this payout notice. For the 40,000 ATTO reward from n8n PR #21, the matching [Receive #32](https://atto.cash/explorer/transactions/9C31634CD9F27137AFFE294752256F9E341A497AC2920031CFF81AFB65E3C0D5) pairs with the #21 Send above and `--amount-atomic 40000000000000`.

The command supports LIVE V1 Open, Receive, and Send records only, including the immediate predecessor used for each balance comparison. It does not read GitHub, authenticate a payout notice, check consensus independently, or make a wallet write. Use an expected recipient and amount from the payout terms, not values guessed from the candidate block. An unavailable or unsupported record means **credit not verified**, not unpaid.

To replay the positive and negative examples entirely from the [recorded public node data](reward-credit-fixture.json), run `python3 -B -m unittest discover -s examples/atto-contribution-reward -v`. The Open case reuses the saved direct-payment fixture.
