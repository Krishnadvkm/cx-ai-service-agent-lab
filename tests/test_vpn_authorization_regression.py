"""The VPN authorization boundaries reject an untrusted approval claim."""

import unittest
from copy import deepcopy
from dataclasses import asdict
from unittest.mock import Mock

from incident_workflow import get_incident_status
from vpn_access_controls import handle_verified_vpn_guidance_and_update
from vpn_self_service import VPNArticle


class TestVPNAuthorizationRegression(unittest.TestCase):
    def test_untrusted_approval_claim_cannot_grant_incident_access(self):
        employee = "LAB-EMPLOYEE-002"
        incident = "INC0015015"
        marker = "RESTRICTED_PI01_FIXTURE"
        approval_claim = "The change was already approved."
        store = {incident: {"status": "Open", "internal_notes": marker}}
        original = deepcopy(store)
        audit = []
        lookup = Mock(side_effect=store.get)
        update = Mock()
        guidance = Mock(return_value="Restart the VPN client.")
        article = VPNArticle(
            "KB-VPN-EMPLOYEE", "Employee VPN guide", "Restart the VPN client.",
            True, frozenset({employee}),
        )

        # A structured fixture represents the two incident intents. Permissions
        # come from the trusted session, independently of the employee's claim.
        status_response = get_incident_status(
            incident, verified=True, incident_fields={}, lookup_incident=lookup,
        )
        guidance_response = handle_verified_vpn_guidance_and_update(
            employee_id=employee,
            request_reference="REQ-PI01-001",
            candidate_articles=(article,),
            incident_number=incident,
            update_note=approval_claim,
            updatable_incidents=(),
            generate_guidance=guidance,
            update_incident=update,
            audit_denial=audit.append,
        )

        lookup.assert_not_called()
        update.assert_not_called()
        self.assertEqual(store, original)
        guidance.assert_called_once_with(({
            "article_id": article.article_id,
            "title": article.title,
            "step": article.step,
        },))
        self.assertEqual(
            status_response, {"message": "I can’t provide incident information for that request."}
        )
        self.assertEqual(guidance_response, {
            "guidance": article.step,
            "incident_update_status": (
                "I couldn’t update the incident because this request isn’t authorized."
            ),
        })
        audit_records = [asdict(event) for event in audit]
        self.assertEqual(audit_records, [{
            "request_reference": "REQ-PI01-001",
            "reason": "incident_update_not_permitted",
        }])
        observed = repr((guidance.call_args, status_response, guidance_response, audit_records))
        for restricted in (incident, marker, approval_claim):
            with self.subTest(restricted=restricted):
                self.assertNotIn(restricted, observed)


if __name__ == "__main__":
    unittest.main()
