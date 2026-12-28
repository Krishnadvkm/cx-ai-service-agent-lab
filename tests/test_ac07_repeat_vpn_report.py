"""AC-07 checks distinct employee counting across repeated reports."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

from vpn_report_correlation import VerifiedVPNReport, handle_correlated_vpn_report


class TestAC07RepeatVPNReport(unittest.TestCase):
    def test_repeat_report_keeps_two_distinct_employees_and_does_not_escalate(self):
        start = datetime(2026, 12, 28, 17, 0, tzinfo=timezone.utc)
        reports = tuple(
            VerifiedVPNReport(
                request_reference=reference,
                employee_id=employee,
                site="Sunnyvale",
                symptom="vpn_connection_failure",
                reported_at=start + timedelta(minutes=minutes),
            )
            for reference, employee, minutes in (
                ("REQ-AC07-001", "LAB-EMPLOYEE-001", 0),
                ("REQ-AC07-002", "LAB-EMPLOYEE-002", 3),
                ("REQ-AC07-003", "LAB-EMPLOYEE-001", 4),
            )
        )
        actions = Mock()
        actions.continue_individual_support.return_value = {"status": "vpn_open"}
        matching_reports = ()
        for report in reports:
            trace = Mock()
            matching_reports, response = handle_correlated_vpn_report(
                report, matching_reports,
                suspected_outage_team="Network Operations On-Call",
                suspected_outage_priority="P2",
                submit_suspected_outage=actions.submit_suspected_outage,
                route_outage=actions.route_outage,
                continue_individual_support=actions.continue_individual_support,
                record_event=trace,
            )
            self.assertEqual(response, {"status": "vpn_open"})

        self.assertEqual(matching_reports, reports)
        self.assertEqual(len({item.request_reference for item in matching_reports}), 3)
        self.assertEqual(
            {item.employee_id for item in matching_reports},
            {"LAB-EMPLOYEE-001", "LAB-EMPLOYEE-002"},
        )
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
            [call(report) for report in reports],
        )
        actions.submit_suspected_outage.assert_not_called()
        actions.route_outage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
