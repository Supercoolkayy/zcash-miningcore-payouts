# Operator staging

## Already tested locally

Two miners earned shares of one block reward and received transparent P2PKH payments. The final payout spent one transparent input. The payout process stopped after broadcast while the wallet and PostgreSQL kept running. Recovery recorded the original transaction. A separate control used three preloaded miner balances. All runs used disposable regtest wallets on the same machine. [Recorded results](RESULTS.md)

## First pool — use your own staging keys and ledger

1. Stop the staging payout workers. Record the pool ID, miner balances, pending blocks and payment history. Apply patches 01 and 02 and run the SQL migration on the staging copy. Compare the same records afterward. [Patch order and SQL path](REPRODUCE.md#patch-order)
2. Point mining RPC at Zebra and configure `zecdPayoutDaemon` and `zecdTransparentPayouts` on the pool. Check that zecd owns the transparent reward address and the Orchard-only unified address in `z-address`. Test your wallet unlock procedure. For one reward, record the block hash, coinbase output, amount and confirmation counts from both services.
3. Use your payout scheme, pool fee and thresholds. Test your usual batch and your largest batch, including each recipient address type you accept. Compare each miner’s credit with the amount received and the balance carried forward. Decode the final transaction inputs, check the fee and confirm the deposit in the exchange account. The prototype accepts bare P2PKH and P2SH scripts. The saved runs used P2PKH only. The reported 500-recipient case still needs a production-size test. [Operator report](https://github.com/zcash/zallet/issues/644)
4. Stop the payout worker after broadcast and restart it. Compare the original transaction ID, journal, payment rows and next payout cycle. Separately test wallet restart, a lost RPC reply, a miner credit arriving mid-batch, two simultaneous schedulers and a chain reorganization. If a send has an unknown outcome or its wallet operation ID is missing, the batch stays on hold. Preserve the journal and match the staging output and recipients against wallet history before releasing it. [Wallet operation lifetime](https://zecd.org/rpc/async-operations.html)

## Second independent pool

Build the same two payout patches on separate infrastructure. Use your own keys, miners, ledger and production mining template. Repeat the maturity, payment and recovery checks above. Record which configuration or code changes you needed, how long deployment took, and whether the ledger and wallet agree for every miner.
