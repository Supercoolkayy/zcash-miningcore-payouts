import json
import os
import subprocess
import sys

from context import build, cache, control, node, pg, r, repo, root, sql, wallet
from nu7chain import SINK, mine, save, wait

ev = root / "evidence"
dotnet = cache / "sdk/dotnet.exe"
cb = json.loads((ev / "found.json").read_text())["block"]["tx"][0]


def rows(table):
    key = {
        "shares": "created, miner, worker",
        "balances": "poolid, address",
        "zecd_payout_batch": "poolid",
    }.get(table, "id")
    return json.loads(
        sql(
            f"SELECT coalesce(json_agg(row_to_json(q)),'[]'::json) FROM (SELECT * FROM {table} ORDER BY {key}) q"
        )
    )


def ledger(name):
    snap = {
        t: rows(t)
        for t in (
            "shares",
            "blocks",
            "balance_changes",
            "balances",
            "payments",
            "zecd_payout_batch",
        )
    }
    save(ev / (name + ".json"), snap)
    return snap


def cycle(label, db="postgres", stock=False):
    d = root / ("cycle-" + db)
    d.mkdir(exist_ok=True)
    cfg = json.loads((root / "private/cycle.json").read_text())
    cfg["db"] = cfg["db"].replace("Database=postgres", "Database=" + db)
    save(d / "cycle.json", cfg)
    path = (control if stock else build) / "Cycle.dll"
    with (root / (label + ".log")).open("w", encoding="utf-8") as log:
        subprocess.run(
            [dotnet, path, d, root / "coins.json"],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=600,
        )


def baseline(label):
    db = "control_" + label
    args = ["-h", "127.0.0.1", "-p", str(r["dbport"]), "-U", "miningcore"]
    env = dict(os.environ, PGPASSWORD=r["dbpw"])

    def pgcmd(name, *args):
        return subprocess.check_output(
            [pg / name, *args], env=env, stderr=subprocess.STDOUT, text=True
        )

    pgcmd("createdb", "--maintenance-db=postgres", *args, db)
    path = repo / "src/Miningcore/Persistence/Postgres/Scripts"
    psql = ["-XqAt", "-v", "ON_ERROR_STOP=1", *args, "-d", db]
    for f in ["createdb.sql", "zecd_payout.sql"]:
        pgcmd("psql", *psql, "-f", path / f)
    dump = root / (label + ".sql")
    pgcmd(
        "pg_dump",
        *args,
        "-d",
        "postgres",
        "--data-only",
        "-t",
        "blocks",
        "-t",
        "shares",
        "-f",
        dump,
    )
    pgcmd("psql", *psql, "-f", dump)
    cycle(label, db, True)
    result = pgcmd("psql", *psql, "-c", "select row_to_json(b) from blocks b")
    save(
        ev / (label + ".json"),
        dict(
            block=json.loads(result),
            source_database="snapshot of real pending block and shares",
            wallet=wallet("gettransaction", [cb]),
        ),
    )
    assert json.loads(result)["status"] == "orphaned", result


if __name__ == "__main__":
    if sys.argv[2] == "baseline":
        wait(
            lambda: (
                int(sql("SELECT count(*) FROM shares")) == 3
                and int(sql("SELECT count(*) FROM blocks")) == 1
            )
        )
        save(ev / "immature-wallet.json", wait(lambda: wallet("gettransaction", [cb])))
        ledger("accepted-ledger")
        baseline("stock1")
    elif sys.argv[2] == "mature":
        mine(node, 98, SINK)
        wait(lambda: wallet("gettransaction", [cb])["confirmations"] == 99)
        save(
            ev / "wallet99.json",
            dict(tx=wallet("gettransaction", [cb]), unspent=wallet("listunspent", [0])),
        )
    elif sys.argv[2] == "cycle":
        cycle(sys.argv[3])
        ledger(sys.argv[3])
