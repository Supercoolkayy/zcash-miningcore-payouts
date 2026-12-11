"""Offline assertions over real node, wallet and ledger captures. Python 3.11+."""

import json
import sys
from pathlib import Path

from chain import GENESIS, OWED, zats


def verify(directory, mode):
    def load(name):
        return json.loads((directory / (name + ".json")).read_text())

    def tx(name):
        data = load(name)
        t, b = data["transaction"], data["block"]
        assert t["blockhash"] == b["hash"] and t["txid"] in b["tx"]
        assert t["confirmations"] >= 1 and t["in_active_chain"]
        return t

    def fee(t, parents):
        total = sum(parents[i["txid"]]["vout"][i["vout"]]["valueZat"] for i in t["vin"])
        assert not t["vjoinsplit"]
        return (
            total
            - sum(o["valueZat"] for o in t["vout"])
            + t["valueBalanceZat"]
            + sum(t.get(p, {}).get("valueBalanceZat", 0) for p in ("orchard", "ironwood"))
        )

    def outputs(t):
        return {o["scriptPubKey"]["addresses"][0]: o["valueZat"] for o in t["vout"]}

    chain = load("chain")
    assert (
        chain["genesis"] == GENESIS and chain["info"]["upgrades"]["37a5165b"]["status"] == "active"
    )
    intent = load("intent")
    owed = dict(zip(intent["payees"], OWED, strict=True))
    assert load("before")["balances_zat"] == owed
    reward = load("reward")
    cb = reward["coinbase"]
    (utxo,) = reward["mature"]
    assert (
        utxo["generated"]
        and utxo["spendable"]
        and utxo["confirmations"] >= 100
        and utxo["txid"] == cb["txid"]
    )
    sh = tx("shield")
    (i,) = sh["vin"]
    assert (i["txid"], i["vout"]) == (cb["txid"], utxo["vout"])
    (note,) = load("ironwood")
    assert sh["version"] == 6 and sh["ironwood"]["actions"] and not sh["vout"]
    assert not sh["orchard"]["actions"] and not sh["vShieldedOutput"]
    assert (
        note["pool"] == "ironwood"
        and note["txid"] == sh["txid"]
        and note["address"] == intent["shield"]
    )
    assert zats(note["amount"]) == -sh["ironwood"]["valueBalanceZat"]
    fees = {"shield": fee(sh, {cb["txid"]: cb})}
    ids = {"reward": cb["txid"], "shield": sh["txid"]}
    if mode == "exchange":
        stage, final = tx("stage"), tx("final")
        (staged,) = stage["vout"]
        assert not stage["vin"] and stage["ironwood"]["valueBalanceZat"] > 0
        (i,) = final["vin"]
        assert i["txid"] == stage["txid"] and i["vout"] == staged["n"] and outputs(final) == owed
        assert (
            not final["vShieldedSpend"] and not final["vShieldedOutput"] and not final["vjoinsplit"]
        )
        assert not any(final.get(p, {}).get("actions") for p in ("orchard", "ironwood"))
        assert len(final["vout"]) == 3
        after = load("after-next-cycle")
        assert load("after-crash") == load("before") and after == load("after-restart")
        assert load("exchange-crash-interrupt")["mempool"] == [final["txid"]]
        assert load("pending-after-crash")["StageAddress"] == staged["scriptPubKey"]["addresses"][0]
        receipts = load("miner-receipts")
        expect_tx = {final["txid"]}
        fees.update(stage=fee(stage, {}), final=fee(final, {stage["txid"]: stage}))
        retained = zats(note["amount"]) - stage["ironwood"]["valueBalanceZat"]
        ids.update(stage=stage["txid"], final=final["txid"])
    else:
        one, two = tx("direct-first"), tx("direct-second")
        assert one["txid"] != two["txid"] and outputs(one) == outputs(two) == owed
        assert (
            not one["vin"] and not two["vin"] and all(t["ironwood"]["actions"] for t in (one, two))
        )
        assert load("direct-crash-interrupt")["mempool"] == [one["txid"]]
        assert load("direct-after-crash") == load("before") == load("stock-after")
        after = load("direct-after-restart")
        receipts = load("direct-receipts")
        expect_tx = {one["txid"], two["txid"]}
        fees.update(first=fee(one, {}), second=fee(two, {}))
        retained = zats(note["amount"]) - sum(t["ironwood"]["valueBalanceZat"] for t in (one, two))
        ids.update(first=one["txid"], second=two["txid"])
    assert len(receipts) == 3 * len(expect_tx) and all(r["confirmations"] > 0 for r in receipts)
    assert {r["txid"] for r in receipts} == expect_tx
    assert all(v > 0 for v in fees.values())
    rows = []
    for a, v in owed.items():
        payments = [r for r in after["payments"] if r["address"] == a]
        (recorded,) = payments
        assert recorded["zat"] == v and recorded["txid"] == (
            ids["final"] if mode == "exchange" else ids["second"]
        )
        got = sum(zats(r["amount"]) for r in receipts if r["address"] == a)
        assert got == len(expect_tx) * v and after["balances_zat"][a] == 0
        rows.append(
            dict(
                address=a,
                owed_zat=v,
                received_zat=got,
                recorded_zat=v,
                remaining_zat=0,
                overpaid_zat=got - v,
                miner_fee_zat=0,
            )
        )
    assert retained + sum(fees.values()) + sum(r["received_zat"] for r in rows) == zats(
        utxo["amount"]
    )
    return dict(
        mode=mode,
        txids=ids,
        fees_paid_by_pool_zat=fees,
        ironwood_retained_zat=retained,
        miners=rows,
    )


if __name__ == "__main__":
    target = Path(sys.argv[1])
    reports = [verify(target / n, n) for n in ("direct", "exchange")]
    print(json.dumps(reports, indent=2))
