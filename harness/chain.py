"""Create the private NU6.3 chain and mature the pool coinbase for the seeded control."""

import base64
import hashlib
import json
import os
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
from decimal import Decimal

GENESIS = "029f11d80ef9765602235e1bc9727e3eb6ba20839319f761fee920d63401e327"
SINK = "tmSmZWx6QXgGUUMpJP26BpdUzxUcHPKmdRh"
OWED = [1234567, 2345678, 3456789]


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(f, timeout=180):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = f()
            if last:
                return last
        except (OSError, RuntimeError) as e:
            last = e
        time.sleep(0.35)
    raise RuntimeError(f"timed out: {last}")


def rpc(portnum, method, params=(), password=None):
    data = json.dumps(dict(jsonrpc="1.0", id="test", method=method, params=params)).encode()
    headers = {"Content-Type": "application/json"}
    if password:
        headers["Authorization"] = (
            "Basic " + base64.b64encode(("test:" + password).encode()).decode()
        )
    req = urllib.request.Request(f"http://127.0.0.1:{portnum}/", data, headers)
    try:
        response = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        response = e
    with response:
        body = json.load(response)
    if body.get("error"):
        raise RuntimeError(f"{method} {json.dumps(body['error'])}")
    return body["result"]


def mine(node, count, address=None):
    height = node("getblockcount")
    for h in range(height + 1, height + count + 1):
        (blk,) = node("generatetoaddress", [1, address]) if address else node("generate", [1])
        wait(lambda: node("getblockhash", [h]) == blk)
    return height + count


def zats(v):
    x = Decimal(str(v)) * 100_000_000
    assert x == int(x)
    return int(x)


def spawn(cmd, directory, logfile, env):
    with logfile.open("ab") as log:
        return subprocess.Popen(
            cmd,
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def bootstrap(private, evidence, binary, owned_processes=None):
    private.mkdir(parents=True)
    evidence.mkdir(parents=True)
    env = dict(
        os.environ, ZECD_REGTEST_NU63_HEIGHT="8", RAYON_NUM_THREADS="2", TOKIO_WORKER_THREADS="2"
    )
    env.pop("ZECD_REGTEST_NU7_HEIGHT", None)
    ext = ".exe" if os.name == "nt" else ""
    binaries = {name: binary / (name + ext) for name in ("zebrad", "zecd")}
    versions = {
        k: {
            "version": subprocess.check_output([v, "--version"], text=True).strip(),
            "sha256": hashlib.file_digest(v.open("rb"), "sha256").hexdigest(),
        }
        for k, v in binaries.items()
    }
    save(evidence / "binaries.json", versions)
    n, p, m, r = [port() for _ in range(4)]
    assert len({n, p, m, r}) == 4
    state = dict(node=n, pool=m, miners=r, password=secrets.token_hex(24), pids=[])

    def start(*args):
        proc = spawn(*args, env)
        if owned_processes is not None:
            owned_processes.append(proc)
        state["pids"].append(proc.pid)
        save(private / "state.json", state)
        return proc

    cfg = f'''[network]
network = "Regtest"
listen_addr = "127.0.0.1:{p}"
initial_mainnet_peers = []
initial_testnet_peers = []
cache_dir = false
[network.testnet_parameters]
disable_pow = true
should_allow_unshielded_coinbase_spends = false
[network.testnet_parameters.activation_heights]
NU5 = 1
NU6 = 1
"NU6.1" = 4
"NU6.2" = 4
"NU6.3" = 8
[[network.testnet_parameters.funding_streams]]
[network.testnet_parameters.funding_streams.height_range]
start = 1
end = 1000000
[[network.testnet_parameters.funding_streams.recipients]]
receiver = "Deferred"
numerator = 12
addresses = []
[[network.testnet_parameters.lockbox_disbursements]]
address = "t27eWDgjFYJGVXmzrXeVjnb5J3uXDM9xH9v"
amount = 1
[mining]
miner_address = "{SINK}"
internal_miner = false
[state]
cache_dir = {json.dumps((private / "chain").as_posix())}
delete_old_database = false
[rpc]
listen_addr = "127.0.0.1:{n}"
enable_cookie_auth = false
'''
    (private / "zebrad.toml").write_text(cfg)
    start(
        [binaries["zebrad"], "-c", private / "zebrad.toml", "start"], private, private / "node.log"
    )
    node = lambda method, args=(): rpc(n, method, args)
    assert wait(lambda: node("getblockhash", [0])) == GENESIS
    assert node("getblockcount") == 0
    mine(node, 8)
    info = node("getblockchaininfo")
    assert any(u["name"] == "NU6.3" and u["status"] == "active" for u in info["upgrades"].values())
    save(evidence / "chain.json", dict(genesis=GENESIS, info=info))
    for wallet, wp in [("pool", m), ("miners", r)]:
        loc = private / wallet
        loc.mkdir()
        cfg = f'''network = "regtest"
datadir = {json.dumps(loc.as_posix())}
default_wallet = "default"
[wallets.default]
[pools]
transparent = true
[backend]
server = "zebra://127.0.0.1:{n}"
[rpc]
bind = "127.0.0.1"
port = {wp}
user = "test"
password = "{state["password"]}"
[keys]
auto_unlock = true
[sync]
interval_secs = 1
[spend]
privacy_policy = "AllowFullyTransparent"
cache_proving_key = false
[health]
enabled = false
'''
        (loc / "zecd.toml").write_text(cfg)
        cmd = [binaries["zecd"], "--datadir", loc, "--regtest"]
        with (loc / "init.log").open("wb") as err:
            subprocess.run(
                cmd + ["init", "--wallet", "default"],
                env=env,
                cwd=loc,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=err,
                timeout=180,
                check=True,
            )
        start(cmd + ["run"], loc, loc / "wallet.log")
        wait(lambda: rpc(wp, "getblockchaininfo", password=state["password"]))
    pool = lambda method, args=(): rpc(m, method, args, state["password"])
    miners = lambda method, args=(): rpc(r, method, args, state["password"])
    state.update(
        reward=pool("getnewaddress", ["", "transparent"]),
        shield=pool("getnewaddress", ["", "orchard"]),
        staging=pool("getnewaddress", ["", "transparent"]),
        payees=[miners("getnewaddress", ["", "transparent"]) for _ in OWED],
    )
    save(private / "state.json", state)
    assert len(set(state["payees"])) == 3
    height = mine(node, 1, state["reward"])
    block = node("getblock", [node("getblockhash", [height]), 1])
    cb = node("getrawtransaction", [block["tx"][0], 1])
    mine(node, 101)
    wait(lambda: pool("getblockcount") == node("getblockcount"))
    available = wait(
        lambda: [
            u
            for u in pool("listunspent", [100])
            if u.get("txid") == cb["txid"]
            and u["spendable"]
            and u["generated"]
            and u["confirmations"] >= 100
        ]
    )
    save(
        evidence / "reward.json",
        dict(height=height, tip=node("getblockcount"), coinbase=cb, mature=available),
    )
    save(
        evidence / "intent.json",
        {k: state[k] for k in ("reward", "shield", "staging", "payees")} | {"owed_zat": OWED},
    )
    print("Fresh NU6.3 regtest and mature transparent coinbase", cb["txid"], flush=True)
    return state
