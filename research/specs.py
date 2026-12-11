"""Timestamp current contract specifications; never retroactively apply current filters."""

from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import urlopen
from .data import SYMBOLS

if __name__ == "__main__":
    url = "https://fapi.binance.com/fapi/v1/exchangeInfo"
    with urlopen(url, timeout=20) as r:
        source = json.load(r)
    specs = {
        x["symbol"]: {
            k: x.get(k)
            for k in (
                "pair",
                "contractType",
                "status",
                "onboardDate",
                "deliveryDate",
                "baseAsset",
                "quoteAsset",
                "marginAsset",
                "filters",
            )
        }
        for x in source["symbols"]
        if x["symbol"] in {s + "USDT" for s in SYMBOLS}
    }
    target = Path("reports/contract_specs.json")
    versions = json.loads(target.read_text()) if target.exists() else []
    if not versions or specs != versions[-1]["contracts"]:
        versions.append(
            dict(
                observed=datetime.now(timezone.utc).isoformat(),
                source=url,
                contracts=specs,
            )
        )
        target.write_text(json.dumps(versions, indent=2))
