"""Business and revision contract for 预约转化估计."""
from domain import forecasts
from runtime.errors import BusinessError
from tests.support import BusinessCase


class ForecastsTests(BusinessCase):
    kind = 'forecasts'

    def test_seeded_record_applies_domain_rules(self):
        row = forecasts.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(row["status"], "current")
        self.assertEqual(row["revision"], 1)
        for field, expected in {'rank': 1, 'score': 15}.items():
            self.assertEqual(row[field], expected, field)

    def test_dirty_input_domain_branch(self):
        with self.assertRaises(BusinessError) as failure:
            forecasts.apply(self.conn, {**self.payload, **{'conversions': 140}, "ref": "dirty"}, "operator")
        self.assertEqual(failure.exception.code, "domain_rejection")
        self.assertIsNone(forecasts.current(self.conn, "dirty"))

    def test_rejects_field_of_wrong_type(self):
        payload = {**self.payload, "ref": "wrong-type", 'touchpoint_key': None}
        with self.assertRaises(BusinessError) as failure:
            forecasts.apply(self.conn, payload, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertIsNone(forecasts.current(self.conn, "wrong-type"))

    def test_stale_editor_does_not_replace_current_revision(self):
        with self.assertRaises(BusinessError) as failure:
            forecasts.apply(self.conn, self.payload, "operator")
        self.assertEqual(failure.exception.code, "stale_revision")
        self.assertEqual(forecasts.current(self.conn, self.payload["ref"])["revision"], 1)

    def test_revision_chain_retains_source_and_paginates(self):
        ref = self.payload["ref"]
        row = forecasts.apply(self.conn, {**self.payload, "expected_revision": 1, "source": "proof review"}, "operator")
        self.assertEqual((row["revision"], row["prior"], row["source"]), (2, 1, "proof review"))
        history = forecasts.history(self.conn, {"ref": ref, "before_revision": 2, "limit": 1}, "operator")
        self.assertEqual([previous["revision"] for previous in history["revisions"]], [1])
        entries = forecasts.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(entries["after"], ref)
        self.assertFalse(forecasts.available(self.conn, {"after": ref}, "viewer")["entries"])

    def test_withdrawal_closes_reference_and_erases_public_fields(self):
        ref = self.payload["ref"]
        result = forecasts.withdraw(self.conn, {"ref": ref, "expected_revision": 1, "reason": "source withdrawn"}, "admin")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(forecasts.inspect(self.conn, {"ref": ref}, "viewer")["status"], "unavailable")
        self.assertEqual(forecasts.available(self.conn, {}, "viewer")["entries"], [])
        with self.assertRaises(BusinessError) as failure:
            forecasts.apply(self.conn, {**self.payload, "expected_revision": 2}, "operator")
        self.assertEqual(failure.exception.code, "withdrawn")

    def test_stale_parent_hides_derived_record(self):
        from domain import touchpoints
        reference = self.payload['touchpoints']
        touchpoints.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "field correction"}, "admin")
        inspected = forecasts.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(inspected, {"ref": self.payload["ref"], "revision": 1, "status": "unavailable"})
        self.assertEqual(forecasts.available(self.conn, {}, "viewer")["entries"], [])

    def test_live_domain_outcome(self):
        from domain import meter_funnel

        result = meter_funnel.estimate(self.conn, {'forecast': 'forecast-7', 'as_of': '2026-12-09T12:00:00+00:00', 'window_hours': 24}, "viewer")
        for field, expected in {'status': 'estimated', 'mature': 2, 'clicks': 1, 'booked': 1, 'pending': 1, 'ctr': 0.5, 'cvr': 0.6667}.items():
            self.assertEqual(result[field], expected, field)

    def test_live_dirty_request(self):
        from domain import meter_funnel

        result = meter_funnel.estimate(self.conn, {'forecast': 'forecast-7', 'as_of': '2026-12-07T12:00:00+00:00', 'window_hours': 24}, "viewer")
        for field, expected in {'status': 'awaiting_maturity', 'pending': 2}.items():
            self.assertEqual(result[field], expected, field)

    def test_source_change_for_live_command(self):
        from domain import meter_funnel
        from domain.seed import MODULES, samples

        first_name = next(iter(MODULES))
        source = MODULES[first_name]
        reference = samples()[first_name]["ref"]
        source.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "retracted"}, "admin")
        result = meter_funnel.estimate(self.conn, {'forecast': 'forecast-7', 'as_of': '2026-12-09T12:00:00+00:00', 'window_hours': 24}, "viewer")
        self.assertNotEqual(result, {'status': 'estimated', 'mature': 2, 'clicks': 1, 'booked': 1, 'pending': 1, 'ctr': 0.5, 'cvr': 0.6667})
        self.assertNotEqual(result['status'], 'estimated')

    def test_intake_duplicate_conflict_and_late_arrival(self):
        from domain import meter_funnel
        first = {'event':'incoming-first', 'touchpoint':'touch-7', 'trace':'c',
                 'kind':'click', 'at':'2026-12-07T08:30:00+00:00'}
        self.assertEqual(meter_funnel.intake(self.conn, first, 'operator')['status'], 'recorded')
        self.assertEqual(meter_funnel.intake(self.conn, first, 'operator')['status'], 'duplicate')
        with self.assertRaises(BusinessError) as failure:
            meter_funnel.intake(self.conn, {**first, 'kind':'reservation'}, 'operator')
        self.assertEqual(failure.exception.code, 'event_conflict')
        body = {'forecast':'forecast-7', 'window_hours':24, 'as_of':'2026-12-09T12:00:00+00:00'}
        self.assertEqual(meter_funnel.estimate(self.conn, body, 'viewer')['clicks'], 2)

    def test_late_reservation_outside_window_does_not_convert(self):
        from domain import meter_funnel
        entry = {'event':'too-late', 'touchpoint':'touch-7', 'trace':'c',
                 'kind':'reservation', 'at':'2026-12-09T08:30:00+00:00'}
        meter_funnel.intake(self.conn, entry, 'operator')
        body = {'forecast':'forecast-7', 'window_hours':24, 'as_of':'2026-12-09T12:00:00+00:00'}
        self.assertEqual(meter_funnel.estimate(self.conn, body, 'viewer')['booked'], 1)
