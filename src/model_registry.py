from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
from .learning_engine import fit
from .strategies import BASE, VERSION


@lru_cache(maxsize=4)
def public(name):
    return json.loads(
        (Path(__file__).resolve().parents[1] / "reports" / name).read_text()
    )


def update(state, t):
    models = state.setdefault("models", [])
    week = datetime.fromtimestamp(t, timezone.utc).strftime("%G-W%V")
    count = sum(b["trades"] for name, b in state["books"].items() if name in BASE)
    if not models:
        models.append(
            dict(
                version=VERSION + "-initial",
                week=week,
                count=count,
                observations=state.get("observations", 0),
                mapping=public("net_model_registry.json")["BTC"]["2025"],
            )
        )
    last = models[-1]
    if (
        week != last["week"]
        and count - last["count"] >= 50
        and state.get("observations", 0) - last.get("observations", 0) >= 50
    ):
        cells = {}
        for name, b in state["books"].items():
            for regime, pair in b["cells"].items():
                cells.setdefault(regime, {})[name] = pair
        models.append(
            dict(
                version=f"{VERSION}-{week}",
                week=week,
                count=count,
                observations=state.get("observations", 0),
                mapping=fit(cells),
            )
        )
    return models[-1]
