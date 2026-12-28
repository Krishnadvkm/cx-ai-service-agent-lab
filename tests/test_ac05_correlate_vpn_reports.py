"""AC-05 verifies two matched reports and employee-scoped workarounds."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

from vpn_report_correlation import VerifiedVPNReport, handle_correlated_vpn_report


class TestAC05CorrelateVPNReports(unittest.TestCase):
    def test_two_matching_reports_continue_separate_support_without_escalating(self):
        first_reported_at = datetime(2026, 12, 28, 17, 0, tzinfo=timezone.utc)
        priya = VerifiedVPNReport(
            "REQ-AC05-001", "LAB-EMPLOYEE-001", "Sunnyvale", "vpn_connection_failure",
            first_reported_at, dashboard_restored_via_workaround=True,
        )
        daniel = VerifiedVPNReport(
            "REQ-AC05-002", "LAB-EMPLOYEE-002", "Sunnyvale", "vpn_connection_failure",
            first_reported_at + timedelta(minutes=3),
        )
        route_outage = Mock()
        submit_suspected_outage = Mock()
        individual_support = Mock(side_effect=[
            {"status": "vpn_open", "dashboard_access": "restored_via_workaround"},
            {"status": "vpn_open", "dashboard_access": "blocked", "step": "Restart the VPN client"},
        ])
        priya_trace = Mock()
        daniel_trace = Mock()

        first_group, priya_response = handle_correlated_vpn_report(
            priya, (),
            suspected_outage_team="Network Operations On-Call",
            suspected_outage_priority="P2",
            submit_suspected_outage=submit_suspected_outage,
            route_outage=route_outage,
            continue_individual_support=individual_support,
            record_event=priya_trace,
        )
        second_group, daniel_response = handle_correlated_vpn_report(
            daniel, first_group,
            suspected_outage_team="Network Operations On-Call",
            suspected_outage_priority="P2",
            submit_suspected_outage=submit_suspected_outage,
            route_outage=route_outage,
            continue_individual_support=individual_support,
            record_event=daniel_trace,
        )

        self.assertEqual(first_group, (priya,))
        self.assertEqual(second_group, (priya, daniel))
        self.assertTrue(second_group[0].dashboard_restored_via_workaround)
        self.assertFalse(second_group[1].dashboard_restored_via_workaround)
        self.assertEqual(individual_support.call_args_list, [call(priya), call(daniel)])
        self.assertEqual(
            priya_response, {"status": "vpn_open", "dashboard_access": "restored_via_workaround"}
        )
        self.assertEqual(
            daniel_response,
            {"status": "vpn_open", "dashboard_access": "blocked", "step": "Restart the VPN client"},
        )
        priya_trace.assert_any_call("dashboard_access_restored_via_workaround")
        priya_trace.assert_any_call("vpn_issue_still_open")
        self.assertEqual(
            daniel_trace.call_args_list,
            [
                call("vpn_correlation_site=Sunnyvale"),
                call("vpn_correlation_symptom=vpn_connection_failure"),
                call("vpn_correlation_distinct_employees=2"),
                call("br01_below_outage_threshold=3"),
            ],
        )
        route_outage.assert_not_called()
        submit_suspected_outage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
