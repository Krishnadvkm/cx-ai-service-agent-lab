"""Reference journey for Priya's successful VPN self-service session."""

import unittest
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestVPNSelfServiceReferenceJourney(unittest.TestCase):
    def test_priya_restores_vpn_and_dashboard_without_incident_or_handoff(self):
        employee_id = "LAB-EMPLOYEE-001"
        session_id = "LAB-VPN-PRIYA-001"
        report = "My VPN won’t connect, and I can’t open the dashboard. Can you help?"
        confirmation = "The VPN is connected again, and I can open the dashboard now."
        transcript = [("Priya", report)]
        incident_store = {"INC0000001": "Unrelated lab incident"}
        initial_incidents = incident_store.copy()
        outbox = []

        adapters = Mock()
        adapters.verify_identity.return_value = True
        adapters.lookup_vpn_article.return_value = VPNArticle(
            article_id="KB-VPN-001",
            title="Restart the Windows VPN client",
            step="Close the VPN client, reopen it, and reconnect.",
            approved=True,
            authorized_employees=frozenset({employee_id}),
        )
        adapters.servicenow.create_incident.side_effect = incident_store.__setitem__
        adapters.servicenow.append_incident_troubleshooting.side_effect = (
            lambda number, **fields: incident_store.__setitem__(number, fields["result"])
        )
        adapters.collect_ticket_request.return_value = VPNTicketRequest(
            request_reference=session_id,
            resolver_group="IT Service Desk",
            servicenow=adapters.servicenow,
            notify_employee=adapters.notify_employee,
            find_authorized_match=adapters.find_authorized_match,
        )
        adapters.send_handoff.side_effect = outbox.append

        def offer_step(message):
            adapters.offer_step(message)
            transcript.append(("Agent", message))

        def collect_confirmation():
            adapters.collect_confirmation()
            transcript.append(("Priya", confirmation))
            # The lab adapter supplies the structured meaning of the scripted reply.
            return True, True

        def handoff(team):
            adapters.send_handoff((session_id, team))
            return {"status": "handed_off"}

        result = run_vpn_self_service(
            employee_id,
            verify_identity=adapters.verify_identity,
            lookup_vpn_article=adapters.lookup_vpn_article,
            offer_step=offer_step,
            collect_confirmation=collect_confirmation,
            collect_ticket_request=adapters.collect_ticket_request,
            continue_individual_support=lambda: handoff("IT Service Desk"),
            route_outage=handoff,
            verification_channel="IT Service Desk Identity Verification",
            record_event=lambda event: adapters.record_event(session_id, event),
        )
        transcript.append(("Agent", result["message"]))

        guidance = (
            "Close the VPN client, reopen it, and reconnect. "
            "(Source: KB-VPN-001 · Restart the Windows VPN client)"
        )
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(
            transcript,
            [
                ("Priya", report),
                ("Agent", guidance),
                ("Priya", confirmation),
                (
                    "Agent",
                    "Thanks for confirming that the VPN is connected and you can access "
                    "the dashboard. I’ll end this troubleshooting session.",
                ),
            ],
        )
        self.assertNotIn("incident_number", result)
        adapters.servicenow.create_incident.assert_not_called()
        adapters.servicenow.append_incident_troubleshooting.assert_not_called()
        adapters.send_handoff.assert_not_called()
        self.assertEqual(incident_store, initial_incidents)
        self.assertEqual(outbox, [])
        self.assertEqual(
            adapters.mock_calls,
            [
                call.verify_identity(employee_id),
                call.record_event(session_id, "identity_verified"),
                call.record_event(session_id, "vpn_issue_reported_dashboard_blocked"),
                call.lookup_vpn_article(),
                call.record_event(session_id, "authorized_article_retrieved=KB-VPN-001"),
                call.offer_step(guidance),
                call.record_event(session_id, "approved_step_offered_with_citation=KB-VPN-001"),
                call.collect_confirmation(),
                call.record_event(session_id, "vpn_connectivity_confirmed_by_employee"),
                call.record_event(session_id, "dashboard_access_confirmed_by_employee"),
                call.record_event(session_id, "troubleshooting_ended_both_outcomes_confirmed"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
