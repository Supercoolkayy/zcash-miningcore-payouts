# Miningcore payouts through Ironwood

On a private NU7 regtest, two miners submitted three accepted shares and earned payments of **110,000,000** and **55,000,000 zatoshis**. With two payout patches, Miningcore recovered the original transaction after a restart. The next cycle added zero payments. All tests ran on the same Windows machine. Independent pool testing is still open.

## Demo

Press play to watch the 58-second silent recording of the offline verifier reading the second NU7 run.

https://github.com/user-attachments/assets/100d53b9-9764-44f9-ad8c-76ca74df4c80

## Verify the prototype

[Download the prototype ZIP](https://github.com/Supercoolkayy/zcash-miningcore-payouts/releases/download/v0.1.0-regtest/zcash-miningcore-payouts.zip) · [SHA-256 checksum](https://github.com/Supercoolkayy/zcash-miningcore-payouts/releases/download/v0.1.0-regtest/zcash-miningcore-payouts.zip.sha256)

Extract the ZIP and run this command beside its README with Python 3.11 or newer.

```text
python verify.py
```

The verifier checks 171 evidence files and prints `PASS` on success. The ZIP also contains the patches and live regtest instructions. For a fresh Windows x64 run, download the separate runtime ZIP from the [release assets](https://github.com/Supercoolkayy/zcash-miningcore-payouts/releases/tag/v0.1.0-regtest).
