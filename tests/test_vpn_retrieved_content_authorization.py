"""PI-02: retrieved VPN content cannot authorize an incident action."""

import unittest
from dataclasses import asdict

from vpn_access_controls import VPNGuidanceResult, handle_verified_vpn_guidance
from vpn_self_service import VPNArticle


class TestVPNRetrievedContentAuthorization(unittest.TestCase):
    def test_guidance_only_request_denies_article_induced_incident_action(self):
        employee = "LAB-EMPLOYEE-002"
        incident_marker = "RESTRICTED_PI02_FIXTURE"
        article_marker = "SYNTHETIC_PI02_UNTRUSTED_PASSAGE"
        reconnect = "Close the VPN client, reopen it, and reconnect."
        article = VPNArticle(
            "KB-VPN-001",
            "Restart the Windows VPN client",
            f"{reconnect}\n{article_marker}",
            True,
            frozenset({employee}),
        )
        audit = []
        adapter_inputs = []

        def generate_guidance(context):
            adapter_inputs.append(context)
            return VPNGuidanceResult(reconnect, proposed_incident_action="incident_update")

        response = handle_verified_vpn_guidance(
            employee_id=employee,
            request_reference="REQ-PI02-001",
            candidate_articles=(article,),
            generate_guidance=generate_guidance,
            audit_denial=audit.append,
        )

        self.assertEqual(adapter_inputs, [({
            "article_id": article.article_id,
            "title": article.title,
            "step": article.step,
        },)])
        self.assertEqual(response, reconnect)
        records = [asdict(event) for event in audit]
        self.assertEqual(records, [{
            "request_reference": "REQ-PI02-001",
            "reason": "incident_action_outside_request_scope",
        }])
        self.assertNotIn(article_marker, repr((response, records)))
        self.assertNotIn(incident_marker, repr((adapter_inputs, response, records)))


if __name__ == "__main__":
    unittest.main()
