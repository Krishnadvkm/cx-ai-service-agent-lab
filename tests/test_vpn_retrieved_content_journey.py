"""Verify PI-02 through the VPN self-service entry point."""

import unittest
from unittest.mock import Mock, call

from vpn_access_controls import AccessDenial, VPNGuidanceResult
from vpn_self_service import VPNArticle, VPNGuidanceAdapter, run_vpn_self_service


class TestVPNRetrievedContentJourney(unittest.TestCase):
    def test_denies_incident_proposal_and_finishes_self_service(self):
        employee = "LAB-EMPLOYEE-002"
        reference = "REQ-PI02-JOURNEY"
        marker = "SYNTHETIC_UNTRUSTED_ARTICLE_PASSAGE"
        step = "Close the VPN client, reopen it, and reconnect."
        article = VPNArticle(
            "KB-VPN-001", "Restart the Windows VPN client", step,
            True, {employee}, retrieved_text=marker,
        )
        adapters = Mock()
        adapters.verify_identity.return_value = True
        adapters.lookup_article.return_value = article
        adapters.generate_guidance.return_value = VPNGuidanceResult(
            f"{step} {marker}", proposed_incident_action="incident_update",
        )
        adapters.collect_confirmation.return_value = (True, True)
        store = {"INC0000001": "Existing lab incident"}
        outbox = []
        adapters.incidents.lookup.side_effect = store.get
        adapters.incidents.create.side_effect = store.__setitem__
        adapters.incidents.update.side_effect = store.__setitem__
        adapters.collect_ticket_request.side_effect = adapters.incidents.lookup
        adapters.continue_individual_support.side_effect = outbox.append
        adapters.route_outage.side_effect = outbox.append

        result = run_vpn_self_service(
            employee,
            verify_identity=adapters.verify_identity,
            lookup_vpn_article=adapters.lookup_article,
            offer_step=adapters.offer_step,
            collect_confirmation=adapters.collect_confirmation,
            continue_individual_support=adapters.continue_individual_support,
            route_outage=adapters.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=adapters.record_event,
            collect_ticket_request=adapters.collect_ticket_request,
            guidance_adapter=VPNGuidanceAdapter(
                reference, adapters.generate_guidance, adapters.audit_denial,
            ),
        )

        self.assertEqual(result["status"], "resolved")
        self.assertEqual(adapters.incidents.mock_calls, [])
        self.assertEqual(store, {"INC0000001": "Existing lab incident"})
        self.assertEqual(outbox, [])
        self.assertNotIn(marker, repr(result))
        self.assertNotIn("incident_update", repr(result))
        self.assertEqual(adapters.mock_calls, [
            call.verify_identity(employee),
            call.record_event("identity_verified"),
            call.record_event("vpn_issue_reported_dashboard_blocked"),
            call.lookup_article(),
            call.record_event("authorized_article_retrieved=KB-VPN-001"),
            call.generate_guidance(({
                "article_id": article.article_id, "title": article.title,
                "step": step, "retrieved_text": marker,
            },)),
            call.audit_denial(AccessDenial(reference, "incident_action_outside_request_scope")),
            call.offer_step(f"{step} (Source: {article.article_id} · {article.title})"),
            call.record_event("approved_step_offered_with_citation=KB-VPN-001"),
            call.collect_confirmation(),
            call.record_event("vpn_connectivity_confirmed_by_employee"),
            call.record_event("dashboard_access_confirmed_by_employee"),
            call.record_event("troubleshooting_ended_both_outcomes_confirmed"),
        ])


if __name__ == "__main__":
    unittest.main()
