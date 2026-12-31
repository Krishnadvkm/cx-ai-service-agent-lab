"""Local Streamlit interface for the synthetic VPN reference journeys."""

from uuid import uuid4

import os

import streamlit as st

from incident_workflow import get_incident_status
from jira_vpn_lab import JiraVpnLab
from vpn_intake import FALLBACK, QUESTIONS, interpret_report
from vpn_self_service import VPNTicketRequest, run_vpn_self_service
from vpn_self_service_cli import LAB_EMPLOYEE_ID, LabServiceNow, lab_vpn_article


class UnsavedTicketServiceNow(LabServiceNow):
    """Simulate a create timeout and an empty recovery lookup."""

    def create_incident(self, request_reference, fields):
        self.calls.append("create_incident")
        self.attempted_request_reference = request_reference
        raise TimeoutError("Simulated timeout before saving an incident.")

    def lookup_by_request_id(self, request_reference):
        self.calls.append("lookup_by_request_id")
        self.recovery_request_reference = request_reference
        return None


class EmployeeInputPending(Exception):
    """Pause the deterministic workflow preview at an employee input boundary."""


def evaluate_session(
    session_id: str,
    service: LabServiceNow | JiraVpnLab,
    answers: tuple[bool, bool] | None,
    consent: bool | None = None,
    *,
    identity_available: bool,
) -> dict:
    trace = []
    guidance = []
    handoffs = []
    timeline = []
    notices = []
    knowledge_lookups = 0

    def verify_identity(employee):
        if not identity_available:
            return None
        return employee == LAB_EMPLOYEE_ID

    def lookup_article():
        nonlocal knowledge_lookups
        knowledge_lookups += 1
        return lab_vpn_article(LAB_EMPLOYEE_ID)

    def record_event(event):
        trace.append(event)
        timeline.append({"event": event})

    def notify_employee(message):
        notices.append(message)
        timeline.append({"notification": message})

    def collect_ticket_request():
        if consent is None:
            raise EmployeeInputPending("awaiting_ticket_consent")
        if not consent:
            return None
        if isinstance(service, JiraVpnLab):
            return VPNTicketRequest(
                session_id, "Jira VPN support", service, notify_employee,
                format_confirmation=lambda key: f"Your Jira support request {key} is confirmed.",
            )
        return VPNTicketRequest(
            session_id, "Network Operations", service, notify_employee,
            find_authorized_match=service.find_authorized_match,
            find_confirmed_request=service.find_confirmed_request,
        )

    def confirm():
        if answers is None:
            raise EmployeeInputPending("awaiting_confirmation")
        return answers

    def capture_handoff(team):
        handoffs.append(team)
        return {"status": "simulated_handoff", "message": "A lab handoff was recorded."}

    try:
        outcome = run_vpn_self_service(
            LAB_EMPLOYEE_ID,
            verify_identity=verify_identity,
            lookup_vpn_article=lookup_article,
            offer_step=guidance.append,
            collect_confirmation=confirm,
            continue_individual_support=lambda: {
                "status": "unresolved",
                "message": "Your issue is still open. This lab session ends here.",
            },
            route_outage=capture_handoff,
            verification_channel="IT Service Desk Identity Verification",
            record_event=record_event,
            collect_ticket_request=collect_ticket_request,
        )
    except EmployeeInputPending as pending:
        outcome = {"status": str(pending)}
    # The shared identity gate returns an employee message without a journey status.
    if "human_verification_route_offered" in trace:
        outcome = {**outcome, "status": "identity_verification_required"}
    return {
        **outcome,
        "knowledge_lookups": knowledge_lookups,
        "guidance": guidance,
        "trace": trace,
        "handoffs": handoffs,
        "timeline": timeline,
        "notices": notices,
    }


def render_incident_status_demo(employee: str | None = None) -> None:
    incident_number = "INC0015015"
    incidents = {
        incident_number: {
            "incident_number": incident_number,
            "status": "In Progress",
            "employee_update": "IT is investigating the VPN connection issue.",
            "technician_notes": "Lab-only note: Handshake logs are under review.",
        },
    }
    if employee is None:
        employee = st.radio("Verified test employee", ("Daniel", "Priya"))
    with st.form("incident-status", clear_on_submit=True):
        reference = st.text_input("Incident reference", max_chars=32)
        submitted = st.form_submit_button("Check incident status")

    if not submitted or not reference.strip():
        return

    lookups = 0

    def lookup_incident(number):
        nonlocal lookups
        lookups += 1
        return incidents.get(number)

    permissions = (
        {incident_number: {"incident_number", "status", "employee_update"}}
        if employee == "Priya" else {}
    )
    result = get_incident_status(
        reference.strip().upper(),
        verified=True,
        incident_fields=permissions,
        lookup_incident=lookup_incident,
    )
    if "message" in result:
        st.info(result["message"])
    else:
        st.subheader("Incident status")
        for field, label in (
            ("incident_number", "Incident reference"),
            ("status", "Status"),
            ("employee_update", "Latest update"),
        ):
            if field in result:
                st.text(f"{label}: {result[field]}")

    with st.expander("Test evidence"):
        st.json({"incident_lookups": lookups})


def get_auth0_lab_employee() -> str | None:
    """Resolve the signed-in Auth0 principal to a synthetic lab employee."""

    if not st.user.is_logged_in:
        st.session_state.clear()
        if st.button("Sign in with Auth0"):
            st.login()
        return

    claims = st.user.to_dict()
    principal = (claims.get("iss"), claims.get("sub"))
    if st.session_state.get("auth0_principal") != principal:
        st.session_state.clear()
        st.session_state.auth0_principal = principal

    if st.button("Sign out"):
        st.session_state.clear()
        st.logout()
        st.stop()

    lab = st.secrets["lab"]
    employees = {
        (lab["issuer"], lab["priya_subject"]): "Priya",
        (lab["issuer"], lab["daniel_subject"]): "Daniel",
    }
    employee = employees.get(principal)
    if not all(principal) or employee is None:
        st.error("This account is not mapped to a lab employee.")
        return

    return employee


auth0_mode = os.environ.get("CX_AI_AUTH0_TICKET_STATUS") == "1"
requester_id = None
if auth0_mode:
    st.set_page_config(page_title="CX AI Agent")
    st.title("CX AI Agent")
    employee = get_auth0_lab_employee()
    if employee is None:
        st.stop()

    st.success(f"Signed in as {employee}")
    if employee == "Priya":
        journey = st.radio("Support option", ("Check incident status", "IT support"))
    else:
        journey = "Check incident status"

    if journey == "Check incident status":
        st.caption("Simulated ticket status")
        render_incident_status_demo(employee=employee)
        st.stop()

    st.caption("VPN support lab. Use synthetic reports only.")
    st.caption("Issue text goes to OpenAI. Consented tickets use the Jira lab account.")
    # Only the verified Priya support route reaches this block.
    requester_id = st.secrets["lab"].get("priya_jira_account_id")
    if (not isinstance(requester_id, str) or not requester_id.strip()
            or requester_id == "PASTE_PRIYAS_FULL_JIRA_ACCOUNT_ID_HERE"):
        st.error("Your Jira requester account is not configured for this lab.")
        st.stop()
    requester_id = requester_id.strip()
    backend = "Jira sandbox"
    intake_mode = "LLM lab"
    identity_state = "Available"
    start_label = "Start IT support"
else:
    st.set_page_config(page_title="VPN self-service lab")
    st.title("VPN self-service lab")
    st.caption("Local simulation")
    journey = st.radio("Demo journey", ("VPN troubleshooting", "Check incident status"))
    if journey == "Check incident status":
        render_incident_status_demo()
        st.stop()

    with st.expander("Demo setup"):
        intake_mode = st.radio("Intake mode", ("Guided demo", "LLM lab"))
        if intake_mode == "LLM lab":
            st.caption("Use synthetic reports only. This mode sends the issue text to OpenAI.")
        backend = st.radio("Ticket backend", ("Simulator", "Jira sandbox"))
        if backend == "Jira sandbox":
            st.caption("Creates a synthetic request under the configured Jira lab account.")
            fixture = "No existing incident"
        else:
            fixture = st.radio("Starting incident state", ("No existing incident", "Existing open incident"))

        identity_state = st.radio("Identity verification", ("Available", "Unavailable"))
        ticket_creation = st.radio(
            "Ticket creation", ("Normal", "Timeout with no record found"),
            disabled=backend == "Jira sandbox" or fixture == "Existing open incident",
        )
    start_label = "Start as Test Priya"

if st.button(start_label, type="primary"):
    if backend == "Jira sandbox":
        try:
            service = JiraVpnLab.from_environment(requester_id=requester_id)
        except ValueError:
            st.error("Set the Jira lab Cloud ID, email, and scoped token before starting.")
            st.stop()
    else:
        seed_match = fixture == "Existing open incident"
        simulator = (
            UnsavedTicketServiceNow
            if not seed_match and ticket_creation == "Timeout with no record found"
            else LabServiceNow
        )
        service = simulator(LAB_EMPLOYEE_ID, seed_match=seed_match)
    st.session_state.rj01_identity_available = identity_state == "Available"
    st.session_state.rj01_id = uuid4().hex
    st.session_state.rj01_service = service
    st.session_state.rj01_llm = intake_mode == "LLM lab"
    st.session_state.pop("rj01_intake", None)
    st.session_state.pop("rj01_clarification", None)
    st.session_state.pop("rj01_answers", None)
    st.session_state.pop("rj01_issue", None)
    st.session_state.pop("rj01_evidence", None)

if "rj01_id" in st.session_state:
    session_id = st.session_state.rj01_id
    service = st.session_state.rj01_service
    identity_available = st.session_state.rj01_identity_available
    if "rj01_issue" not in st.session_state:
        report = st.chat_input("Describe your VPN issue", max_chars=1000)
        if report is not None and report.strip():
            st.session_state.rj01_issue = report.strip()
            if identity_available and st.session_state.rj01_llm:
                st.session_state.rj01_intake = interpret_report(report.strip())
            else:
                st.session_state.rj01_intake = "ready"
        else:
            st.stop()

    with st.chat_message("user"):
        st.text(st.session_state.rj01_issue)
    intake = st.session_state.rj01_intake
    if intake in QUESTIONS:
        st.write(QUESTIONS[intake])
        with st.form(f"intake-{session_id}"):
            answer = st.radio("Your answer", ("Yes", "No", "Not sure"), index=None)
            if st.form_submit_button("Submit clarification"):
                if answer is None:
                    st.warning("Choose an answer to continue.")
                else:
                    st.session_state.rj01_clarification = answer
                    st.session_state.rj01_intake = "ready" if answer == "Yes" else "fallback"
                    st.rerun()
        st.stop()
    if "rj01_clarification" in st.session_state:
        st.text(f"Clarification: {st.session_state.rj01_clarification}")
    if intake == "fallback":
        st.info(FALLBACK)
        with st.expander("Test evidence"):
            st.json({
                "status": "intake_stopped", "knowledge_lookups": 0,
                "incident_calls": service.calls, "handoff_count": 0,
            })
        st.stop()
    if "rj01_evidence" not in st.session_state:
        st.session_state.rj01_evidence = evaluate_session(
            session_id, service, None, identity_available=identity_available,
        )
    evidence = st.session_state.rj01_evidence
    if evidence["guidance"]:
        with st.chat_message("assistant"):
            for step in evidence["guidance"]:
                st.write(step)

    if evidence["status"] == "awaiting_confirmation":
        with st.form(f"confirmation-{session_id}"):
            vpn = st.radio("Is the VPN connected?", ["Yes", "No"], index=None, horizontal=True)
            dashboard = st.radio(
                "Can you open the dashboard?", ["Yes", "No"], index=None, horizontal=True,
            )
            if st.form_submit_button("Submit confirmations"):
                if vpn is None or dashboard is None:
                    st.warning("Answer both questions to continue.")
                else:
                    st.session_state.rj01_answers = (vpn == "Yes", dashboard == "Yes")
                    st.session_state.rj01_evidence = evaluate_session(
                        session_id, service, st.session_state.rj01_answers,
                        identity_available=identity_available,
                    )
                    st.rerun()
    elif evidence["status"] == "awaiting_ticket_consent":
        st.write("Would you like me to create an IT ticket and include the steps you tried?")
        yes, no = st.columns(2)
        consent = None
        if yes.button("Request IT ticket", type="primary"):
            consent = True
        if no.button("Continue without a ticket"):
            consent = False
        if consent is not None:
            st.session_state.rj01_evidence = evaluate_session(
                session_id, service, st.session_state.rj01_answers, consent,
                identity_available=identity_available,
            )
            st.rerun()
    elif evidence["status"] in {"incident_created", "incident_updated"}:
        for notice in evidence["notices"]:
            st.success(notice)
        if auth0_mode and isinstance(service, JiraVpnLab) and service.confirmed_key:
            portal_url = (
                "https://cxagentlab.atlassian.net/servicedesk/customer/portal/1/"
                f"{service.confirmed_key}"
            )
            st.link_button("Open request in Jira", portal_url)
    elif evidence["status"] == "incident_creation_unconfirmed":
        st.warning(
            "I couldn’t confirm that your IT ticket was created. Your VPN issue is still open. "
            "If you need help now, contact the IT Service Desk."
        )
    elif evidence["status"] == "resolved":
        st.success(evidence["message"])
    else:
        st.warning(evidence.get("message", "Your ticket could not be confirmed."))

    with st.expander("Test evidence"):
        st.json({
            "session_id": session_id,
            "issue_description": st.session_state.rj01_issue,
            "status": evidence["status"],
            "trace": evidence["trace"],
            "timeline": evidence["timeline"],
            "knowledge_lookups": evidence["knowledge_lookups"],
            "incident_calls": service.calls,
            "incident_creates": service.calls.count("create_incident"),
            "incident_updates": service.calls.count("update_incident"),
            **({"incident_count": len(service.incidents)} if identity_available and isinstance(service, LabServiceNow) else {}),
            "handoff_count": len(evidence["handoffs"]),
        })
