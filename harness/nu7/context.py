import json
import os
import subprocess
import sys
from pathlib import Path

from nu7chain import rpc, save

here = Path(__file__).resolve().parent
root = Path(sys.argv[1]).resolve()
cache = Path(os.environ["NU7_TOOLS"])
repo = Path(os.environ["NU7_REPO"])
build = Path(os.environ["NU7_FIXED"])
control = Path(os.environ["NU7_CONTROL"])
s = json.loads((root / "private/state.json").read_text())
r = json.loads((root / "ready.json").read_text())
pg = cache / "pgdist/pgsql/bin"


def sql(q):
    return subprocess.check_output(
        [
            pg / "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            "127.0.0.1",
            "-p",
            str(r["dbport"]),
            "-U",
            "miningcore",
            "-d",
            "postgres",
            "-c",
            q,
        ],
        env=dict(os.environ, PGPASSWORD=r["dbpw"]),
        text=True,
    ).strip()


def wallet(method, args=(), who="pool"):
    return rpc(s[who], method, args, s["password"])


def node(method, args=()):
    return rpc(s["node"], method, args)


def config():
    cfg = json.loads((repo / "examples/zcash_pool.json").read_text(encoding="utf-8-sig"))
    coin = json.loads((repo / "src/Miningcore/coins.json").read_text(encoding="utf-8-sig"))["zcash"]
    params = coin["networks"]["regtest"]
    params.update(
        diff1="7" + "f" * 63,
        solutionSize=36,
        solutionPreambleSize=1,
        solver=dict(hash="equihash", args=[48, 5, "ZcashPoW"]),
    )
    save(root / "coins.json", {"zcash": coin})
    cfg["coinTemplates"] = [str(root / "coins.json")]
    cfg["api"]["enabled"] = False
    cfg["logging"]["level"] = "debug"
    cfg["paymentProcessing"]["enabled"] = False
    cfg["persistence"]["postgres"].update(port=r["dbport"], password=r["dbpw"], database="postgres")
    p = cfg["pools"][0]
    p.update(
        id="zec-test",
        address=s["reward"],
        ports={str(r["stratum"]): dict(difficulty=1, listenAddress="127.0.0.1")},
        daemons=[dict(host="127.0.0.1", port=s["node"], user="local", password="local")],
        jobRebroadcastTimeout=600,
        blockRefreshInterval=1000,
        zecdTransparentPayouts=True,
        zecdPayoutDaemon=dict(
            host="127.0.0.1", port=s["pool"], user="test", password=s["password"]
        ),
    )
    p["z-address"] = s["shield"]
    p["rewardRecipients"] = [dict(address=s["reward"], percentage=10)]
    p["paymentProcessing"].update(payoutScheme="PROP", minimumPayment=0.001)
    save(
        root / "evidence/rules.json",
        dict(
            pool=p["id"],
            scheme=p["paymentProcessing"],
            reward_recipients=p["rewardRecipients"],
            ports=p["ports"],
            network=params,
        ),
    )
    save(root / "cluster.json", cfg)
    save(
        root / "private/cycle.json",
        dict(
            pool=p,
            db=f"Host=127.0.0.1;Port={r['dbport']};Database=postgres;Username=miningcore;Password={r['dbpw']}",
        ),
    )


if __name__ == "__main__":
    config()
    print(sql("select version()"))
    vals = {
        t: int(sql("select count(*) from " + t))
        for t in ("shares", "blocks", "balances", "payments", "balance_changes")
    }
    assert not any(vals.values())
    save(
        root / "evidence/zero.json",
        dict(
            table_rows=vals,
            miner_wallet=wallet("listunspent", [0], "miners"),
            pool_wallet=wallet("listunspent", [0]),
        ),
    )
