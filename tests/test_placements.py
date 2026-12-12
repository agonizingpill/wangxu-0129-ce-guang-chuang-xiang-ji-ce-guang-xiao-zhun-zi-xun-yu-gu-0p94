"""驻店安排: common-mix comparison, issued basis, late arrivals and retraction."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import time
import unittest

from domain import calibrations, cameras, meter_funnel, placements, region, touchpoints
from runtime import dispatch, storage
from runtime.errors import BusinessError


class RegionCase(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / "region.sqlite3"
        with storage.transaction(self.path) as conn:
            region.seed(conn)
        self.conn = self.enterContext(storage.connect(self.path))
        self.conn.isolation_level = None
        self.request = {
            "ref": "placement-morning",
            "shift": "2026-12-11-morning",
            "as_of": region.AS_OF,
            "window_hours": 24,
        }

    def issue(self, **overrides):
        return placements.issue(self.conn, {**self.request, **overrides}, "operator")


class CommonMixTests(RegionCase):
    def test_region_has_twelve_shops_and_1200_mature_consults(self):
        basis = placements.compare(self.conn, meter_funnel.instant(region.AS_OF), 24)
        self.assertEqual(basis["totals"]["shops"], 12)
        self.assertEqual(basis["totals"]["mature_consultations"], 1200)
        self.assertAlmostEqual(sum(basis["standard_mix"].values()), 1.0, places=3)

    def test_standardised_rate_uses_one_shared_mix(self):
        basis = placements.compare(self.conn, meter_funnel.instant(region.AS_OF), 24)
        mix = basis["standard_mix"]
        by_shop = {entry["shop_name"]: entry for entry in basis["ranking"]}
        for entry in basis["ranking"]:
            expected = mix["phone"] * entry["phone"]["rate"] + mix["web"] * entry["web"]["rate"]
            self.assertAlmostEqual(entry["standardized_rate"], expected, delta=1e-4)
        self.assertEqual(by_shop["南仓"]["standardized_rank"], 1)
        self.assertNotEqual(by_shop["西桥"]["raw_rank"], by_shop["西桥"]["standardized_rank"])

    def test_west_bridge_high_raw_rate_masks_weak_phone_desk(self):
        basis = placements.compare(self.conn, meter_funnel.instant(region.AS_OF), 24)
        by_shop = {entry["shop_name"]: entry for entry in basis["ranking"]}
        west = by_shop["西桥"]
        self.assertEqual(west["raw_rank"], 1)
        self.assertGreater(west["standardized_rank"], 1)
        self.assertLess(west["phone"]["rate"], by_shop["南仓"]["phone"]["rate"])

    def test_journey_counts_match_the_online_estimator(self):
        as_of = meter_funnel.instant(region.AS_OF)
        rows = placements.live_channels(self.conn)
        keys = {(row["touch_ref"], row["touch_revision"]) for row in rows}
        counts = placements.journey_counts(self.conn, keys, as_of, 24 * 3600)
        for key in keys:
            sample = meter_funnel.rates(self.conn, key[0], key[1], as_of, 24 * 3600)
            self.assertEqual(counts.get(key, (0, 0, 0)), (sample.shown, sample.pending, sample.booked), key)

    def test_chosen_shop_and_action_follow_opportunity_not_raw_ranking(self):
        basis = placements.compare(self.conn, meter_funnel.instant(region.AS_OF), 24)
        self.assertEqual(basis["chosen"]["shop_name"], "北站")
        self.assertEqual(basis["chosen"]["action"], "repair_reception")
        self.assertEqual(basis["chosen"]["opportunity_channel"], "phone")
        self.assertGreater(basis["chosen"]["opportunity"], 0)


class IssueTests(RegionCase):
    def test_issue_returns_shop_action_and_full_basis(self):
        row = self.issue()
        self.assertEqual((row["shop_name"], row["action"], row["status"]), ("北站", "repair_reception", "current"))
        self.assertEqual(row["issued"]["totals"]["mature_consultations"], 1200)
        self.assertEqual(len(row["issued"]["ranking"]), 12)
        self.assertEqual(row["issued"]["chosen"]["shop_name"], "北站")

    def test_same_shift_retry_does_not_add_a_second_plan(self):
        first = self.issue()
        second = self.issue()
        across_process = self.issue(expected_revision=1)
        self.assertEqual(first["revision"], second["revision"])
        self.assertEqual(first["revision"], across_process["revision"])
        count = self.conn.execute(
            "SELECT COUNT(*) FROM placements_revisions WHERE ref=?", (first["ref"],)
        ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_a_different_shift_cannot_reuse_the_issued_plan(self):
        self.issue()
        with self.assertRaises(BusinessError) as failure:
            self.issue(shift="2026-12-11-evening")
        self.assertEqual(failure.exception.code, "shift_conflict")

    def test_invalid_as_of_is_a_field_error(self):
        with self.assertRaises(BusinessError) as failure:
            self.issue(as_of="2026-12-11T08:00:00")
        self.assertEqual(failure.exception.status, 400)

    def test_available_and_history_paginate(self):
        self.issue()
        listing = placements.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(listing["after"], "placement-morning")
        self.assertFalse(placements.available(self.conn, {"after": "placement-morning"}, "viewer")["entries"])
        history = placements.history(self.conn, {"ref": "placement-morning"}, "operator")
        self.assertEqual(history["revisions"][0]["shop_name"], "北站")


class LateArrivalTests(RegionCase):
    def test_late_reservations_update_current_comparison_but_not_issued_basis(self):
        issued = self.issue()
        for entry in region.late_entries():
            self.assertEqual(meter_funnel.intake(self.conn, entry, "operator")["status"], "recorded")
        now = placements.inspect(self.conn, {"ref": issued["ref"]}, "operator")
        self.assertEqual(now["late_bookings"], 6)
        self.assertTrue(now["changed"])
        self.assertEqual((now["issued"]["shop_name"], now["issued"]["action"]), ("北站", "repair_reception"))
        issued_north = next(e for e in now["issued"]["ranking"] if e["shop_name"] == "北站")
        current_north = next(e for e in now["current"]["ranking"] if e["shop_name"] == "北站")
        self.assertGreater(current_north["phone"]["booked"], issued_north["phone"]["booked"])
        self.assertGreater(current_north["standardized_rate"], issued_north["standardized_rate"])

    def test_duplicate_late_upload_counts_once(self):
        issued = self.issue()
        entry = next(region.late_entries())
        meter_funnel.intake(self.conn, entry, "operator")
        self.assertEqual(meter_funnel.intake(self.conn, entry, "operator")["status"], "duplicate")
        now = placements.inspect(self.conn, {"ref": issued["ref"]}, "operator")
        self.assertEqual(now["late_bookings"], 1)

    def test_next_shift_issues_a_new_plan_that_uses_the_late_records(self):
        issued = self.issue()
        for entry in region.late_entries():
            meter_funnel.intake(self.conn, entry, "operator")
        following = self.issue(ref="placement-next", shift="2026-12-12-morning")
        self.assertEqual(following["ref"], "placement-next")
        self.assertEqual(following["issued"]["totals"]["booked"],
                         issued["issued"]["totals"]["booked"] + 6)
        self.assertNotEqual(following["issued"]["digest"], issued["issued"]["digest"])
        # The already-issued plan keeps its own basis and shop.
        old = placements.inspect(self.conn, {"ref": issued["ref"]}, "operator")
        self.assertEqual(old["issued"]["totals"]["booked"], issued["issued"]["totals"]["booked"])


class PerShopLookupTests(RegionCase):
    def test_each_shop_can_be_read_back_against_the_same_mix(self):
        issued = self.issue()
        north = placements.inspect(self.conn, {"ref": issued["ref"], "shop": "region-shop-03"}, "operator")
        self.assertEqual(north["shop"]["issued"]["shop_name"], "北站")
        self.assertEqual(north["shop"]["current"]["shop_name"], "北站")
        self.assertEqual(north["shop"]["current"]["standardized_rank"], 11)
        for entry in issued["current"]["ranking"]:
            view = placements.inspect(
                self.conn, {"ref": issued["ref"], "shop": entry["shop_ref"]}, "viewer"
            )
            self.assertEqual(view["shop"]["current"]["standardized_rate"], entry["standardized_rate"])


class RetractionTests(RegionCase):
    def test_retracted_consultation_point_cannot_drive_a_new_placement(self):
        self.issue()
        touchpoints.withdraw(
            self.conn,
            {"ref": "region-shop-03-phone", "expected_revision": 1, "reason": "point retracted"},
            "admin",
        )
        next_shift = self.issue(ref="placement-next", shift="2026-12-12-morning")
        north = next(e for e in next_shift["issued"]["ranking"] if e["shop_name"] == "北站")
        self.assertEqual((north["phone"]["shown"], north["phone"]["booked"]), (0, 0))
        self.assertNotEqual(next_shift["shop_name"], "北站")
        self.assertEqual(next_shift["shop_name"], "西桥")
        old = placements.inspect(self.conn, {"ref": "placement-morning"}, "operator")
        self.assertEqual(old["issued"]["shop_name"], "北站")
        self.assertGreater(
            next(e for e in old["issued"]["ranking"] if e["shop_name"] == "北站")["phone"]["shown"], 0
        )

    def test_retracted_camera_body_drops_out_of_new_placements(self):
        cameras.withdraw(
            self.conn,
            {"ref": "region-camera-03", "expected_revision": 1, "reason": "body retracted"},
            "admin",
        )
        row = self.issue()
        self.assertEqual(len(row["issued"]["ranking"]), 11)
        self.assertNotIn("北站", [entry["shop_name"] for entry in row["issued"]["ranking"]])

    def test_retracted_calibration_drops_the_shop(self):
        calibrations.withdraw(
            self.conn,
            {"ref": "region-cal-03", "expected_revision": 1, "reason": "calibration retracted"},
            "admin",
        )
        row = self.issue()
        self.assertEqual(len(row["issued"]["ranking"]), 11)
        self.assertNotIn("北站", [entry["shop_name"] for entry in row["issued"]["ranking"]])


class RevisionAndIntegrityTests(RegionCase):
    def test_withdrawal_closes_the_placement_and_frees_the_shift(self):
        issued = self.issue()
        closed = placements.withdraw(
            self.conn,
            {"ref": issued["ref"], "expected_revision": 1, "reason": "station moved"},
            "admin",
        )
        self.assertEqual(closed["revision"], 2)
        inspected = placements.inspect(self.conn, {"ref": issued["ref"]}, "viewer")
        self.assertEqual(inspected["status"], "unavailable")
        with self.assertRaises(BusinessError) as failure:
            self.issue()
        self.assertEqual(failure.exception.code, "withdrawn")
        replanned = self.issue(ref="placement-noon", expected_revision=0)
        self.assertEqual(replanned["revision"], 1)
        self.assertNotEqual(replanned["ref"], issued["ref"])

    def test_tampered_basis_is_rejected(self):
        issued = self.issue()
        self.conn.execute(
            "UPDATE placements_revisions SET basis=? WHERE ref=? AND revision=1",
            (json.dumps({"chosen": {"shop_name": "西桥"}}), issued["ref"]),
        )
        with self.assertRaises(BusinessError) as failure:
            placements.inspect(self.conn, {"ref": issued["ref"]}, "operator")
        self.assertEqual(failure.exception.code, "integrity")

    def test_role_permissions(self):
        from domain import commands

        self.assertIn("admin", commands.OPERATIONS["withdraw-placement"][1])
        self.assertIn("operator", commands.OPERATIONS["placement"][1])
        self.assertNotIn("viewer", commands.OPERATIONS["placement"][1])


class LatencyTests(RegionCase):
    def test_repeated_inspection_meets_the_service_budget(self):
        dispatch.invoke("placement", self.request, "operator", self.path)
        for _ in range(10):
            dispatch.invoke("inspect-placement", {"ref": self.request["ref"]}, "viewer", self.path)
        samples = []
        for _ in range(160):
            started = time.perf_counter()
            outcome = dispatch.invoke(
                "inspect-placement", {"ref": self.request["ref"]}, "viewer", self.path
            )
            samples.append((time.perf_counter() - started) * 1000)
            self.assertEqual(outcome["status"], "current")
        within = sum(1 for elapsed in samples if elapsed < 25)
        self.assertGreaterEqual(within, 152, sorted(samples)[-10:])
