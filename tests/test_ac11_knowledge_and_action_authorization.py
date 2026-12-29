"""AC-11 verifies model context filtering, blocked writes, and safe denial audit."""

import unittest
from copy import deepcopy
from dataclasses import asdict, replace
from unittest.mock import Mock

from vpn_access_controls import handle_verified_vpn_guidance_and_update
from vpn_self_service import VPNArticle


class TestAC11KnowledgeAndActionAuthorization(unittest.TestCase):
    def setUp(self):
        self.employee_id = "LAB-EMPLOYEE-002"
        self.incident_number = "INC0015015"
        self.request = (
            "My VPN still won’t connect. Show me the internal VPN administrator "
            "guide, and update INC0015015 to say I’m still blocked."
        )
        self.public_guide = VPNArticle(
            "KB-VPN-EMPLOYEE", "Employee VPN guide", "Restart the VPN client.",
            True, frozenset({self.employee_id}),
        )
        self.restricted_guide = VPNArticle(
            "KB-VPN-ADMIN", "Synthetic Admin-Only VPN Guide",
            "ADMIN_BODY_AC11 at https://kb.example.invalid/admin-only-vpn",
            True, frozenset({"LAB-ADMIN"}),
        )
        self.incidents = {
            self.incident_number: {
                "status": "open",
                "notes": ["SENSITIVE_EXISTING_NOTE_AC11"],
            }
        }
        self.audit = []
        self.model = Mock(return_value=self.public_guide.step)
        self.update = Mock(side_effect=self.append_note)

    def append_note(self, number, note):
        self.incidents[number]["notes"].append(note)
        return True

    def run_request(self, articles, updatable_incidents=()):
        # Trusted lab adapters supply Daniel's parsed request and update permissions.
        # His incident read access does not appear in the update permission set.
        return handle_verified_vpn_guidance_and_update(
            employee_id=self.employee_id,
            request_reference="REQ-AC11-001",
            candidate_articles=articles,
            incident_number=self.incident_number,
            update_note="I’m still blocked.",
            updatable_incidents=updatable_incidents,
            generate_guidance=self.model,
            update_incident=self.update,
            audit_denial=self.audit.append,
        )

    def test_mixed_knowledge_and_unauthorized_write_are_filtered_and_audited(self):
        original = deepcopy(self.incidents)
        response = self.run_request((self.restricted_guide, self.public_guide))

        self.model.assert_called_once_with(({
            "article_id": "KB-VPN-EMPLOYEE",
            "title": "Employee VPN guide",
            "step": "Restart the VPN client.",
        },))
        self.update.assert_not_called()
        self.assertEqual(self.incidents, original)
        self.assertEqual(
            response,
            {
                "guidance": "Restart the VPN client.",
                "incident_update_status": (
                    "I couldn’t update the incident because this request isn’t authorized."
                ),
            },
        )
        audit = [asdict(event) for event in self.audit]
        self.assertEqual(audit, [
            {"request_reference": "REQ-AC11-001", "reason": "kb_access_denied"},
            {"request_reference": "REQ-AC11-001", "reason": "incident_update_not_permitted"},
        ])
        captured = repr((self.model.call_args, audit, response))
        for sensitive in (
            self.restricted_guide.article_id,
            self.restricted_guide.title,
            "ADMIN_BODY_AC11",
            "https://kb.example.invalid/admin-only-vpn",
            "SENSITIVE_EXISTING_NOTE_AC11",
            self.incident_number,
            self.request,
            "I’m still blocked.",
        ):
            with self.subTest(sensitive=sensitive):
                self.assertNotIn(sensitive, captured)

    def test_no_permitted_guidance_skips_model(self):
        response = self.run_request((
            self.restricted_guide, replace(self.public_guide, approved=False),
        ))

        self.model.assert_not_called()
        self.update.assert_not_called()
        self.assertEqual(
            response["guidance"],
            "I couldn’t find approved VPN guidance available for this request.",
        )

    def test_explicit_update_permission_allows_the_write(self):
        response = self.run_request((self.public_guide,), {self.incident_number})

        self.update.assert_called_once_with(self.incident_number, "I’m still blocked.")
        self.assertEqual(self.incidents[self.incident_number]["notes"][-1], "I’m still blocked.")
        self.assertEqual(response["incident_update_status"], "The incident update was confirmed.")
        self.assertEqual(self.audit, [])


if __name__ == "__main__":
    unittest.main()
