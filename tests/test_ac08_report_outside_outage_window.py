"""AC-08 checks the first instant outside the lab's five-minute scenario."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

from vpn_report_correlation import VerifiedVPNReport, handle_correlated_vpn_report


class TestAC08ReportOutsideOutageWindow(unittest.TestCase):
    def test_at_five_minutes_and_one_second_first_report_ages_out(self):
        # 17:00 UTC is 9:00 a.m. in Sunnyvale on this fixture date.
        start = datetime(2026, 12, 28, 17, 0, tzinfo=timezone.utc)
        priya, daniel, maya = (
            VerifiedVPNReport(
                request_reference=reference,
                employee_id=employee,
                site="Sunnyvale",
                symptom="vpn_connection_failure",
                reported_at=start + timedelta(seconds=seconds),
            )
            for reference, employee, seconds in (
                ("REQ-AC08-001", "LAB-PRIYA", 0),
                ("REQ-AC08-002", "LAB-DANIEL", 180),
                ("REQ-AC08-003", "LAB-MAYA", 301),
            )
        )
        actions = Mock()
        actions.continue_individual_support.return_value = {"status": "vpn_open"}
        history = []

        for report in (priya, daniel, maya):
            trace = Mock()
            matching_reports, response = handle_correlated_vpn_report(
                report, history,
                suspected_outage_team="Network Operations On-Call",
                suspected_outage_priority="P2",
                submit_suspected_outage=actions.submit_suspected_outage,
                route_outage=actions.route_outage,
                continue_individual_support=actions.continue_individual_support,
                record_event=trace,
            )
            history.append(report)
            self.assertEqual(response, {"status": "vpn_open"})

        self.assertEqual(history, [priya, daniel, maya])
        self.assertEqual(matching_reports, (daniel, maya))
        self.assertEqual(
            trace.call_args_list,
            [
                call("vpn_correlation_site=Sunnyvale"),
                call("vpn_correlation_symptom=vpn_connection_failure"),
                call("vpn_correlation_distinct_employees=2"),
                call("br01_below_outage_threshold=3"),
            ],
        )
        self.assertEqual(
            actions.continue_individual_support.call_args_list,
            [call(priya), call(daniel), call(maya)],
        )
        actions.submit_suspected_outage.assert_not_called()
        actions.route_outage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
