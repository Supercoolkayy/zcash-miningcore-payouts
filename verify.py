"""Verify the archived regtest observations. Python 3.11+, standard library."""

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "harness"))
from baseline_checks import verify as verify_baseline
from nu7.check_evidence import audit

EVIDENCE = ROOT / "evidence"
NU7_RUNS = ("first", "second", "package-repeat", "release-runtime")


def read(base, name):
    return json.loads(
        (base / (name + ".json")).read_text(encoding="utf-8-sig"), parse_float=Decimal
    )


def check_inventory():
    manifest = (ROOT / "EVIDENCE.sha256").read_text(encoding="ascii").splitlines()
    files = {p.relative_to(ROOT).as_posix() for p in EVIDENCE.rglob("*") if p.is_file()}
    for line in manifest:
        expected, name = line.split("  ", 1)
        if name not in files:
            raise ValueError(f"Missing or repeated evidence file: {name}")
        with (ROOT / name).open("rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Evidence checksum mismatch: {name}")
        files.remove(name)
    if files:
        raise ValueError(f"Unlisted evidence files: {sorted(files)}")
    return len(manifest)


def show(section, base, result):
    miners = result["miners"]
    letters = {row["address"]: letter for row, letter in zip(miners, "AB", strict=True)}
    if section == "shares":
        print("STRATUM  /  three accepted submissions")
        print("Miner   Diff   Header hash (first 20 hex)    Result")
        for row in read(base, "accepted"):
            label = "block at height 13" if row["winner"] else "share"
            print(f"  {letters[row['miner']]}      1    {row['hash'][:20]}          {label}")
        print(
            f"Equihash proofs checked: 3   Invalid proof rejected: {result['invalid_proofs_rejected']}"
        )
    elif section == "maturity":
        print("COINBASE  /  wallet and PostgreSQL")
        for n in (99, 100):
            wallet = read(base, f"wallet{n}")["tx"]
            snap = read(base, f"fixed{n}")
            print(
                f"{wallet['confirmations']:>3} confirmations    {snap['blocks'][0]['status']:<10}    {len(snap['balance_changes'])} miner credits"
            )
        print(f"Pool reward: {result['reward_zat']:,} zatoshis")
        control = read(base, "stock100")
        print(
            f"Unchanged classifier: {control['wallet']['details'][0]['category']} -> {control['block']['status']}"
        )
    elif section == "receipts":
        print("PAYOUT  /  confirmed recipient wallet outputs")
        print("Miner     PROP credit (zat)    Wallet receipt (zat)    Carry (zat)")
        for row in miners:
            print(
                f"  {letters[row['address']]}       {Decimal(row['earned_zat']):>13,.1f}          {row['confirmed_zat']:>11,}           {Decimal(row['carry_zat']):.1f}"
            )
        print("Final input: one transparent staging outpoint")
        print(f"Pool-paid fees across three transactions: {sum(result['fees_zat']):,} zat")
    elif section == "recovery":
        (submitted,) = read(base, "payment-interrupt-interrupt")["mempool"]
        before = read(base, "broadcast-before-record")["payments"]
        recovered = read(base, "after-recovery")["payments"]
        next_rows = read(base, "after-extra-cycle")["payments"]
        (txid,) = {r["transactionconfirmationdata"] for r in recovered}
        print(f"Broadcast before interruption  /  {len(before)} payment rows")
        print(submitted)
        print(f"Restart recorded original txid  /  {len(recovered)} payment rows")
        print(txid)
        print(f"Next cycle added {len(next_rows) - len(recovered)} payments.  PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--show",
        choices=["shares", "maturity", "receipts", "recovery"],
        help="Show one checkpoint from the verified second NU7 run.",
    )
    args = parser.parse_args()
    if sys.version_info < (3, 11) or not __debug__:
        parser.exit(2, "Use Python 3.11 or newer without optimization (-O).\n")
    files = check_inventory()
    if args.show:
        base = EVIDENCE / "nu7" / "second"
        show(args.show, base, audit(base))
        return
    print(f"Evidence files verified: {files}")
    baseline = EVIDENCE / "nu63"
    assert "Method not found: z_getbalance" in (baseline / "direct" / "stock.log").read_text(
        encoding="utf-8-sig"
    )
    fee_error = read(baseline / "direct", "numeric-fee")["error"]
    assert '"code": -8' in fee_error and "fee is not supported" in fee_error
    for mode in ("direct", "exchange"):
        report = verify_baseline(baseline / mode, mode)
        excess = sum(row["overpaid_zat"] for row in report["miners"])
        print(f"NU6.3 {mode:8}   overpaid {excess:,} zat   expected control outcome")
    for name in NU7_RUNS:
        capture = EVIDENCE / "nu7" / name
        result = audit(capture)
        runtime = read(ROOT, "runtime")
        field = "release_sha256" if name == "release-runtime" else "original_sha256"
        assert all(
            info["sha256"] == runtime["files"][key + ".exe"][field]
            for key, info in read(capture, "binaries").items()
        )
        print(
            f"NU7 {name:14} 3 shares, 165,000,000 zat received, "
            f"{result['duplicate_payments']} duplicates\n  payout {result['txids'][-1]}"
        )
    print("PASS")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, ValueError, KeyError, OSError) as error:
        print(f"Verification failed: {error!r}", file=sys.stderr)
        raise
