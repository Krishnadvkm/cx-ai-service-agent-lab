"""AC-03 verifies intake urgency and partial restoration through a workaround."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, run_vpn_self_service


class TestAC03VPNWorkaroundRestoration(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.actions.verify_identity.return_value = True
        self.actions.collect_confirmation.return_value = (False, True)
        self.actions.collect_ticket_request.return_value = None
        self.actions.continue_individual_support.return_value = {"status": "continue"}
        self.workaround = VPNArticle(
            article_id="KB-VPN-PORTAL-001",
            title="Approved browser-based access portal",
            step="Open the dashboard through the approved browser-based access portal.",
            approved=True,
            authorized_employees=frozenset({"LAB-EMPLOYEE-001"}),
        )

    def run_journey(self, workaround):
        return run_vpn_self_service(
            "LAB-EMPLOYEE-001",
            verify_identity=self.actions.verify_identity,
            lookup_vpn_article=self.actions.lookup_vpn_article,
            offer_step=self.actions.offer_step,
            collect_confirmation=self.actions.collect_confirmation,
            continue_individual_support=self.actions.continue_individual_support,
            route_outage=self.actions.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=self.actions.record_event,
            collect_ticket_request=self.actions.collect_ticket_request,
            meeting_minutes_remaining=30,
            workaround_article=workaround,
        )

    def test_records_deadline_then_confirmed_dashboard_restoration_with_vpn_open(self):
        response = self.run_journey(self.workaround)

        self.assertEqual(
            self.actions.mock_calls,
            [
                call.verify_identity("LAB-EMPLOYEE-001"),
                call.record_event("identity_verified"),
                call.record_event("vpn_issue_reported_dashboard_blocked"),
                call.record_event("meeting_minutes_remaining=30"),
                call.record_event("authorized_article_retrieved=KB-VPN-PORTAL-001"),
                call.offer_step(
                    "Open the dashboard through the approved browser-based access portal. "
                    "(Source: KB-VPN-PORTAL-001 · Approved browser-based access portal)"
                ),
                call.record_event("approved_step_offered_with_citation=KB-VPN-PORTAL-001"),
                call.collect_confirmation(),
                call.record_event("dashboard_access_restored_via_workaround"),
                call.record_event("vpn_issue_still_open"),
                call.collect_ticket_request(),
            ],
        )
        self.assertEqual(
            response,
            {
                "status": "workaround_restored_vpn_open",
                "dashboard_access": "restored_via_workaround",
                "vpn_issue": "open",
                "message": (
                    "You can access the dashboard through the approved workaround for "
                    "your meeting. Your VPN issue is still open, and we can follow up on it."
                ),
            },
        )

    def test_unconfirmed_dashboard_access_does_not_record_restoration(self):
        self.actions.collect_confirmation.return_value = (False, False)

        self.assertEqual(self.run_journey(self.workaround), {"status": "continue"})
        self.assertNotIn(
            call.record_event("dashboard_access_restored_via_workaround"),
            self.actions.mock_calls,
        )

    def test_unapproved_workaround_is_not_offered(self):
        self.assertEqual(
            self.run_journey(replace(self.workaround, approved=False)),
            {"status": "continue"},
        )
        self.actions.offer_step.assert_not_called()
        self.actions.collect_confirmation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
