from context import node, wallet
from nu7chain import SINK, mine, save, wait
from phases import baseline, cb, cycle, ev, ledger


def pending(label, progress):
    snap = ledger(label)
    (b,) = snap["blocks"]
    assert (b["status"], b["confirmationprogress"]) == ("pending", progress), b
    assert not snap["balance_changes"] and not snap["payments"]


if __name__ == "__main__":
    cycle("fixed99")
    pending("fixed99", 0.99)
    mine(node, 1, SINK)
    wait(lambda: wallet("gettransaction", [cb])["confirmations"] == 100)
    save(
        ev / "wallet100.json",
        dict(tx=wallet("gettransaction", [cb]), unspent=wallet("listunspent", [0])),
    )
    baseline("stock100")
    cycle("fixed100")
    snap = ledger("fixed100")
    print(
        "classification",
        snap["blocks"][0]["status"],
        "credits",
        [(v["address"], v["amount"]) for v in snap["balance_changes"]],
    )
    assert snap["blocks"][0]["status"] == "confirmed" and len(snap["balance_changes"]) == 2
