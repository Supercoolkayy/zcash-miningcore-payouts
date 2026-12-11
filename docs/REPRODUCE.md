# Reproduce the tests

To check the saved runs, open a terminal in the directory that contains `verify.py`. Use Python 3.11 or newer with its default settings. Run `python verify.py` and look for `PASS` on the last line. The verifier exits with a nonzero status if a check fails. It uses Python assertions, so leave optimization (`-O`) off.

The demo uses these four commands. Each checks the second NU7 run and prints the requested part of the result.

```text
python verify.py --show shares
python verify.py --show maturity
python verify.py --show receipts
python verify.py --show recovery
```

## Fresh regtest

On a second machine, use 64-bit Windows with Git, Python 3.11+ and several GB of free space. The first run downloads source and build dependencies. The services communicate over loopback. Place `zcash-regtest-windows-x64.zip` beside the root README. To check the download in PowerShell, run `Get-FileHash .\zcash-regtest-windows-x64.zip -Algorithm SHA256` and compare the result with the `sha256` entry in [runtime.json](../runtime.json).

From the extraction root run

```text
python harness/nu7/run_nu7.py
```

The harness builds the control and patched processors with .NET SDK 9.0.321 and checks the NuGet package hashes. It starts Zebra, two zecd wallets and PostgreSQL 16.10. NU7 activates at block 12. Two miners submit shares for block 13 over Stratum. Later blocks pay a different address so only the pool’s block counts toward the round.

Look for `PASS` followed by the new evidence directory. Open `verification.log` one directory above it for the reconciliation. The miners should have received 110,000,000 and 55,000,000 zat, with zero duplicate payments and zero whole zatoshis missing. Fresh keys and blocks produce different transaction IDs from those in the demo.

To repeat the earlier NU6.3 control, run `python harness/run_baseline.py` from the same directory. It starts with three known miner balances. Expect the direct-send patch to pay the batch twice after interruption. The staged payout should pay it once. The control prints `PASS` only when it reproduces both outcomes.

Each runner prints a new working directory. Keep that directory private. It contains wallet databases, RPC credentials, node state and full process logs. The release contains only the selected test evidence.

Both runners accept `--work DIR`, `--tools DIR` and `--source DIR` for a scratch directory, dependency cache and local Git mirror. Default scratch and dependency directories are `runs/` and `tools/` under the extraction root. A populated tools cache contains `sdk/`, `pgdist/`, `nuget/` and `node-wallet/`. An existing binary cache must match this release’s executable hashes.

## Patch order

From the extracted package root, these PowerShell commands create a fresh checkout at the tested commit and apply the two payout changes. Use an empty destination named `miningcore`.

```powershell
$kit = (Get-Location).Path
git clone --no-checkout https://github.com/minershaven/miningcore miningcore
git -C miningcore checkout --detach a39c58455daa447af0c539b6c2c32eff1fbae882
git -C miningcore apply --check "$kit/patches/01-ironwood-payout.patch"
git -C miningcore apply "$kit/patches/01-ironwood-payout.patch"
git -C miningcore apply --check "$kit/patches/02-zecd-reward-classifier.patch"
git -C miningcore apply "$kit/patches/02-zecd-reward-classifier.patch"
```

1. [01-ironwood-payout.patch](../patches/01-ironwood-payout.patch) adds the zecd payout endpoint, staging address, PostgreSQL batch journal and payment persistence change. Apply its SQL migration from `src/Miningcore/Persistence/Postgres/Scripts/zecd_payout.sql` before enabling the option on a staging ledger.
2. [02-zecd-reward-classifier.patch](../patches/02-zecd-reward-classifier.patch) uses the wallet routing and node RPC client from patch 01. It checks the transparent coinbase for pools that enable `zecdTransparentPayouts`.
3. **Regtest only.** The live NU7 harness then applies [03-regtest-mining.patch](../patches/regtest-only/03-regtest-mining.patch). It handles the zero-peer regtest, recognizes its genesis, uses Zebra’s coinbase and header roots, verifies 48,5 solutions, and submits the block before looking it up. Omit patch 03 from an operator payout migration.

The NU6.3 runner applies the [direct-payment diagnostic](../patches/diagnostics/direct-only.patch) to a clean checkout for the duplicate-payment control. It reverses that patch before applying patch 01.

## Scope of the interruption

A separate PostgreSQL connection locks the payments table. Once Zebra lists the final txid in its mempool and the payment INSERT is waiting, the driver kills the payout process. It keeps the wallet and database running. Recovery uses the saved operation ID, checks that the node can see the transaction and finishes the local accounting transaction. Wallet restart and recovery after the operation registry disappears require a separate test.
