"""One-command offline reproducibility after downloading the caches."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import shutil


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("checkpoints", type=Path)
    parser.add_argument("reports", type=Path)
    args = parser.parse_args()
    out = args.reports
    out.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MPLCONFIGDIR": "/tmp/walt-mpl",
    }

    def run(module, *arguments):
        subprocess.run(
            [sys.executable, "-m", "research." + module, *map(str, arguments)],
            env=env,
            check=True,
        )

    run("data", args.cache)
    primary = args.checkpoints / "primary"
    adjusted = args.checkpoints / "net"
    run("run", args.cache, primary)
    for minutes in (5, 15, 30, 240, 1440):
        run("run", args.cache, primary, "--symbols", "BTC", "--minutes", minutes)
    run("summarize", primary, out)
    run("run", args.cache, adjusted, "--net-target")
    run("summarize", adjusted, adjusted / "reports")
    for filename in ("strategy_ranking.json", "model_registry.json"):
        target = (
            "net_target_ranking.json"
            if filename.startswith("strategy")
            else "net_model_registry.json"
        )
        shutil.copyfile(adjusted / "reports" / filename, out / target)
    run("ml", args.cache, out / "ml_benchmark.json")
    run("open_interest", args.cache, out / "open_interest.json")
    run("fomc", args.cache, out / "fomc_subset.json")
    run("manifest", args.cache, out / "data_manifest.json")
    run("sentiment_history", args.cache, out / "sentiment_history.json")
    run("regime_review", args.cache, out / "regime_stress.json")
    run("supplement", primary, out)


if __name__ == "__main__":
    main()
