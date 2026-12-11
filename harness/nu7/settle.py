import sys

from context import build, here, node, pg, r, repo, root, wallet
from nu7chain import SINK, mine, save, wait, zats
from phases import cb, cycle, dotnet, ev, ledger

# The shared crash fixture stops the processor while its payment INSERT is blocked.
sys.path.insert(0, str(here.parent))
from experiment import Experiment

ex = Experiment(root / "private", ev, dotnet, pg, repo, r["dbport"], r["dbpw"], build / "Cycle.dll")


def confirm(txid, name):
    wait(lambda: txid in node("getrawmempool"), 300)
    for _ in range(12):
        mine(node, 1, SINK)
        tx = node("getrawtransaction", [txid, 1])
        if tx.get("blockhash"):
            break
    b = node("getblock", [tx["blockhash"], 1])
    assert txid in b["tx"] and node("getblockhash", [b["height"]]) == b["hash"]
    save(ev / (name + ".json"), dict(transaction=tx, block=b))
    return tx


def synced():
    h = node("getblockcount")
    for w in ["pool", "miners"]:
        wait(lambda: wallet("getblockcount", [], w) >= h)


def advance():
    mine(node, 11, SINK)
    synced()


def receipts():
    return wallet("listunspent", [1], "miners")


def run():
    shields = node("getrawmempool")
    assert len(shields) == 1, shields
    shield = confirm(shields[0], "shield")
    assert [x.get("txid") for x in shield["vin"]] == [cb]
    advance()
    notes = [
        x for x in wallet("listunspent", [8]) if x["txid"] == shields[0] and x["pool"] == "ironwood"
    ]
    assert len(notes) == 1 and notes[0]["spendable"]
    save(ev / "ironwood.json", notes)
    cycle("stage")
    journal = ex.pending()
    stageid = ex.completed(journal["StageOperation"])
    stage = confirm(stageid, "stage")
    advance()
    paid = ex.crash_after_broadcast("payment-interrupt")
    snap = ledger("broadcast-before-record")
    assert not snap["payments"] and len(snap["zecd_payout_batch"]) == 1
    final = confirm(paid, "payment")
    assert [vin.get("txid") for vin in final["vin"]] == [stageid]
    synced()
    cycle("recovery")
    first = ledger("after-recovery")
    assert len(first["payments"]) == 2 and not first["zecd_payout_batch"]
    before = receipts()
    assert len(before) == 2
    cycle("extra-cycle")
    second = ledger("after-extra-cycle")
    after = receipts()
    assert first == second and before == after and node("getrawmempool") == []
    save(ev / "receipts.json", after)
    # Sweep every canonical block from the pool find through the extra cycle.
    noncb = []
    for height in range(13, node("getblockcount") + 1):
        b = node("getblock", [node("getblockhash", [height]), 1])
        noncb.extend(b["tx"][1:])
    assert noncb == [shields[0], stageid, paid], noncb
    save(
        ev / "chain-audit.json",
        dict(
            start=13,
            end=node("getblockcount"),
            non_coinbase_txids=noncb,
            mempool_after_extra=node("getrawmempool"),
            recipient_wallet_tx=wallet("gettransaction", [paid], "miners"),
            pool_unspent=wallet("listunspent", [1]),
        ),
    )
    print(
        "Confirmed",
        paid,
        "payments",
        [(o["address"], zats(o["amount"])) for o in after],
        flush=True,
    )


if __name__ == "__main__":
    run()
