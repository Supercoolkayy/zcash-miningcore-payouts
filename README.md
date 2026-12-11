# Miningcore payouts through Ironwood

**PASS on private NU7 regtest.** Miners Haven Miningcore could shield the pool’s block reward into Ironwood with the stock code. Paying miners reliably required two changes. One records the payout in PostgreSQL so Miningcore can finish it after a restart. The other recognizes the pool’s block reward as reported by the zecd wallet.

[Results and transaction IDs](docs/RESULTS.md) · [Payout patches](patches/) · [Captured evidence](evidence/) · [Test scripts](harness/) · [Operator checklist](docs/STAGING.md)

## Demo

Press play to watch the 58-second silent recording. The verifier reads the second NU7 run.

https://github.com/user-attachments/assets/100d53b9-9764-44f9-ad8c-76ca74df4c80

## Run the verifier

From a local checkout, open a terminal in the directory containing this README and run

```text
python verify.py
```

You need Python 3.11 or newer. The verifier runs offline. It checks the saved files against their SHA-256 hashes, verifies the miners’ proofs of work, and compares their database credits with the payments their wallet received. It prints `PASS` when the amounts and transaction IDs agree. The demo shows this verifier at the `supercoolkayy>` prompt using the second NU7 run.

## What happened

The two primary runs used separate private chains on the same Windows machine. Each started with zero miner balances. Miner A submitted two accepted shares. Miner B submitted one and found block 13. At 99 confirmations the reward was pending. At 100, Miningcore credited the miners. Its proportional payout scheme (PROP) split the reward after the 10% pool fee, two shares to one.

Amounts below are in zatoshis (zat). One ZEC is 100,000,000 zat.

| Miner | Accepted shares | PostgreSQL credit (zat) | Confirmed payment (zat) | Remaining (zat) |
|---|---:|---:|---:|---:|
| A | 2 | 110,000,000.4 | 110,000,000 | 0.4 |
| B, block finder | 1 | 55,000,000.2 | 55,000,000 | 0.2 |

The ledger carries the fractions into the next round. The final payment spent one transparent output funded from Ironwood. The test stopped Miningcore after it broadcast the payment and before it wrote either miner’s payment record. On restart, Miningcore recorded the original transaction ID for both miners. The next cycle added **zero payments**.

**Verdict — pursue an operator pilot.** The smaller wallet-call fix paid the same batch twice after a restart. The two payout patches kept the existing Miningcore ledger and paid each miner once in the tested interruption. Independent pool testing, actual exchange deposits and production-size batches remain open. [Stock and small-patch results](docs/RESULTS.md#the-cheaper-control) · [Operator checklist](docs/STAGING.md)

## Run a fresh chain

For a live run, use Windows x64 with Python 3.11+ and Git. Download [`zcash-regtest-windows-x64.zip` from the release assets](https://github.com/Supercoolkayy/zcash-miningcore-payouts/releases/tag/v0.1.0-regtest), leave it zipped beside this README, and run

```text
python harness/nu7/run_nu7.py
```

On first use the runner checks and unpacks the asset, downloads the pinned .NET SDK and PostgreSQL, and builds Miningcore. It starts the pool, node, wallets and database on the local machine. [Setup, expected results and patch order](docs/REPRODUCE.md) · [Runtime checksums](runtime.json) · [Sources and licenses](docs/SOURCES.md)
