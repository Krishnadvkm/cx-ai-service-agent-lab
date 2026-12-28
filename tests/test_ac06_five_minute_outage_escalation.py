"""AC-06 checks the third distinct report at the inclusive five-minute boundary."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

from vpn_report_correlation import (
    SuspectedVPNOutage,
    VerifiedVPNReport,
    handle_correlated_vpn_report,
)


class TestAC06FiveMinuteOutageEscalation(unittest.TestCase):
    def test_third_distinct_report_at_five_minutes_routes_one_suspected_outage(self):
        start = datetime(2026, 12, 28, 17, 0, tzinfo=timezone.utc)
        reports = tuple(
            VerifiedVPNReport(
                reference, employee, "Sunnyvale", "vpn_connection_failure",
                start + timedelta(minutes=minutes),
                dashboard_restored_via_workaround=minutes == 0,
            )
            for reference, employee, minutes in (
                ("REQ-AC06-001", "LAB-PRIYA", 0),
                ("REQ-AC06-002", "LAB-DANIEL", 3),
                ("REQ-AC06-003", "LAB-MAYA", 5),
            )
        )
        actions = Mock()
        actions.continue_individual_support.return_value = {"status": "vpn_open"}
        actions.submit_suspected_outage.return_value = {"status": "routing_requested"}

        matching_reports = ()
        responses = []
        for report in reports:
            matching_reports, response = handle_correlated_vpn_report(
                report, matching_reports,
                suspected_outage_team="Network Operations On-Call",
                suspected_outage_priority="P2",
                submit_suspected_outage=actions.submit_suspected_outage,
                route_outage=actions.route_outage,
                continue_individual_support=actions.continue_individual_support,
                record_event=actions.record_event,
            )
            responses.append(response)

        self.assertEqual(matching_reports, reports)
        self.assertEqual(responses, [
            {"status": "vpn_open"}, {"status": "vpn_open"}, {"status": "routing_requested"},
        ])
        self.assertEqual(
            actions.continue_individual_support.call_args_list,
            [call(reports[0]), call(reports[1])],
        )
        actions.route_outage.assert_not_called()
        expected = SuspectedVPNOutage(
            site="Sunnyvale",
            symptom="vpn_connection_failure",
            priority="P2",
            on_call_team="Network Operations On-Call",
            report_references=("REQ-AC06-001", "REQ-AC06-002", "REQ-AC06-003"),
        )
        actions.submit_suspected_outage.assert_called_once_with(expected)
        actions.record_event.assert_any_call("vpn_correlation_distinct_employees=3")
        self.assertEqual(
            actions.mock_calls[-7:],
            [
                call.record_event("vpn_correlation_window_start_inclusive=2026-12-28T17:00:00+00:00"),
                call.record_event("vpn_correlation_window_end_inclusive=2026-12-28T17:05:00+00:00"),
                call.record_event("br01_outage_threshold=3"),
                call.record_event("reason=suspected_outage_threshold_met"),
                call.record_event("suspected_outage_priority=P2"),
                call.record_event("suspected_outage_on_call_team=Network Operations On-Call"),
                call.submit_suspected_outage(expected),
            ],
        )


if __name__ == "__main__":
    unittest.main()
