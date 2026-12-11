from pathlib import Path
import tomllib

CONFIG = tomllib.loads((Path(__file__).resolve().parents[1] / "config.toml").read_text())
