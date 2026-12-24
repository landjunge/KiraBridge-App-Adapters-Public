"""Compare the working tree with a git ref on this machine.

Both versions run alternately, so background load hits them alike.
Usage: uv run python tests/bench/compare.py v0.2.0 [rounds]
"""

import json
import os
import platform
import statistics
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[2]


def measure(source: Path) -> dict:
    env = {**os.environ, "PYTHONPATH": str(source)}
    done = subprocess.run([sys.executable, str(ROOT / "tests/bench/scenarios.py")], env=env,
                          capture_output=True, text=True, timeout=900)
    if done.returncode:
        raise SystemExit(done.stderr[-2000:])
    return json.loads(done.stdout.splitlines()[-1])


def p95(samples):
    ordered = sorted(samples)
    return ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]


def main():
    ref, rounds = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "base.tar"
        subprocess.run(["git", "-C", str(ROOT), "archive", "-o", str(archive), ref, "src"],
                       check=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(tmp)
        sources = {ref: Path(tmp) / "src", "working tree": ROOT / "src"}
        runs = {name: [] for name in sources}
        for number in range(rounds):
            order = list(sources) if number % 2 == 0 else list(sources)[::-1]
            for name in order:
                runs[name].append(measure(sources[name]))
    print(f"{platform.platform()}, {rounds} alternating rounds, milliseconds")
    print(f"| scenario | {ref} p50 / p95 | new p50 / p95 | p50 speed-up | cold old / new |")
    print("|---|---|---|---|---|")
    for scenario in runs[ref][0]:
        cells, medians, cold = [], [], []
        for name in sources:
            warm = [x for r in runs[name] for x in r[scenario]["warm"]]
            medians.append(statistics.median(warm))
            cells.append(f"{medians[-1]:.1f} / {p95(warm):.1f}")
            cold.append(statistics.median([r[scenario]["cold"] for r in runs[name]]))
        print(f"| {scenario} | {cells[0]} | {cells[1]} | {medians[0] / medians[1]:.1f}× "
              f"| {cold[0]:.0f} / {cold[1]:.0f} |")


if __name__ == "__main__":
    main()
