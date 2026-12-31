"""Collect every panel independently so one failure cannot blank the dashboard."""
import time

from nw.bitcoin import collect_bitcoin
from nw.ethereum import collect_ethereum
from nw.github import collect_github
from nw.hotspot import collect_hotspot
from nw.internet import collect_internet
from nw.starlink import collect_starlink
from nw.status import panel
from nw.util import scrub


def collect_all(cfg):
    cfg = cfg or {}
    panels = {
        "bitcoin": panel("bitcoin", lambda: collect_bitcoin(cfg.get("bitcoin") or {})),
        "ethereum": panel("ethereum", lambda: collect_ethereum(cfg.get("ethereum") or {})),
        "internet": panel("internet", lambda: collect_internet(cfg.get("internet") or {})),
        "starlink": panel("starlink", lambda: collect_starlink(cfg.get("starlink") or {})),
        "hotspot": panel("hotspot", lambda: collect_hotspot(cfg.get("hotspot") or {})),
        "github": panel("github", lambda: collect_github(cfg.get("github") or {})),
    }
    return scrub({"time": int(time.time()), "panels": panels})
