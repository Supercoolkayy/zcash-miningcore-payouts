# Observed results

## Share round

Each primary NU7 run started with fresh keys and an empty miner ledger. A separate wallet held the two recipient addresses. The pool kept a 10% fee and set its minimum payout to 100,000 zatoshis. Miningcore accepted shares over Stratum, submitted the winning block and recorded it as pending. The test then called Miningcore’s payout manager one cycle at a time so it could inspect the database between cycles. The manager used the test pool ID and the normal PostgreSQL repositories, proportional payout scheme (PROP) and wallet handler.

Miner A submitted two shares and miner B submitted the winning third share. Each share had assigned difficulty 1 and the same network difficulty. PROP gives each share a score of assigned difficulty divided by network difficulty. The miners split 165,000,000.6 zatoshis in the ratio 2:1. The node decoded a transparent coinbase output of 183,333,334 zatoshis to the pool’s address. [Stratum transcript](../evidence/nu7/second/stratum.json) · [Share rows and pending block](../evidence/nu7/second/accepted-ledger.json) · [Coinbase](../evidence/nu7/second/found.json) · [Payout rules](../evidence/nu7/second/rules.json)

The wallet’s `gettransaction` RPC classified the coinbase as `receive` before and after maturity. On copies of the pending ledger, the original classifier marked the block orphaned at both 1 and 100 confirmations. That control used patch 01 so it could reach zecd. Patch 02 checks that the node still has the block at that height, that its first transaction is the coinbase, and that the pool output matches the wallet’s amount. It uses the lower of the node and wallet confirmation counts. At 99 confirmations the block stayed pending with no miner credits. At 100 it was confirmed with two credits. [Original classifier](../evidence/nu7/second/stock100.json) · [Pending ledger at 99](../evidence/nu7/second/fixed99.json) · [Mature wallet output](../evidence/nu7/second/wallet100.json) · [Miner credits at 100](../evidence/nu7/second/fixed100.json)

## Money trail in the demo

The intermediate payment moves funds from Ironwood to a pool-owned transparent address. That gives the final miner payment the transparent input requested by the exchange-deposit operator. The two miners received funds at addresses in the test wallet.

| Event | Hash or transaction ID | Fee (zat) |
|---|---|---:|
| Pool block 13 | `01844332aeb69c4435e0a9e8776c5e83971fb2d5aacb1cc1c64dfcd53ce45f33` | |
| Coinbase | `85197441abf6efa4c1ec011259ecbd5226404c41330f46cdbbb4af51580b5f8b` | |
| Shield coinbase into Ironwood | `a41c5d7a9062d529fbc8ac76b84f0dfc40401205ecf21938142906aec8573b7d` | 15,000 |
| Stage a transparent output | `820acd4b63b190d06ceda383898788cd84d15aaafe0f896cfe185ac7d50e6988` | 15,000 |
| Pay both miners | `e09500a4c729d3d4809b413874d4323be84d61b414de3a1f299cfb1932854ef3` | 10,000 |

Zebra’s decoded shield transaction spends the coinbase outpoint. The pool wallet identified an Ironwood note of 183,318,334 zatoshis. The staging transaction produced a single transparent output of 165,010,000 zatoshis. It was the final payout’s only input. The recipient wallet confirmed outputs of 110,000,000 and 55,000,000 zatoshis. The original reward equals 165,000,000 paid, 40,000 in fees and 18,293,334 retained. The retained balance covers the 0.6 zatoshi still owed to miners. [Shield](../evidence/nu7/second/shield.json) · [Wallet note](../evidence/nu7/second/ironwood.json) · [Staging](../evidence/nu7/second/stage.json) · [Payout](../evidence/nu7/second/payment.json) · [Receipts](../evidence/nu7/second/receipts.json)

At interruption, the final txid was in Zebra’s mempool, the first SQL payment insert was blocked, and the journal still identified the batch. The wallet service remained up. After the transaction was mined, recovery recorded two payments with that original txid. The following cycle left both accounting snapshots identical. The chain scan from height 13 through 137 found only the three non-coinbase transactions above. [Blocked insert and mempool](../evidence/nu7/second/payment-interrupt-interrupt.json) · [Interrupted ledger](../evidence/nu7/second/broadcast-before-record.json) · [Recovered ledger](../evidence/nu7/second/after-recovery.json) · [Following cycle](../evidence/nu7/second/after-extra-cycle.json) · [Chain scan](../evidence/nu7/second/chain-audit.json)

## The cheaper control

The earlier NU6.3 test started with three miner balances totaling 7,037,034 zatoshis. Stock Miningcore shielded the mature reward. Its first payout failure was `z_getbalance`, which zecd rejected with `-32601` (method not found). In a separate test, `z_sendmany` rejected an explicit numeric fee with `-8`. Omitting the fee or passing null lets the wallet calculate the ZIP-317 fee. [Stock trace](../evidence/nu63/direct/stock.log) · [Numeric fee probe](../evidence/nu63/direct/numeric-fee.json) · [Wallet RPC reference](https://zecd.org/rpc/async-operations.html)

The direct-send patch removed the balance check and passed a null fee (3 lines added, 20 removed). It sent the batch before the interruption and sent it again on restart. The wallet received 14,074,068 zatoshis, twice the amount owed. With the batch journal and transparent staging output, Miningcore kept its PostgreSQL ledger, paid the three miners 7,037,034 zatoshis once, and spent 55,000 zatoshis in fees. [Direct-send payments](../evidence/nu63/direct/reconciliation.json) · [Staged payments](../evidence/nu63/exchange/reconciliation.json)

The Foundation’s s-nomp/Zallet adapter uses Redis balances and rounds, a Zallet account and a shielded mining destination. A Miningcore operator switching stacks would need to settle its PostgreSQL obligations or migrate and reconcile them in Redis. Keeping PostgreSQL as the active payout ledger would require a Miningcore integration. The staged prototype addresses the operator’s request for transparent inputs in the final batch. Its recipient wallet is a test stand-in for the exchange. [s-nomp integration PR](https://github.com/ZcashFoundation/s-nomp/pull/18) · [Pinned adapter](https://github.com/ZcashFoundation/s-nomp/blob/33e8f547a21ab1f7eddee03ea5bcf0cab0c34eeb/zebra-instructions.md#zallet-payment-adapter) · [Operator report](https://github.com/zcash/zallet/issues/644)

## What the runs establish

The original and repeat share rounds, the earlier package check, and the release-runtime check all ran on the same machine. Each used a fresh chain and keys. The demo uses the second primary round. The primary fix added a journal and staged payments in 179 added and three removed lines across five files. The classifier added 62 lines. The separate mining patch adapted the regression network to Equihash(48,5) and Zebra’s NU7 block templates. Zebra’s regtest proof bypass applied to all blocks, including the pool block. Miningcore checked the submitted solutions and work targets. The verifier independently recomputes all three proofs and hashes. [Initial capture](../evidence/nu7/first/reconciliation.json) · [Demo capture](../evidence/nu7/second/reconciliation.json) · [Earlier package check](../evidence/nu7/package-repeat/reconciliation.json) · [Release runtime run](../evidence/nu7/release-runtime/reconciliation.json)

The saved NU6.3 test took 215 seconds after compilation. The second NU7 run took 154 seconds including the clean build, using cached dependencies. These timings measure the test runs. We did not measure engineering hours or deployment time at an independent pool. [NU6.3 timing](../evidence/nu63/run.json) · [NU7 timing](../evidence/nu7/second-timing.json)
