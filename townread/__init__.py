"""Town Read: every public review of every business of one kind in a city, read by SubQ Savant in a single prompt."""
import os, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = pathlib.Path(os.environ.get("TOWNREAD_DATA") or ROOT / "data")


def market_dir(slug: str) -> pathlib.Path:
    """A market is one prompt's worth of businesses: one city, or several cities read together."""
    if not re.fullmatch(r"[a-z0-9-]{1,40}", slug):
        raise ValueError(f"not a market name: {slug!r}")
    return DATA / "markets" / slug
