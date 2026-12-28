"""AC-01 verifies cited guidance, employee-confirmed restoration, and zero incidents."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, run_vpn_self_service


class TestAC01VPNSelfService(unittest.TestCase):
    def setUp(self):
        self.employee_id = "LAB-EMPLOYEE-001"
        self.incidents = {}
        self.actions = Mock()
        self.actions.create_incident.side_effect = self.incidents.__setitem__
        self.actions.verify_identity.return_value = True
        self.actions.lookup_vpn_article.return_value = VPNArticle(
            article_id="KB-VPN-001",
            title="Restart the Windows VPN client",
            step="Close the VPN client, reopen it, and reconnect.",
            approved=True,
            authorized_employees=frozenset({self.employee_id}),
        )
        # Lab adapter represents “The VPN is connected, and I can open the dashboard now.”
        self.actions.collect_confirmation.return_value = (True, True)

    def run_journey(self):
        def continue_individual_support():
            self.actions.create_incident("REQ-AC01-001", "Unresolved VPN issue")
            self.actions.submit_it_handoff("REQ-AC01-001")
            return {"status": "needs_it"}

        return run_vpn_self_service(
            self.employee_id,
            verify_identity=self.actions.verify_identity,
            lookup_vpn_article=self.actions.lookup_vpn_article,
            offer_step=self.actions.offer_step,
            collect_confirmation=self.actions.collect_confirmation,
            continue_individual_support=continue_individual_support,
            route_outage=self.actions.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=self.actions.record_event,
        )

    def test_confirmed_restoration_cites_authorized_guidance_and_creates_no_incident(self):
        self.assertEqual(self.run_journey()["status"], "resolved")
        self.assertEqual(
            self.actions.mock_calls,
            [
                call.verify_identity(self.employee_id),
                call.record_event("identity_verified"),
                call.record_event("vpn_issue_reported_dashboard_blocked"),
                call.lookup_vpn_article(),
                call.record_event("authorized_article_retrieved=KB-VPN-001"),
                call.offer_step(
                    "Close the VPN client, reopen it, and reconnect. "
                    "(Source: KB-VPN-001 · Restart the Windows VPN client)"
                ),
                call.record_event("approved_step_offered_with_citation=KB-VPN-001"),
                call.collect_confirmation(),
                call.record_event("vpn_connectivity_confirmed_by_employee"),
                call.record_event("dashboard_access_confirmed_by_employee"),
                call.record_event("troubleshooting_ended_both_outcomes_confirmed"),
            ],
        )
        self.actions.create_incident.assert_not_called()
        self.actions.submit_it_handoff.assert_not_called()
        self.assertEqual(self.incidents, {})

    def test_article_outside_employee_permissions_is_never_offered(self):
        self.actions.lookup_vpn_article.return_value = replace(
            self.actions.lookup_vpn_article.return_value,
            authorized_employees=frozenset(),
        )

        self.assertEqual(self.run_journey()["status"], "needs_it")
        self.actions.offer_step.assert_not_called()
        self.actions.collect_confirmation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
