"""Offline audit of the wire transcript, Equihash proofs, PostgreSQL, block bodies and recipient wallet."""

import hashlib
import json
import struct
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ZAT = 100000000


def verify_solution(header, solution):
    assert len(header) == 140 and len(solution) == 36
    bits = int.from_bytes(solution, "big")
    leaves = [(bits >> (9 * (31 - i))) & 511 for i in range(32)]
    assert len(set(leaves)) == 32
    person = b"ZcashPoW" + struct.pack("<II", 48, 5)

    def tree(indices):
        if len(indices) == 1:
            group, pos = divmod(indices[0], 10)
            result = hashlib.blake2b(
                header + struct.pack("<I", group), person=person, digest_size=60
            ).digest()
            return int.from_bytes(result[pos * 6 : pos * 6 + 6], "big")
        mid = len(indices) // 2
        assert indices[0] < indices[mid]
        result = tree(indices[:mid]) ^ tree(indices[mid:])
        assert result >> (48 - 8 * (len(indices).bit_length() - 1)) == 0
        return result

    assert tree(leaves) == 0


def audit(path):
    def get(name):
        return json.loads(
            (path / (name + ".json")).read_text(encoding="utf-8-sig"), parse_float=Decimal
        )

    if not __debug__:
        raise RuntimeError("Run without -O so evidence assertions are enabled.")
    zero = get("zero")
    assert set(zero["table_rows"]) == {
        "shares",
        "blocks",
        "balances",
        "balance_changes",
        "payments",
    }
    assert (
        not any(zero["table_rows"].values())
        and not zero["miner_wallet"]
        and not zero["pool_wallet"]
    )
    chain_info = get("chain")
    assert (
        chain_info["genesis"] == "029f11d80ef9765602235e1bc9727e3eb6ba20839319f761fee920d63401e327"
    )
    assert chain_info["info"]["consensus"]["chaintip"] == "77190ad9"
    assert chain_info["info"]["upgrades"]["77190ad9"]["status"] == "active"
    accepted = get("accepted")
    template = get("template")
    found = get("found")
    block = found["block"]
    cb = found["coinbase"]
    assert block["height"] == 13 and template["previousblockhash"] == block["previousblockhash"]
    assert block["tx"][0] == cb["txid"] and cb["vin"][0]["coinbase"] and cb["version"] == 6
    clients = defaultdict(dict)
    submits = {}
    seen = []
    rejections = 0
    for event in get("stratum"):
        miner = event["miner"]
        state = clients[miner]
        if "sent" in event:
            req = event["sent"]
            submits[(miner, req["id"])] = req
            continue
        msg = event["received"]
        if msg.get("method") == "mining.notify":
            state["job"] = msg["params"]
        elif msg.get("method") == "mining.set_target":
            state["target"] = int(msg["params"][0], 16)
        elif msg.get("id") is not None:
            req = submits[(miner, msg["id"])]
            if req["method"] == "mining.subscribe":
                state["extra"] = msg["result"][1]
            if req["method"] == "mining.authorize":
                assert msg["result"] is True
            if req["method"] != "mining.submit":
                continue
            if msg.get("error"):
                assert "invalid solution" in str(msg["error"])
                rejections += 1
                continue
            assert msg["result"] is True
            name, job, ntime, ex2, prefixed = req["params"]
            parts = state["job"]
            assert name.split(".")[0] == miner and parts[0] == job and prefixed[:2] == "24"
            header = bytes.fromhex("".join(parts[1:5]) + ntime + parts[6] + state["extra"] + ex2)
            blob = header + bytes.fromhex(prefixed)
            verify_solution(header, blob[141:])
            digest = hashlib.sha256(hashlib.sha256(blob).digest()).digest()[::-1].hex()
            assert int(digest, 16) <= state["target"]
            won = int(digest, 16) <= int(template["target"], 16)
            seen.append((miner, digest, won, blob.hex()))
    assert seen == [(x["miner"], x["hash"], x["winner"], x["header"]) for x in accepted]
    assert len(seen) == 3 and len(set(x[1] for x in seen)) == 3 and sum(x[2] for x in seen) == 1
    (winner,) = [x for x in seen if x[2]]
    assert winner[1] == block["hash"] and winner[3][282:] == block["solution"]
    pg = get("accepted-ledger")
    counts = Counter(x[0] for x in seen)
    assert counts == Counter(x["miner"] for x in pg["shares"]) and sorted(counts.values()) == [1, 2]
    assert (
        len(pg["blocks"]) == 1
        and pg["blocks"][0]["hash"] == block["hash"]
        and pg["blocks"][0]["status"] == "pending"
    )
    assert all(x["blockheight"] == 13 and x["difficulty"] == 1 for x in pg["shares"])
    assert len({x["networkdifficulty"] for x in pg["shares"]}) == 1
    for n in (1, 100):
        control = get("stock" + str(n))
        assert control["block"]["status"] == "orphaned" and control["block"]["reward"] == 0
        assert (
            control["wallet"]["details"][0]["category"] == "receive"
            and control["wallet"]["confirmations"] == n
        )
    for n in (1, 99):
        pre = get("fixed" + str(n))
        (rec,) = pre["blocks"]
        assert rec["status"] == "pending" and rec["confirmationprogress"] == Decimal(n) / 100
        assert not pre["balances"] and not pre["balance_changes"] and not pre["payments"]
    for n in (99, 100):
        wt = get("wallet" + str(n))["tx"]
        assert (wt["txid"], wt["blockhash"], wt["confirmations"]) == (cb["txid"], block["hash"], n)
        assert wt["details"][0]["category"] == "receive"
    assert not get("wallet99")["unspent"]
    (mature,) = get("wallet100")["unspent"]
    assert (
        mature["txid"] == cb["txid"]
        and mature["confirmations"] == 100
        and mature["generated"]
        and mature["spendable"]
    )
    credited = get("fixed100")
    (rec,) = credited["blocks"]
    reward = cb["vout"][mature["vout"]]["valueZat"]
    assert rec["hash"] == block["hash"] and rec["transactionconfirmationdata"] == cb["txid"]
    addr = get("addresses")["reward"]
    assert (
        mature["address"] == addr
        and addr in cb["vout"][mature["vout"]]["scriptPubKey"]["addresses"]
    )
    assert (
        rec["status"] == "confirmed"
        and rec["reward"] * ZAT == reward
        and mature["amount"] * ZAT == reward
    )
    assert len(credited["balance_changes"]) == 2

    def amounts(rows):
        return {x["address"]: x["amount"] * ZAT for x in rows}

    gross = amounts(credited["balance_changes"])
    assert gross == amounts(credited["balances"])
    rules = get("rules")
    fee_pct = sum(x["percentage"] for x in rules["reward_recipients"])
    assert rules["scheme"]["payoutScheme"] == "PROP" and fee_pct == 10
    pot = Decimal(reward) * (100 - fee_pct) / 100
    entire = {a: pot * w / sum(counts.values()) for a, w in counts.items()}
    assert gross == entire
    crashed = get("broadcast-before-record")
    assert not crashed["payments"] and len(crashed["zecd_payout_batch"]) == 1
    after = get("after-recovery")
    assert after == get("after-extra-cycle") and not after["zecd_payout_batch"]
    paid = amounts(after["payments"])
    remain = amounts(after["balances"])
    assert (
        len(after["payments"]) == len(get("receipts")) == 2 and len(after["balance_changes"]) == 4
    )
    assert {a: int(v) for a, v in entire.items()} == paid == amounts(get("receipts"))
    assert all(gross[a] == paid[a] + remain[a] and 0 <= remain[a] < 1 for a in paid)
    transactions = []
    for label in ["shield", "stage", "payment"]:
        item = get(label)
        tx = item["transaction"]
        b = item["block"]
        assert (
            tx["txid"] in b["tx"][1:] and b["hash"] == tx["blockhash"] and tx["confirmations"] >= 1
        )
        transactions.append(tx)
    shield, stage, final = transactions
    assert (
        len(shield["vin"]) == 1
        and shield["vin"][0]["txid"] == cb["txid"]
        and shield["vin"][0]["vout"] == mature["vout"]
    )
    (note,) = get("ironwood")
    note_zat = note["amount"] * ZAT
    assert (
        note["txid"] == shield["txid"]
        and note["pool"] == "ironwood"
        and note_zat == -shield["ironwood"]["valueBalanceZat"]
    )
    assert not shield["vout"] and not stage["vin"] and len(stage["vout"]) == 1
    (vin,) = final["vin"]
    assert vin["txid"] == stage["txid"] and vin["vout"] == stage["vout"][0]["n"]
    assert not final["orchard"]["actions"] and not final.get("ironwood", {}).get("actions")
    assert not final["vShieldedSpend"] and not final["vShieldedOutput"] and not final["vjoinsplit"]
    assert {v["scriptPubKey"]["addresses"][0]: v["valueZat"] for v in final["vout"]} == paid
    assert all(r["txid"] == final["txid"] and r["confirmations"] >= 1 for r in get("receipts"))
    assert all(x["transactionconfirmationdata"] == final["txid"] for x in after["payments"])
    interruption = get("payment-interrupt-interrupt")
    assert interruption["mempool"] == [final["txid"]] and interruption["exitcode"] != 0
    assert "INSERT INTO payments" in interruption["lock_wait"]
    assert amounts(crashed["balances"]) == gross
    journal = json.loads(crashed["zecd_payout_batch"][0]["snapshot"], parse_float=Decimal)
    assert (
        journal["StageTx"] == stage["txid"] and journal["PaymentOperation"] and journal["Sending"]
    )
    assert {row["Address"]: row["Amount"] * ZAT for row in journal["Payees"]} == paid
    assert all(row["txid"] == final["txid"] for row in get("receipts"))
    for addr in counts:
        history = [
            row["amount"] * ZAT for row in after["balance_changes"] if row["address"] == addr
        ]
        assert sorted(history) == [-paid[addr], gross[addr]]
    chain = get("chain-audit")
    assert (
        chain["non_coinbase_txids"] == [t["txid"] for t in transactions]
        and not chain["mempool_after_extra"]
    )
    assert (
        chain["recipient_wallet_tx"]["txid"] == final["txid"]
        and chain["recipient_wallet_tx"]["confirmations"] >= 1
    )
    wallet_rows = [r for r in chain["recipient_wallet_tx"]["details"] if r["category"] == "receive"]
    assert len(wallet_rows) == len(paid) and amounts(wallet_rows) == paid
    staged = stage["vout"][0]["valueZat"]
    fees = [
        int(reward - note_zat),
        stage["ironwood"]["valueBalanceZat"] - staged,
        int(staged - sum(paid.values())),
    ]
    assert fees == [15000, 15000, 10000]
    change = int(note_zat - stage["ironwood"]["valueBalanceZat"])
    assert sum(paid.values()) + sum(fees) + change == reward
    if "pool_unspent" in chain:
        assert sum(x["amount"] * ZAT for x in chain["pool_unspent"]) == change
    return dict(
        height=13,
        block=block["hash"],
        coinbase=cb["txid"],
        reward_zat=reward,
        invalid_proofs_rejected=rejections,
        miners=[
            dict(
                address=a,
                shares=counts[a],
                earned_zat=str(entire[a]),
                postgres_credit_zat=str(gross[a]),
                confirmed_zat=int(paid[a]),
                carry_zat=str(remain[a]),
            )
            for a in sorted(counts, key=counts.get, reverse=True)
        ],
        fees_zat=fees,
        remaining_pool_wallet_zat=change,
        txids=[x["txid"] for x in transactions],
        duplicate_payments=0,
        missing_whole_zat=0,
    )


if __name__ == "__main__":
    result = audit(Path(sys.argv[1]))
    print(json.dumps(result, indent=2))
    print("PASS")
