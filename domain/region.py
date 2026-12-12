"""Deterministic 12-shop region fixture and placement rehearsal.

The desk fixture (``domain.seed``) supplies the twelfth shop, 云津.  Adding the
eleven shops below gives twelve repair shops and exactly 1,200 mature
consultations at ``AS_OF``.  Six traces are deliberately left without a
reservation so that the next shift can receive them as late reservation mail.
"""
from datetime import datetime, timezone

from domain import calibrations, cameras, forecasts, meter_funnel, placements, repair_shops, touchpoints
from domain import seed as desk_seed

AS_OF = "2026-12-10T12:00:00+00:00"
BASE = meter_funnel.instant("2026-12-06T00:00:00+00:00")

# name, slots, phone shown/booked, web shown/booked
SHOPS = (
    ("西桥", 8, 50, 5, 200, 170),
    ("南仓", 6, 200, 100, 20, 16),
    ("北站", 9, 300, 63, 20, 16),
    ("东湖", 5, 50, 22, 10, 8),
    ("中山", 7, 50, 25, 10, 8),
    ("江畔", 4, 50, 20, 10, 8),
    ("高新", 10, 50, 24, 10, 8),
    ("北关", 5, 40, 16, 10, 8),
    ("南湖", 6, 40, 18, 10, 8),
    ("书院", 4, 30, 12, 10, 8),
    ("桥西", 3, 20, 7, 7, 6),
)
LATE_SHOP = 3  # 北站, the largest phone desk
# Traces that were seen but never booked, so a later shift can upload them.
LATE_INDEXES = range(200, 206)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _ensure(conn, module, payload):
    if module.current(conn, payload["ref"]) is None:
        module.apply(conn, payload, "operator")


def _events(conn, reference, shown, booked):
    rows = []
    for index in range(shown):
        started = BASE + index * 60
        trace = f"{reference}-{index:04d}"
        rows.append((f"{trace}-see", trace, "impression", started, reference, 1))
        rows.append((f"{trace}-click", trace, "click", started + 600, reference, 1))
        if index < booked:
            rows.append((f"{trace}-book", trace, "reservation", started + 900, reference, 1))
    conn.executemany(
        "INSERT OR IGNORE INTO consultation_events VALUES(?,?,?,?,?,?)",
        rows,
    )


def seed(conn):
    desk_seed.seed(conn)
    for position, (name, slots, phone_shown, phone_booked, web_shown, web_booked) in enumerate(SHOPS, 1):
        shop = f"region-shop-{position:02d}"
        camera = f"region-camera-{position:02d}"
        calibration = f"region-cal-{position:02d}"
        _ensure(conn, repair_shops, {"ref": shop, "city": name, "slots": slots})
        _ensure(conn, cameras, {
            "ref": camera, "shop_key": shop, "mount": "M42", "age": 8, "repair_shops": shop,
        })
        _ensure(conn, calibrations, {
            "ref": calibration, "camera_key": camera, "meter": 99, "target": 100, "cameras": camera,
        })
        for channel, shown, booked in (("phone", phone_shown, phone_booked), ("web", web_shown, web_booked)):
            point = f"{shop}-{channel}"
            _ensure(conn, touchpoints, {
                "ref": point, "calibration_key": calibration, "channel": channel,
                "enabled": True, "calibrations": calibration,
            })
            _ensure(conn, forecasts, {
                "ref": f"{point}-forecast", "touchpoint_key": point,
                "observations": shown, "conversions": booked, "touchpoints": point,
            })
            _events(conn, point, shown, booked)
    return {
        "shops": len(SHOPS) + 1,
        "as_of": AS_OF,
        "late_touchpoint": f"region-shop-{LATE_SHOP:02d}-phone",
        "late_candidates": [f"region-shop-{LATE_SHOP:02d}-phone-{index:04d}" for index in LATE_INDEXES],
    }


def late_entries():
    """Six reservation uploads that arrive after the morning placement is issued."""
    reference = f"region-shop-{LATE_SHOP:02d}-phone"
    for index in LATE_INDEXES:
        started = BASE + index * 60
        trace = f"{reference}-{index:04d}"
        yield {
            "event": f"late-{index}",
            "trace": trace,
            "kind": "reservation",
            "at": _iso(started + 900),
            "touchpoint": reference,
        }


def demo(conn):
    seed(conn)
    request = {
        "ref": "placement-morning",
        "shift": "2026-12-11-morning",
        "as_of": AS_OF,
        "window_hours": 24,
    }
    issued = placements.issue(conn, request, "operator")
    late = [meter_funnel.intake(conn, entry, "operator") for entry in late_entries()]
    retried = placements.issue(conn, request, "operator")
    after = placements.inspect(conn, {"ref": request["ref"]}, "operator")
    next_shift = placements.issue(conn, {
        "ref": "placement-next-morning",
        "shift": "2026-12-12-morning",
        "as_of": AS_OF,
        "window_hours": 24,
    }, "operator")
    return {
        "issued": {
            "ref": issued["ref"],
            "revision": issued["revision"],
            "shift": issued["shift"],
            "shop_name": issued["shop_name"],
            "action": issued["action"],
            "action_label": issued["action_label"],
            "status": issued["status"],
        },
        "late": late,
        "retry_revision": retried["revision"],
        "instances": conn.execute(
            "SELECT COUNT(*) FROM placements_revisions WHERE ref=?", (request["ref"],)
        ).fetchone()[0],
        "after": {
            "issued_shop": after["issued"]["shop_name"],
            "issued_action": after["issued"]["action"],
            "current_shop": after["current"]["chosen"]["shop_name"] if after["current"]["chosen"] else None,
            "late_bookings": after["late_bookings"],
            "changed": after["changed"],
            "rank_by_shop": {
                entry["shop_name"]: entry["standardized_rank"] for entry in after["current"]["ranking"]
            },
        },
        "next_shift": {
            "ref": next_shift["ref"],
            "shift": next_shift["shift"],
            "shop_name": next_shift["shop_name"],
            "action": next_shift["action"],
            "totals": next_shift["issued"]["totals"],
        },
    }
