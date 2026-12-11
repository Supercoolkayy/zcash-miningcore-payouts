"""Reproduce the seeded NU6.3 control, direct-payment and staged-payment cases."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from baseline_checks import verify
from chain import bootstrap, mine, port, save, wait
from experiment import Experiment

HERE = Path(__file__).resolve().parent
COMMIT = "a39c58455daa447af0c539b6c2c32eff1fbae882"
SDK_HASH = "bad4818927b80cf836c3b5865e5e9cbc77c2bbee68cfcf51307a2dde644546719e88a77ebf9664bbcb1848a0d606d8626982af117b157344b6c5da93369f1cf3"
PG_HASH = "ebb3b6af4fa69dea9951b66855bc4d42dc04e56ccb9aa7024ce3c58bd89d6b0c"
ROOT = HERE.parent
PATCHES = ROOT / "patches"
RUNTIME = json.loads((ROOT / "runtime.json").read_text(encoding="utf-8"))
BIN_HASH = {
    name.removesuffix(".exe"): info["release_sha256"] for name, info in RUNTIME["files"].items()
}


def load_runtime(binary):
    archive = ROOT / RUNTIME["asset"]
    if not archive.is_file():
        raise SystemExit(f"Download {archive.name} from the release and place it beside README.md")
    if digest(archive, "sha256") != RUNTIME["sha256"]:
        raise SystemExit(f"Checksum mismatch for {archive.name}")
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(binary, ["zecd.exe", "zebrad.exe"])


def digest(path, algo):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algo).hexdigest()


def tool_archive(cache, name, url, key, target):
    zip_path = cache / (name + ".zip")
    algo = "sha512" if len(key) == 128 else "sha256"
    if not zip_path.exists() or digest(zip_path, algo) != key:
        print("Downloading", name, flush=True)
        urllib.request.urlretrieve(url, zip_path)
    if digest(zip_path, algo) != key:
        raise ValueError(f"{name} checksum mismatch")
    with zipfile.ZipFile(zip_path) as z:
        members = z.namelist()
        if name == "postgres":
            members = [
                f for f in members if f.startswith(("pgsql/bin/", "pgsql/share/", "pgsql/lib/"))
            ]
        z.extractall(target, members)


@contextmanager
def daemons():
    procs = []
    try:
        yield procs
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=45)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--tools", type=Path, help="Cache containing sdk/dotnet.exe and pgdist/pgsql/bin"
    )
    ap.add_argument(
        "--bin", type=Path, help="Directory containing the pinned Zebra and zecd binaries"
    )
    ap.add_argument("--source", help="Optional local git clone containing the pinned commit")
    ap.add_argument(
        "--built", type=Path, help="Reuse the three processor builds from a trusted earlier run"
    )
    ap.add_argument(
        "--work", type=Path, help="Parent directory for fresh private state and evidence"
    )
    args = ap.parse_args()
    if os.name != "nt":
        raise SystemExit("This binary kit targets Windows x64.")
    cache = (args.tools or ROOT / "tools").resolve()
    cache.mkdir(exist_ok=True, parents=True)
    binary = (args.bin or cache / "node-wallet").resolve()
    if not args.bin:
        load_runtime(binary)
    for name, expected in BIN_HASH.items():
        assert digest(binary / (name + ".exe"), "sha256") == expected
    dotnet = cache / "sdk/dotnet.exe"
    pg = cache / "pgdist/pgsql/bin"
    if not dotnet.exists():
        tool_archive(
            cache,
            "sdk",
            "https://dotnetcli.blob.core.windows.net/dotnet/Sdk/9.0.321/dotnet-sdk-9.0.321-win-x64.zip",
            SDK_HASH,
            cache / "sdk",
        )
    if not (pg / "postgres.exe").exists():
        tool_archive(
            cache,
            "postgres",
            "https://get.enterprisedb.com/postgresql/postgresql-16.10-1-windows-x64-binaries.zip",
            PG_HASH,
            cache / "pgdist",
        )
    parent = (args.work or ROOT / "runs").resolve()
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="payout-", dir=parent))
    ev = root / "evidence"
    ev.mkdir()
    print("Run directory", root, flush=True)
    start = time.monotonic()
    build_root = args.built.resolve() if args.built else root
    repo = build_root / "miningcore"
    cycle = root / "Cycle"
    shutil.copytree(HERE / "Cycle", cycle, ignore=shutil.ignore_patterns("bin", "obj"))
    env = dict(
        os.environ,
        DOTNET_CLI_HOME=str(cache),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_PROCESSOR_COUNT="2",
        DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
        NUGET_PACKAGES=str(cache / "nuget"),
    )

    def run(*cmd, log=None, cwd=root):
        if log:
            with (root / log).open("wb") as out:
                subprocess.run(
                    cmd, cwd=cwd, env=env, check=True, stdout=out, stderr=subprocess.STDOUT
                )
        else:
            subprocess.run(cmd, cwd=cwd, env=env, check=True)

    assert subprocess.check_output([dotnet, "--version"], env=env, text=True).strip() == "9.0.321"
    assert "16.10" in subprocess.check_output([pg / "postgres", "--version"], text=True)
    if not args.built:
        run("git", "init", "-q", repo)
        upstream = (
            str(Path(args.source).resolve())
            if args.source
            else "https://github.com/minershaven/miningcore"
        )
        run("git", "fetch", "-q", "--depth=1", upstream, COMMIT, cwd=repo)
        run("git", "checkout", "-q", "--detach", "FETCH_HEAD", cwd=repo)
    assert (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip() == COMMIT
    )
    lock = json.loads((HERE / "packages.json").read_text())

    def build(label):
        print("Building", label, flush=True)
        run(
            dotnet,
            "build",
            cycle / "Cycle.csproj",
            f"-p:MiningcoreRoot={repo}",
            "-p:DisableGitVersionTask=true",
            "-p:NuGetAudit=false",
            "-p:UseSharedCompilation=false",
            "--disable-build-servers",
            "-m:1",
            "-c",
            "Release",
            "--verbosity",
            "quiet",
            log=label + "-build.log",
        )
        libs = json.loads(
            (repo / "src/Miningcore/obj/project.assets.json").read_text(encoding="utf-8-sig")
        )["libraries"]
        assert {k: v["sha512"] for k, v in libs.items() if v["type"] == "package"} == lock
        shutil.copytree(cycle / "bin/Release/net9.0", root / ("processor-" + label))

    if not args.built:
        build("stock")
        run("git", "apply", PATCHES / "diagnostics/direct-only.patch", cwd=repo)
        build("direct")
        run("git", "apply", "-R", PATCHES / "diagnostics/direct-only.patch", cwd=repo)
        run("git", "apply", PATCHES / "01-ironwood-payout.patch", cwd=repo)
        build("exchange")
    run("git", "apply", "--check", "-R", PATCHES / "01-ironwood-payout.patch", cwd=repo)
    assemblies = {
        name: digest(build_root / ("processor-" + name) / "Miningcore.dll", "sha256")
        for name in ("stock", "direct", "exchange")
    }
    assert len(set(assemblies.values())) == 3
    save(ev / "assemblies.json", assemblies)
    dbport = port()
    password = secrets.token_hex(24)
    pwfile = root / "db.password"
    pwfile.write_text(password)
    env["PGPASSWORD"] = password
    data = root / "pgdata"
    run(
        pg / "initdb",
        "-D",
        data,
        "-U",
        "miningcore",
        "-A",
        "scram-sha-256",
        f"--pwfile={pwfile}",
        "--no-locale",
        "-E",
        "UTF8",
        log="initdb.log",
    )
    script = repo / "src/Miningcore/Persistence/Postgres/Scripts"
    run(
        pg / "pg_ctl",
        "-D",
        data,
        "-l",
        root / "postgres.log",
        "-o",
        f"-h 127.0.0.1 -p {dbport}",
        "-w",
        "start",
    )
    try:
        for mode in ("direct", "exchange"):
            pgargs = ["-h", "127.0.0.1", "-p", str(dbport), "-U", "miningcore"]
            run(pg / "createdb", "--maintenance-db=postgres", *pgargs, mode)
            sqlargs = ["-X", "-q", *pgargs, "-d", mode, "-v", "ON_ERROR_STOP=1"]
            run(pg / "psql", *sqlargs, "-f", script / "createdb.sql", log=mode + "-schema.log")
            if mode == "exchange":
                run(pg / "psql", *sqlargs, "-f", script / "zecd_payout.sql")
            priv = root / (mode + "-private")
            evidence = ev / mode
            with daemons() as procs:
                bootstrap(priv, evidence, binary, procs)
                ex = Experiment(
                    priv,
                    evidence,
                    dotnet,
                    pg,
                    repo,
                    dbport,
                    password,
                    build_root
                    / ("processor-" + ("stock" if mode == "direct" else mode))
                    / "Cycle.dll",
                    mode,
                )
                if mode == "direct":
                    ex.stock()
                    assert "Method not found: z_getbalance" in (evidence / "stock.log").read_text()
                    shield = ex.shield_broadcast("stock")
                    ex.confirm(shield, "shield")
                    mine(ex.node, 11)
                    notes = wait(
                        lambda: [
                            u
                            for u in ex.wallet("listunspent", [8])
                            if u["pool"] == "ironwood" and u["txid"] == shield
                        ]
                    )
                    save(evidence / "ironwood.json", notes)
                    ex.fee_probe()
                    ex.cycle = build_root / "processor-direct/Cycle.dll"
                    ex.direct()
                else:
                    ex.exchange()
                report = verify(evidence, mode)
                save(evidence / "reconciliation.json", report)
                print(mode, report["txids"], flush=True)
    finally:
        run(pg / "pg_ctl", "-D", data, "-m", "fast", "-w", "stop")
    save(
        ev / "run.json",
        dict(
            completed=datetime.now(timezone.utc).isoformat(),
            seconds=round(time.monotonic() - start, 1),
            commit=COMMIT,
        ),
    )
    print("PASS — decoded money flow and restart reconciliation:", ev, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so evidence assertions are enabled.")
    if os.name == "nt":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(
            0x80000001
        )  # keep system awake during the run
    try:
        main()
    finally:
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
