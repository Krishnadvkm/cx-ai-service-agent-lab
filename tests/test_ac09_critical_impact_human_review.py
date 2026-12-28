"""AC-09 verifies early human review for two correlated reports."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

from incident_workflow import CriticalImpactOverride
from vpn_report_correlation import VerifiedVPNReport, handle_correlated_vpn_report


class TestAC09CriticalImpactHumanReview(unittest.TestCase):
    def test_override_routes_two_matching_reports_for_human_review_once(self):
        start = datetime(2026, 12, 28, 17, 0, tzinfo=timezone.utc)
        priya = VerifiedVPNReport(
            "REQ-AC09-001", "LAB-PRIYA", "Sunnyvale", "vpn_connection_failure",
            start, dashboard_restored_via_workaround=True,
        )
        daniel = VerifiedVPNReport(
            "REQ-AC09-002", "LAB-DANIEL", "Sunnyvale", "vpn_connection_failure",
            start + timedelta(minutes=3),
        )
        reason = (
            "BR-02 critical-impact override: VPN failure blocks a time-critical "
            "customer operation with no approved workaround. Routed for human "
            "review after two qualifying reports, before the three-report "
            "outage threshold."
        )
        actions = Mock()
        actions.continue_individual_support.return_value = {"status": "vpn_open"}
        actions.route_human_review.return_value = {"status": "human_review_requested"}
        common = {
            "suspected_outage_team": "Network Operations On-Call",
            "suspected_outage_priority": "P2",
            "submit_suspected_outage": actions.submit_suspected_outage,
            "route_outage": actions.route_human_review,
            "continue_individual_support": actions.continue_individual_support,
        }

        first_group, first_response = handle_correlated_vpn_report(
            priya, (), record_event=actions.record_priya_event, **common
        )
        actions.route_human_review.assert_not_called()
        matching_reports, response = handle_correlated_vpn_report(
            daniel, first_group,
            record_event=actions.record_daniel_event,
            critical_impact_override=CriticalImpactOverride("Network Operations On-Call", reason),
            **common,
        )

        self.assertEqual(first_response, {"status": "vpn_open"})
        self.assertEqual(matching_reports, (priya, daniel))
        self.assertTrue(matching_reports[0].dashboard_restored_via_workaround)
        self.assertFalse(matching_reports[1].dashboard_restored_via_workaround)
        self.assertEqual(response, {"status": "human_review_requested"})
        actions.continue_individual_support.assert_called_once_with(priya)
        actions.submit_suspected_outage.assert_not_called()
        actions.route_human_review.assert_called_once_with("Network Operations On-Call")
        actions.record_priya_event.assert_any_call("dashboard_access_restored_via_workaround")
        self.assertEqual(
            actions.mock_calls[-6:],
            [
                call.record_daniel_event("vpn_correlation_site=Sunnyvale"),
                call.record_daniel_event("vpn_correlation_symptom=vpn_connection_failure"),
                call.record_daniel_event("vpn_correlation_distinct_employees=2"),
                call.record_daniel_event("br01_below_outage_threshold=3"),
                call.record_daniel_event(reason),
                call.route_human_review("Network Operations On-Call"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
