"""Build two pinned processors, run the actual pool and settle one real share round on fresh NU7."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from nu7chain import save, wait

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
import run_baseline as dependencies


def main():
    if not __debug__:
        raise SystemExit("Run without -O so evidence assertions are enabled.")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--source", type=Path)
    ap.add_argument("--work", type=Path)
    args = ap.parse_args()
    if os.name != "nt" or sys.version_info < (3, 11):
        raise SystemExit("Requires Windows x64 and Python 3.11+")
    cache = (args.tools or (dependencies.ROOT / "tools")).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    binary = cache / "node-wallet"
    if not all((binary / (n + ".exe")).is_file() for n in dependencies.BIN_HASH):
        dependencies.load_runtime(binary)
    for n, v in dependencies.BIN_HASH.items():
        assert dependencies.digest(binary / (n + ".exe"), "sha256") == v
    sdk = cache / "sdk/dotnet.exe"
    pg = cache / "pgdist/pgsql/bin/postgres.exe"
    if not sdk.is_file():
        dependencies.tool_archive(
            cache,
            "sdk",
            "https://dotnetcli.blob.core.windows.net/dotnet/Sdk/9.0.321/dotnet-sdk-9.0.321-win-x64.zip",
            dependencies.SDK_HASH,
            cache / "sdk",
        )
    if not pg.is_file():
        dependencies.tool_archive(
            cache,
            "postgres",
            "https://get.enterprisedb.com/postgresql/postgresql-16.10-1-windows-x64-binaries.zip",
            dependencies.PG_HASH,
            cache / "pgdist",
        )
    work = (args.work or (dependencies.ROOT / "runs")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="n7-", dir=work))
    repo = root / "src"
    control = root / "control"
    build = root / "fixed"
    proj = root / "Cycle"
    repo.mkdir()
    shutil.copytree(here.parent / "Cycle", proj, ignore=shutil.ignore_patterns("bin", "obj"))
    env = dict(
        os.environ,
        NU7_TOOLS=str(cache),
        NU7_REPO=str(repo),
        NU7_FIXED=str(build),
        NU7_CONTROL=str(control),
        DOTNET_CLI_HOME=str(cache),
        NUGET_PACKAGES=str(cache / "nuget"),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    source = args.source or "https://github.com/minershaven/miningcore"
    if isinstance(source, Path):
        source = str(source.resolve())
    print("Fresh run", root, flush=True)

    def run(*cmd, cwd=root, timeout=600, log=None):
        with (root / (log or "setup.log")).open("ab") as out:
            subprocess.run(
                cmd,
                cwd=cwd,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=timeout,
            )

    def phase(script, *args):
        print(script, *args, flush=True)
        run(sys.executable, here / (script + ".py"), root, *args, timeout=800, log="driver.log")

    def launch(label, *cmd):
        with (root / (label + ".log")).open("wb") as log:
            return subprocess.Popen(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)

    def await_file(proc, f):
        def check():
            if proc.poll() is not None:
                raise AssertionError("process exited; inspect " + str(root))
            return f()

        return wait(check, 240)

    run("git", "init", "-q", repo)
    run("git", "fetch", "-q", "--depth=1", source, dependencies.COMMIT, cwd=repo)
    run("git", "checkout", "-q", "--detach", "FETCH_HEAD", cwd=repo)
    assert (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        == dependencies.COMMIT
    )
    assert subprocess.check_output([sdk, "--version"], env=env, text=True).strip() == "9.0.321"
    assert "16.10" in subprocess.check_output([pg, "--version"], text=True)
    run("git", "apply", dependencies.PATCHES / "01-ironwood-payout.patch", cwd=repo)

    def compile(dest):
        run(
            sdk,
            "build",
            proj / "Cycle.csproj",
            f"-p:MiningcoreRoot={repo}",
            "-p:DisableGitVersionTask=true",
            "-p:NuGetAudit=false",
            "-p:UseSharedCompilation=false",
            "--disable-build-servers",
            "-m:1",
            "-c",
            "Release",
            "-o",
            dest,
            "--verbosity",
            "quiet",
        )
        libs = json.loads(
            (repo / "src/Miningcore/obj/project.assets.json").read_text(encoding="utf-8-sig")
        )["libraries"]
        assert {k: v["sha512"] for k, v in libs.items() if v["type"] == "package"} == json.loads(
            (here.parent / "packages.json").read_text()
        )

    compile(control)
    for patch in ["02-zecd-reward-classifier.patch", "regtest-only/03-regtest-mining.patch"]:
        run("git", "apply", "--check", dependencies.PATCHES / patch, cwd=repo)
        run("git", "apply", dependencies.PATCHES / patch, cwd=repo)
    compile(build)
    services = launch("services", sys.executable, here / "services.py", root)
    pool = None
    try:
        await_file(services, lambda: (root / "ready.json").is_file())
        phase("context")
        pool = launch("pool", sdk, build / "Miningcore.dll", "-c", root / "cluster.json")
        await_file(
            pool,
            lambda: any(
                "Stratum ports" in line and " online" in line
                for line in (root / "pool.log").read_text(errors="replace").splitlines()
            ),
        )
        phase("miners")
        phase("phases", "baseline")
        phase("phases", "cycle", "fixed1")
        phase("phases", "mature")
        phase("boundary")
        phase("settle")
        run(sys.executable, here / "check_evidence.py", root / "evidence", log="verification.log")
        save(
            root / "evidence/pins.json",
            dict(
                miningcore=dependencies.COMMIT,
                zecd="3a8a2ef813206c159e289116ed25ae2c641a698d",
                zebra="6d1e414d6f55e4180d0e47baaa934bf97d5b4fec",
                dotnet="9.0.321",
                postgres="16.10",
                assemblies_sha256={
                    p.name: dependencies.digest(p / "Miningcore.dll", "sha256")
                    for p in (control, build)
                },
            ),
        )
        print("PASS", root / "evidence", flush=True)
    finally:
        if pool and pool.poll() is None:
            pool.terminate()
            pool.wait(30)
        (root / "STOP").touch()
        services.wait(90)


if __name__ == "__main__":
    main()
