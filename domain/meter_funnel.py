"""Record camera-meter consultation events and serve mature-window conversion estimates."""
from dataclasses import dataclass
from datetime import datetime, timezone
from math import sqrt

from domain import calibrations, cameras, forecasts, repair_shops, touchpoints
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

EVENT_TYPES = {'impression', 'click', 'reservation'}


def instant(raw):
    try:
        stamp = datetime.fromisoformat(raw)
        if stamp.utcoffset() is None:
            return None
        return int(stamp.timestamp())
    except (ValueError, OSError, OverflowError):
        return None


def intake(conn, body, role):
    event = require_text(body, 'event', limit=80)
    kind = require_text(body, 'kind', limit=30)
    event_time = instant(require_text(body, 'at', limit=30))
    touchpoint = require_text(body, 'touchpoint', limit=80)
    trace = require_text(body, 'trace', limit=80)
    if kind not in EVENT_TYPES or event_time is None:
        raise BusinessError('Event type and explicit timezone timestamp are required', 400, code='invalid_event')
    registration = touchpoints.read_live(conn, touchpoint)
    if registration is None or not registration['enabled']:
        raise BusinessError('Consultation entry is disabled', code='stale_reference')
    item = (event, trace, kind, event_time, touchpoint, registration['revision'])
    prior = conn.execute('SELECT * FROM consultation_events WHERE event=?', (event,)).fetchone()
    if prior and tuple(prior) != item:
        raise BusinessError('Event key cannot be reassigned', code='event_conflict')
    conn.execute('INSERT OR IGNORE INTO consultation_events VALUES(?,?,?,?,?,?)', item)
    return {'event': event, 'status': 'duplicate' if prior else 'recorded', 'kind': kind, 'source_revision': registration['revision']}


@dataclass(frozen=True)
class Rates:
    shown: int
    clicked: int
    booked: int
    pending: int


def rates(conn, source, version, now, window):
    records = conn.execute(
        '''SELECT trace,kind,at FROM consultation_events WHERE entry=? AND entry_rev=? AND at<=?
        ORDER BY trace,at,event''', (source, version, now),
    )
    journeys = {}
    for row in records:
        journey = journeys.setdefault(row['trace'], {event: [] for event in EVENT_TYPES})
        journey[row['kind']].append(row['at'])
    completed = clicks = reservations = pending = 0
    for stage in journeys.values():
        if not stage['impression']:
            continue
        started = stage['impression'][0]
        boundary = started + window
        if boundary > now:
            pending += 1
            continue
        completed += 1
        valid_clicks = [time for time in stage['click'] if started <= time <= boundary]
        if not valid_clicks:
            continue
        clicks += 1
        reservations += int(any(valid_clicks[0] <= time <= boundary for time in stage['reservation']))
    return Rates(completed, clicks, reservations, pending)


def estimate(conn, body, role):
    ref = require_text(body, 'forecast', limit=80)
    as_of = instant(require_text(body, 'as_of', limit=30))
    window_hours = require_int(body, 'window_hours', 1, 168, default=24)
    if as_of is None:
        return {'status': 'needs_review', 'reason': 'invalid_as_of'}
    policy = forecasts.read_live(conn, ref)
    if policy is None:
        return {'status': 'unavailable', 'reason': 'forecast_policy_inactive'}
    point = touchpoints.read_live(conn, policy['touchpoints_ref'])
    calibration = calibrations.read_live(conn, point['calibrations_ref'])
    camera = cameras.read_live(conn, calibration['cameras_ref'])
    shop = repair_shops.read_live(conn, camera['repair_shops_ref'])
    if not point['enabled']:
        return {'status': 'unavailable', 'reason': 'consultation_disabled'}
    sample = rates(conn, point['ref'], point['revision'], as_of, window_hours * 3600)
    if not sample.shown:
        return {'status': 'awaiting_maturity', 'pending': sample.pending}
    ctr = (sample.clicked + 1) / (sample.shown + 2)
    a = sample.booked + 1
    b = sample.clicked - sample.booked + 1
    cvr = a / (a + b)
    spread = sqrt(a * b / ((a + b)**2 * (a + b + 1)))
    return {'status': 'estimated', 'entry': point['ref'], 'entry_revision': point['revision'],
            'mature': sample.shown, 'clicks': sample.clicked, 'booked': sample.booked, 'pending': sample.pending,
            'ctr': round(ctr, 4), 'cvr': round(cvr, 4),
            'approx_cvr_90': [round(max(0, cvr - 1.645 * spread), 4), round(min(1, cvr + 1.645 * spread), 4)],
            'booking_capacity': shop['slots'], 'placement': 'show' if cvr * ctr * shop['slots'] >= 1 else 'hold'}
