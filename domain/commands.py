"""CLI and HTTP command table for 测光窗 · 相机测光校准咨询预估."""
from domain import repair_shops, cameras, calibrations, touchpoints, forecasts

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'shop': (repair_shops.apply, TEAM),
    'inspect-shop': (repair_shops.inspect, ALL),
    'history-shop': (repair_shops.history, TEAM),
    'withdraw-shop': (repair_shops.withdraw, ADMIN),
    'list-shop': (repair_shops.available, ALL),
    'camera': (cameras.apply, TEAM),
    'inspect-camera': (cameras.inspect, ALL),
    'history-camera': (cameras.history, TEAM),
    'withdraw-camera': (cameras.withdraw, ADMIN),
    'list-camera': (cameras.available, ALL),
    'calibration': (calibrations.apply, TEAM),
    'inspect-calibration': (calibrations.inspect, ALL),
    'history-calibration': (calibrations.history, TEAM),
    'withdraw-calibration': (calibrations.withdraw, ADMIN),
    'list-calibration': (calibrations.available, ALL),
    'touchpoint': (touchpoints.apply, TEAM),
    'inspect-touchpoint': (touchpoints.inspect, ALL),
    'history-touchpoint': (touchpoints.history, TEAM),
    'withdraw-touchpoint': (touchpoints.withdraw, ADMIN),
    'list-touchpoint': (touchpoints.available, ALL),
    'forecast': (forecasts.apply, TEAM),
    'inspect-forecast': (forecasts.inspect, ALL),
    'history-forecast': (forecasts.history, TEAM),
    'withdraw-forecast': (forecasts.withdraw, ADMIN),
    'list-forecast': (forecasts.available, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-shop',
    'history-shop',
    'withdraw-shop',
    'list-shop',
    'camera',
    'inspect-camera',
    'history-camera',
    'withdraw-camera',
    'list-camera',
    'calibration',
    'inspect-calibration',
    'history-calibration',
    'withdraw-calibration',
    'list-calibration',
    'touchpoint',
    'inspect-touchpoint',
    'history-touchpoint',
    'withdraw-touchpoint',
    'list-touchpoint',
    'forecast',
    'inspect-forecast',
    'history-forecast',
    'withdraw-forecast',
    'list-forecast',
})


from domain import meter_funnel
OPERATIONS['estimate-meter-consults'] = (meter_funnel.estimate, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'estimate-meter-consults'}


OPERATIONS['record-consult-event'] = (meter_funnel.intake, TEAM)

from domain import placements
OPERATIONS['placement'] = (placements.issue, TEAM)
OPERATIONS['inspect-placement'] = (placements.inspect, ALL)
OPERATIONS['history-placement'] = (placements.history, TEAM)
OPERATIONS['withdraw-placement'] = (placements.withdraw, ADMIN)
OPERATIONS['list-placement'] = (placements.available, ALL)
NO_REPLAY = NO_REPLAY | {
    'inspect-placement',
    'history-placement',
    'withdraw-placement',
    'list-placement',
}
