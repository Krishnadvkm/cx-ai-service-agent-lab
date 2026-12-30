import io
import json
import unittest
from unittest.mock import patch

from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ModuleNotFoundError:
    AppTest = None

from vpn_intake import classify_with_openai, interpret_report


class VPNIntakeTests(unittest.TestCase):
    def test_openai_transport_uses_structured_output_without_tools(self):
        facts = {"vpn": "fails", "dashboard": "blocked", "restart": "unknown", "scope": "vpn_candidate"}
        response = {"status": "completed", "output": [{
            "type": "message",
            "content": [{"type": "output_text", "text": json.dumps(facts)}],
        }]}
        with patch.dict("os.environ", {"VPN_INTAKE_MODEL": "test-model", "OPENAI_API_KEY": "test-key"}):
            with patch("vpn_intake.urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as send:
                self.assertEqual(classify_with_openai("VPN won't connect and dashboard won't load"), facts)
        request = send.call_args.args[0]
        body = json.loads(request.data)
        self.assertNotIn("tools", body)
        self.assertFalse(body["store"])
        self.assertTrue(body["text"]["format"]["strict"])

    def test_routing_and_invalid_output(self):
        for facts, expected in (
            (("fails", "blocked", "unknown", "vpn_candidate"), "ready"),
            (("fails", "unknown", "unknown", "vpn_candidate"), "dashboard"),
            (("unknown", "blocked", "unknown", "vpn_candidate"), "vpn"),
            (("unknown", "blocked", "unknown", "other"), "vpn"),
            (("unknown", "unknown", "unknown", "unknown"), "both"),
            (("connected", "blocked", "unknown", "vpn_candidate"), "fallback"),
            (("fails", "blocked", "tried", "vpn_candidate"), "fallback"),
            (("unknown", "unknown", "unknown", "other"), "fallback"),
            (("create_ticket", "blocked", "unknown", "vpn_candidate"), "fallback"),
        ):
            with self.subTest(facts=facts):
                output = dict(zip(("vpn", "dashboard", "restart", "scope"), facts))
                self.assertEqual(interpret_report("synthetic", lambda _: output), expected)
        self.assertEqual(interpret_report("synthetic", lambda _: None), "fallback")
        self.assertEqual(interpret_report("synthetic", lambda _: {"consent": True}), "fallback")



@unittest.skipIf(AppTest is None, "Streamlit is required for UI tests")
class VPNIntakeUITests(unittest.TestCase):
    def start(self, identity="Available"):
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "vpn_self_service_ui.py").run()
        app.radio[1].set_value("LLM lab")
        next(r for r in app.radio if r.label == "Identity verification").set_value(identity)
        app.button[0].click().run()
        return app

    def test_single_clarification_allows_workflow_only_after_yes(self):
        for answer in ("Yes", "No", "Not sure"):
            with self.subTest(answer=answer):
                with patch("vpn_intake.interpret_report", return_value="vpn") as intake:
                    app = self.start()
                    app.chat_input[0].set_value("The dashboard won't open").run()
                    self.assertFalse(app.exception)
                    self.assertNotIn("rj01_evidence", app.session_state)
                    app.radio[-1].set_value(answer)
                    next(b for b in app.button if b.label == "Submit clarification").click().run()
                    self.assertFalse(app.exception)
                    self.assertFalse(any(b.label == "Submit clarification" for b in app.button))
                    self.assertEqual(app.session_state.rj01_service.calls, [])
                    if answer == "Yes":
                        self.assertEqual(app.session_state.rj01_evidence["status"], "awaiting_confirmation")
                    else:
                        self.assertNotIn("rj01_evidence", app.session_state)
                        self.assertIn('"knowledge_lookups": 0', app.json[0].value)
                    intake.assert_called_once_with("The dashboard won't open")

    def test_provider_failure_stops_before_workflow(self):
        for error in (TimeoutError(), ValueError("refusal")):
            with self.subTest(error=error), patch(
                "vpn_intake.interpret_report",
                side_effect=lambda report: interpret_report(report, self.failing_classifier(error)),
            ):
                app = self.start()
                app.chat_input[0].set_value("VPN and dashboard are offline").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.session_state.rj01_service.calls, [])
                self.assertIn('"knowledge_lookups": 0', app.json[0].value)
                self.assertIn('"handoff_count": 0', app.json[0].value)

    @staticmethod
    def failing_classifier(error):
        def classify(_):
            raise error
        return classify

    def test_unavailable_identity_skips_model(self):
        with patch("vpn_intake.interpret_report") as intake:
            app = self.start(identity="Unavailable")
            app.chat_input[0].set_value("VPN down").run()
            self.assertFalse(app.exception)
            intake.assert_not_called()
            evidence = app.session_state.rj01_evidence
            self.assertEqual(evidence["status"], "identity_verification_required")
            self.assertEqual(evidence["knowledge_lookups"], 0)
            self.assertEqual(app.session_state.rj01_service.calls, [])
