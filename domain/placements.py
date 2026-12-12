"""驻店安排 · 测光窗 · 相机测光校准咨询预估。

A placement compares every live repair shop under one common phone/web customer
mix, recommends a single shop for the next mobile calibration station, and
records the recommendation together with the exact basis that was dispatched.

The issued record is immutable.  Reading a placement recomputes the *current*
comparison from the event log (so late reservations are picked up) while the
issued shop, action and ranking basis remain exactly what the store received.
"""
from hashlib import sha256
from datetime import datetime, timezone
import json

from domain import meter_funnel
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

CHANNELS = ("phone", "web")
ACTIONS = {"repair_reception": "先修接待", "rescue_bookings": "先救预约"}
# A channel gap is material when it is at least five booking points below the
# pooled benchmark.  Volume weighting decides which shop is worth the visit.
MATERIAL_GAP = 0.05


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM placements_current WHERE ref=?",
        (reference,),
    ).fetchone()


def _rate(booked, shown):
    return (booked + 1) / (shown + 2)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def live_channels(conn):
    """One row per channel that is still reachable through a fully live chain.

    Every upstream reference must point at the *current* revision and that
    revision must not be withdrawn.  A withdrawn camera body or consultation
    point therefore drops out of new placements immediately, while already
    issued placement records keep their own stored basis.
    """
    return conn.execute(
        """
        SELECT s.ref AS shop_ref, s.revision AS shop_revision,
               s.city AS shop_name, s.slots AS slots,
               t.ref AS touch_ref, t.revision AS touch_revision, t.channel
        FROM repair_shops_current AS s
        JOIN cameras_current AS m
          ON m.repair_shops_ref = s.ref AND m.repair_shops_revision = s.revision
        JOIN calibrations_current AS c
          ON c.cameras_ref = m.ref AND c.cameras_revision = m.revision
        JOIN touchpoints_current AS t
          ON t.calibrations_ref = c.ref AND t.calibrations_revision = c.revision
        JOIN forecasts_current AS f
          ON f.touchpoints_ref = t.ref AND f.touchpoints_revision = t.revision
        WHERE s.withdrawn=0 AND m.withdrawn=0 AND c.withdrawn=0
          AND t.withdrawn=0 AND t.enabled=1 AND f.withdrawn=0
        ORDER BY s.ref, t.channel, t.ref
        """
    ).fetchall()


def journey_counts(conn, keys, as_of, window):
    """Mature journeys per consultation point, matching the online estimator.

    Under a 24h attribution window a trace books only when its earliest click at
    or after its first impression is followed by a reservation before the
    window closes.  One grouped pass keeps the comparison inside the latency
    budget while preserving ``meter_funnel.rates`` semantics.
    """
    wanted = set(keys)
    rows = conn.execute(
        """
        WITH scoped AS (
            SELECT entry, entry_rev, trace, kind, at,
                   MIN(CASE WHEN kind='impression' THEN at END)
                       OVER (PARTITION BY entry, entry_rev, trace) AS shown_at
            FROM consultation_events
            WHERE at<=?
        )
        SELECT entry, entry_rev,
               MAX(CASE WHEN kind='impression' THEN 1 ELSE 0 END) AS impressions,
               MIN(shown_at) AS shown_at,
               MIN(CASE WHEN kind='click' AND at>=shown_at THEN at END) AS click_at,
               MIN(CASE WHEN kind='reservation' AND at>=shown_at THEN at END) AS book_at
        FROM scoped
        GROUP BY entry, entry_rev, trace
        """,
        (as_of,),
    )
    counts = {}
    for row in rows:
        key = (row["entry"], row["entry_rev"])
        if key not in wanted or not row["impressions"]:
            continue
        shown, pending, booked = counts.get(key, (0, 0, 0))
        started = row["shown_at"]
        boundary = started + window
        if boundary > as_of:
            counts[key] = (shown, pending + 1, booked)
            continue
        shown += 1
        if (row["click_at"] is not None and row["click_at"] <= boundary
                and row["book_at"] is not None and row["click_at"] <= row["book_at"] <= boundary):
            booked += 1
        counts[key] = (shown, pending, booked)
    return counts


def compare(conn, as_of, window_hours):
    """Direct-standardise every live shop onto the pooled phone/web mix."""
    window = window_hours * 3600
    rows = live_channels(conn)
    keys = {(row["touch_ref"], row["touch_revision"]) for row in rows}
    counts = journey_counts(conn, keys, as_of, window)

    shops = {}
    for row in rows:
        shop = shops.setdefault(row["shop_ref"], {
            "shop_ref": row["shop_ref"],
            "shop_revision": row["shop_revision"],
            "shop_name": row["shop_name"],
            "slots": row["slots"],
            "channels": {channel: [0, 0, 0] for channel in CHANNELS},
        })
        shown, pending, booked = counts.get((row["touch_ref"], row["touch_revision"]), (0, 0, 0))
        cell = shop["channels"][row["channel"]]
        cell[0] += shown
        cell[1] += booked
        cell[2] += pending

    totals = {channel: [0, 0] for channel in CHANNELS}
    for shop in shops.values():
        for channel in CHANNELS:
            totals[channel][0] += shop["channels"][channel][0]
            totals[channel][1] += shop["channels"][channel][1]
    shown_total = sum(value[0] for value in totals.values())
    booked_total = sum(value[1] for value in totals.values())
    pending_total = sum(shop["channels"][c][2] for shop in shops.values() for c in CHANNELS)

    if not shops or shown_total == 0:
        return {
            "as_of": as_of, "as_of_iso": _iso(as_of), "window_hours": window_hours,
            "standard_mix": {}, "benchmark": {}, "ranking": [], "chosen": None,
            "totals": {"shops": len(shops), "shown": shown_total, "booked": booked_total,
                       "pending": pending_total, "mature_consultations": shown_total},
        }

    standard_mix = {channel: totals[channel][0] / shown_total for channel in CHANNELS}
    benchmark = {channel: _rate(totals[channel][1], totals[channel][0]) for channel in CHANNELS}

    entries = []
    for shop in shops.values():
        phones = {}
        standardized = 0.0
        opportunity = 0.0
        opportunity_channel = None
        opportunity_gap = 0.0
        shown = booked = pending = 0
        for channel in CHANNELS:
            cell_shown, cell_booked, cell_pending = shop["channels"][channel]
            shown += cell_shown
            booked += cell_booked
            pending += cell_pending
            rate = _rate(cell_booked, cell_shown) if cell_shown else benchmark[channel]
            phones[channel] = {
                "shown": cell_shown,
                "booked": cell_booked,
                "rate": round(rate, 4),
            }
            standardized += standard_mix[channel] * rate
            if cell_shown:
                gap = benchmark[channel] - rate
                if gap > 0:
                    gain = gap * cell_shown
                    opportunity += gain
                    if gap > opportunity_gap:
                        opportunity_gap = gap
                        opportunity_channel = channel
        entries.append({
            "shop_ref": shop["shop_ref"],
            "shop_revision": shop["shop_revision"],
            "shop_name": shop["shop_name"],
            "slots": shop["slots"],
            "shown": shown,
            "booked": booked,
            "pending": pending,
            "raw_rate": round(booked / shown, 4) if shown else 0.0,
            "standardized_rate": round(standardized, 4),
            "phone": phones["phone"],
            "web": phones["web"],
            "opportunity": round(opportunity, 4),
            "opportunity_channel": opportunity_channel,
            "opportunity_gap": round(opportunity_gap, 4),
        })

    entries.sort(key=lambda entry: (-entry["standardized_rate"], -entry["shown"], entry["shop_ref"]))
    for position, entry in enumerate(entries, 1):
        entry["standardized_rank"] = position
    for position, entry in enumerate(
        sorted(entries, key=lambda entry: (-entry["raw_rate"], -entry["shown"], entry["shop_ref"])), 1
    ):
        entry["raw_rank"] = position

    positive = [entry for entry in entries if entry["opportunity"] > 0]
    if positive:
        chosen = max(positive, key=lambda entry: (entry["opportunity"], entry["shown"], entry["shop_ref"]))
        total_opportunity = sum(entry["opportunity"] for entry in positive)
        share = chosen["opportunity"] / total_opportunity if total_opportunity else 0.0
        material = chosen["opportunity_gap"] >= MATERIAL_GAP and share >= 0.5
        action = "repair_reception" if material else "rescue_bookings"
    else:
        chosen = max(entries, key=lambda entry: (entry["shown"], entry["standardized_rate"], entry["shop_ref"]))
        action = "rescue_bookings"

    chosen = {
        **chosen,
        "action": action,
        "action_label": ACTIONS[action],
        "expected_bookings_gained": chosen["opportunity"],
    }
    return {
        "as_of": as_of,
        "as_of_iso": _iso(as_of),
        "window_hours": window_hours,
        "standard_mix": {channel: round(value, 4) for channel, value in standard_mix.items()},
        "benchmark": {channel: round(value, 4) for channel, value in benchmark.items()},
        "ranking": entries,
        "chosen": chosen,
        "totals": {
            "shops": len(entries),
            "shown": shown_total,
            "booked": booked_total,
            "pending": pending_total,
            "mature_consultations": shown_total,
        },
    }


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO placements_revisions (ref, revision, withdrawn, source, prior, shift, digest, as_of,"
        " window_hours, shop_ref, shop_revision, shop_name, action, basis)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[key] for key in (
            "shift", "digest", "as_of", "window_hours", "shop_ref", "shop_revision",
            "shop_name", "action", "basis",
        ))),
    )


def _shop_view(basis_ranking, shop_ref):
    for entry in basis_ranking:
        if entry["shop_ref"] == shop_ref:
            return entry
    return None


def issue(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    shift = require_text(body, "shift", limit=80)
    as_of = meter_funnel.instant(require_text(body, "as_of", limit=30))
    window_hours = require_int(body, "window_hours", 1, 168, default=24)
    expect = require_int(body, "expected_revision", 0, 1000000000, default=0)
    source = require_text(body, "source", limit=80, default=role)
    if as_of is None:
        raise BusinessError("as_of expects a timestamp with an explicit timezone", 400, code="invalid_field")
    # A shift is issued once.  Repeating the same request (even with the original
    # expected_revision) returns the issued plan instead of adding a second one.
    existing = conn.execute(
        "SELECT * FROM placements_current WHERE shift=? AND withdrawn=0",
        (shift,),
    ).fetchone()
    if existing is not None:
        if (existing["ref"] == reference and existing["as_of"] == as_of
                and existing["window_hours"] == window_hours
                and expect in (0, existing["revision"])):
            return inspect(conn, {"ref": reference}, role)
        raise BusinessError("Shift already has a different issued placement", code="shift_conflict")
    old = current(conn, reference)
    observed = old["revision"] if old else 0
    if old is not None and old["withdrawn"]:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    if old is not None and old["shift"] != shift:
        raise BusinessError("A placement keeps the shift it was issued for", code="shift_conflict")
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")

    basis = compare(conn, as_of, window_hours)
    chosen = basis["chosen"]
    if chosen is None:
        raise BusinessError("No live repair shop can drive a new placement", code="domain_rejection")
    encoded = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    record = {
        "shift": shift,
        "digest": sha256(encoded.encode("utf-8")).hexdigest(),
        "as_of": as_of,
        "window_hours": window_hours,
        "shop_ref": chosen["shop_ref"],
        "shop_revision": chosen["shop_revision"],
        "shop_name": chosen["shop_name"],
        "action": chosen["action"],
        "basis": encoded,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return inspect(conn, {"ref": reference}, role)


def _decode(row):
    try:
        basis = json.loads(row["basis"])
    except ValueError as error:
        raise BusinessError("Stored placement basis is unreadable", code="integrity") from error
    if sha256(row["basis"].encode("utf-8")).hexdigest() != row["digest"]:
        raise BusinessError("Stored placement basis does not match its digest", code="integrity")
    return basis


def inspect(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    shop_ref = require_text(body, "shop", limit=80, default="", allow_empty=True)
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    basis = _decode(row)
    current_chosen = compare(conn, row["as_of"], row["window_hours"])
    live_refs = {entry["shop_ref"] for entry in current_chosen["ranking"]}
    if row["withdrawn"] or row["shop_ref"] not in live_refs:
        status = "unavailable"
    else:
        status = "current"
    if status == "unavailable" and role == "viewer":
        return {"ref": reference, "revision": row["revision"], "status": "unavailable"}

    live = current_chosen

    issued_chosen = basis.get("chosen") or {}
    current_chosen = live.get("chosen") or {}
    changed = (
        issued_chosen.get("shop_ref") != current_chosen.get("shop_ref")
        or issued_chosen.get("action") != current_chosen.get("action")
        or basis.get("totals", {}).get("booked") != live.get("totals", {}).get("booked")
    )
    issued = {
        "revision": row["revision"],
        "shift": row["shift"],
        "as_of": row["as_of"],
        "as_of_iso": _iso(row["as_of"]),
        "window_hours": row["window_hours"],
        "shop_ref": row["shop_ref"],
        "shop_revision": row["shop_revision"],
        "shop_name": row["shop_name"],
        "action": row["action"],
        "action_label": ACTIONS.get(row["action"], row["action"]),
        "digest": row["digest"],
        "standard_mix": basis.get("standard_mix"),
        "benchmark": basis.get("benchmark"),
        "ranking": basis.get("ranking"),
        "chosen": basis.get("chosen"),
        "totals": basis.get("totals"),
    }
    result = {
        "ref": reference,
        "revision": row["revision"],
        "shift": row["shift"],
        "status": status,
        "withdrawn": row["withdrawn"],
        "shop_ref": row["shop_ref"],
        "shop_name": row["shop_name"],
        "action": row["action"],
        "action_label": ACTIONS.get(row["action"], row["action"]),
        "issued": issued,
        "current": live,
        "changed": changed,
        "late_bookings": live["totals"]["booked"] - basis.get("totals", {}).get("booked", live["totals"]["booked"]),
    }
    if shop_ref:
        result["shop"] = {
            "shop_ref": shop_ref,
            "issued": _shop_view(basis.get("ranking") or [], shop_ref),
            "current": _shop_view(live["ranking"], shop_ref),
        }
    return result


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM placements_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    revisions = []
    for row in rows:
        value = dict(row)
        value["basis"] = json.loads(value["basis"])
        revisions.append(value)
    return {"ref": reference, "revisions": revisions}


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old["revision"] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old["withdrawn"]:
        return {"ref": reference, "revision": expect, "status": "withdrawn"}
    record = {key: old[key] for key in (
        "shift", "digest", "as_of", "window_hours", "shop_ref", "shop_revision",
        "shop_name", "action", "basis",
    )}
    save(conn, reference, expect + 1, 1, reason, expect, record)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT ref, revision, shift, as_of, window_hours, shop_ref, shop_name, action"
        " FROM placements_current WHERE ref>? AND withdrawn=0 ORDER BY ref LIMIT ?",
        (cursor, maximum),
    ).fetchall()
    entries = [dict(row) for row in rows]
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}
