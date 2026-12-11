"""Two loopback Stratum clients solve Equihash(48,5) and submit only their assigned jobs."""

import collections
import hashlib
import itertools
import json
import socket
import struct

from context import node, r, root, s
from nu7chain import save, wait


def solutions(header):
    def leaves():
        for g in range(52):
            d = hashlib.blake2b(
                header + struct.pack("<I", g),
                digest_size=60,
                person=b"ZcashPoW" + struct.pack("<II", 48, 5),
            ).digest()
            for j in range(min(10, 512 - g * 10)):
                yield int.from_bytes(d[6 * j : 6 * j + 6], "big"), (10 * g + j,)

    rows = list(leaves())
    for rnd in range(5):
        buckets = collections.defaultdict(list)
        for val, ix in rows:
            buckets[val >> (40 - rnd * 8)].append((val, ix))
        rows = []
        for group in buckets.values():
            for (x, i), (y, j) in itertools.combinations(group, 2):
                if (rnd == 4 and x != y) or not set(i).isdisjoint(j):
                    continue
                rows.append((x ^ y, (i + j if i[0] < j[0] else j + i)))
    for _, indices in rows:
        val = 0
        for i in indices:
            val = (val << 9) | i
        yield val.to_bytes(36, "big")


class Miner:
    def __init__(self, addr):
        self.addr = addr
        self.conn = socket.create_connection(("127.0.0.1", r["stratum"]), timeout=30)
        self.f = self.conn.makefile("rwb")
        self.job = None
        self.target = 0
        self.seq = 0
        self.extra = self.call("mining.subscribe", ["NU7-regtest/1"])[1]
        assert self.call("mining.authorize", [addr + ".cpu", "x"]) is True
        while not self.job or not self.target:
            self.recv()

    def recv(self):
        msg = json.loads(self.f.readline())
        traffic.append(dict(miner=self.addr, received=msg))
        if msg.get("method") == "mining.notify":
            self.job = msg["params"]
        if msg.get("method") == "mining.set_target":
            self.target = int(msg["params"][0], 16)
        return msg

    def call(self, m, args, expect_error=False):
        self.seq += 1
        req = dict(id=self.seq, method=m, params=args)
        traffic.append(dict(miner=self.addr, sent=req))
        self.f.write((json.dumps(req) + "\n").encode())
        self.f.flush()
        while True:
            ans = self.recv()
            if ans.get("id") == self.seq:
                if expect_error:
                    assert "invalid solution" in str(ans.get("error")), ans
                    return ans["error"]
                assert not ans.get("error"), ans
                return ans["result"]

    def submit(self, win, offset):
        job, ver, prev, merkle, comm, ntime, bits, _ = self.job
        for idx in range(offset, offset + 10000):
            ex2 = idx.to_bytes(32 - len(bytes.fromhex(self.extra)), "little").hex()
            header = bytes.fromhex(ver + prev + merkle + comm + ntime + bits + self.extra + ex2)
            for sol in solutions(header):
                hdr = header + b"\x24" + sol
                digest = hashlib.sha256(hashlib.sha256(hdr).digest()).digest()[::-1]
                val = int.from_bytes(digest, "big")
                if val > self.target or (val <= block_target) != win:
                    continue
                assert (
                    self.call(
                        "mining.submit", [self.addr + ".cpu", job, ntime, ex2, "24" + sol.hex()]
                    )
                    is True
                )
                return dict(
                    miner=self.addr,
                    header=hdr.hex(),
                    hash=digest.hex(),
                    share_target=f"{self.target:064x}",
                    block_target=f"{block_target:064x}",
                    winner=win,
                    nonce_trials=idx - offset + 1,
                )
        raise RuntimeError("nonce search exhausted")


if __name__ == "__main__":
    traffic = []
    accepted = []
    ev = root / "evidence"
    block_target = int(node("getblocktemplate", [{}])["target"], 16)
    try:
        clients = [Miner(a) for a in s["payees"]]
        probe = clients[0]
        bad_nonce = "ef" * (32 - len(bytes.fromhex(probe.extra)))
        probe.call(
            "mining.submit",
            [probe.addr + ".cpu", probe.job[0], probe.job[5], bad_nonce, "24" + "00" * 36],
            expect_error=True,
        )
        for i, (client, win) in enumerate(
            [(clients[0], False), (clients[0], False), (clients[1], True)]
        ):
            accepted.append(client.submit(win, i * 10000))
            save(ev / "accepted.json", accepted)
        h = wait(lambda: node("getblockhash", [13]))
        assert accepted[-1]["hash"] == h, (h, accepted[-1])
        b = node("getblock", [h, 1])
        tx = node("getrawtransaction", [b["tx"][0], 1])
        save(ev / "found.json", dict(block=b, coinbase=tx))
    finally:
        save(ev / "stratum.json", traffic)
