"""Uniform panel payloads so a missing source shows as not connected."""

TITLES = {
    "bitcoin": "Bitcoin",
    "ethereum": "Ethereum",
    "internet": "Internet",
    "starlink": "Starlink",
    "hotspot": "Hotspot",
    "github": "GitHub",
}


def ok(panel_id, detail, metrics, title=None):
    return {
        "id": panel_id,
        "title": title or TITLES.get(panel_id, panel_id),
        "ok": True,
        "status": "ok",
        "detail": detail,
        "metrics": metrics or {},
    }


def not_connected(panel_id, detail, title=None):
    return {
        "id": panel_id,
        "title": title or TITLES.get(panel_id, panel_id),
        "ok": False,
        "status": "not connected",
        "detail": str(detail) if detail else "not connected",
        "metrics": {},
    }


def panel(panel_id, collector):
    try:
        result = collector()
    except Exception as exc:
        return not_connected(panel_id, exc)
    if not isinstance(result, dict) or "status" not in result:
        return not_connected(panel_id, "invalid collector result")
    return result
