import ctypes
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from nu7chain import bootstrap, port, save

root = Path(sys.argv[1]).resolve()
root.mkdir(parents=True, exist_ok=True)
evidence = root / "evidence"
cache = Path(os.environ["NU7_TOOLS"])
pg = cache / "pgdist/pgsql/bin"
scripts = Path(os.environ["NU7_REPO"]) / "src/Miningcore/Persistence/Postgres/Scripts"


def run(*args):
    subprocess.run(list(args), stdout=log, stderr=subprocess.STDOUT, check=True, timeout=100)


procs = []
ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
try:
    s = bootstrap(root / "private", evidence, cache / "node-wallet", procs)
    with (root / "pg-setup.log").open("w") as log:
        d = port()
        pw = secrets.token_hex(20)
        (root / "db.pw").write_text(pw)
        os.environ["PGPASSWORD"] = pw
        run(
            pg / "initdb",
            "-D",
            root / "pg",
            "-U",
            "miningcore",
            "-A",
            "scram-sha-256",
            f"--pwfile={root / 'db.pw'}",
            "--no-locale",
            "-E",
            "UTF8",
        )
        run(
            pg / "pg_ctl",
            "-D",
            root / "pg",
            "-l",
            root / "pg.log",
            "-o",
            f"-h 127.0.0.1 -p {d}",
            "-w",
            "start",
        )
        for name in ["createdb.sql", "zecd_payout.sql"]:
            run(
                pg / "psql",
                "-X",
                "-q",
                "-h",
                "127.0.0.1",
                "-p",
                str(d),
                "-U",
                "miningcore",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                scripts / name,
            )
        save(root / "ready.json", dict(dbport=d, dbpw=pw, stratum=port()))
    while not (root / "STOP").exists():
        time.sleep(1)
finally:
    if (root / "pg/postmaster.pid").exists():
        subprocess.run([pg / "pg_ctl", "-D", root / "pg", "-m", "fast", "-w", "stop"])
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
            p.wait(20)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
