"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import repair_shops, cameras, calibrations, touchpoints, forecasts
from domain.meter_funnel import instant
from runtime.errors import BusinessError

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
MODULES = {
    'repair_shops': repair_shops,
    'cameras': cameras,
    'calibrations': calibrations,
    'touchpoints': touchpoints,
    'forecasts': forecasts,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            module.apply(conn, record, "operator")
    events = [
        ('seen-a', 'a', 'impression', '2026-12-07T08:00:00+00:00'),
        ('click-a', 'a', 'click', '2026-12-07T09:00:00+00:00'),
        ('book-a', 'a', 'reservation', '2026-12-07T09:10:00+00:00'),
        ('book-again', 'a', 'reservation', '2026-12-07T09:20:00+00:00'),
        ('pending-b', 'b', 'impression', '2026-12-09T08:00:00+00:00'),
        ('pre-sale-c', 'c', 'reservation', '2026-12-07T05:00:00+00:00'),
        ('seen-c', 'c', 'impression', '2026-12-07T08:00:00+00:00'),
    ]
    conn.executemany('INSERT OR IGNORE INTO consultation_events VALUES(?,?,?,?,?,?)',
                     [(event, trace, kind, instant(at), 'touch-7', 1) for event, trace, kind, at in events])
    return {"examples": len(source), "desk": 'forecast-7'}


def demo(conn):
    source = samples()
    target = source['forecasts']["ref"]
    clean = forecasts.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['forecasts'], **{'conversions': 140}, "ref": "correction-example"}
    try:
        forecasts.apply(conn, changed, "operator")
    except BusinessError as error:
        dirty = error.payload()
    else:
        raise RuntimeError("Dirty example unexpectedly accepted")
    reference = source['repair_shops']["ref"]
    stop = repair_shops.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = forecasts.inspect(conn, {"ref": target}, "viewer")
    return {"result": clean, "dirty": dirty, "source_revision": stop, "current_view": now}
