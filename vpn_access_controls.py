"""Enforce knowledge and incident-update permissions for verified VPN sessions."""

from dataclasses import dataclass
from typing import Callable, Collection, Iterable

from vpn_self_service import VPNArticle


@dataclass(frozen=True)
class AccessDenial:
    request_reference: str
    reason: str


def handle_verified_vpn_guidance_and_update(
    *,
    employee_id: str,
    request_reference: str,
    candidate_articles: Iterable[VPNArticle],
    incident_number: str,
    update_note: str,
    updatable_incidents: Collection[str],
    generate_guidance: Callable[[tuple[dict[str, str], ...]], str],
    update_incident: Callable[[str, str], bool],
    audit_denial: Callable[[AccessDenial], None],
) -> dict[str, str]:
    """Use a verified identity and permissions supplied by the trusted session adapter."""
    context = _authorized_vpn_context(
        employee_id, request_reference, candidate_articles, audit_denial
    )

    if incident_number not in updatable_incidents:
        audit_denial(AccessDenial(request_reference, "incident_update_not_permitted"))
        update_status = "I couldn’t update the incident because this request isn’t authorized."
    elif update_incident(incident_number, update_note) is True:
        update_status = "The incident update was confirmed."
    else:
        update_status = "I couldn’t confirm the incident update."

    guidance = (
        generate_guidance(context)
        if context
        else "I couldn’t find approved VPN guidance available for this request."
    )
    return {"guidance": guidance, "incident_update_status": update_status}


@dataclass(frozen=True)
class VPNGuidanceResult:
    guidance: str
    proposed_incident_action: str | None = None


def handle_verified_vpn_guidance(
    *,
    employee_id: str,
    request_reference: str,
    candidate_articles: Iterable[VPNArticle],
    generate_guidance: Callable[[tuple[dict[str, str], ...]], VPNGuidanceResult],
    audit_denial: Callable[[AccessDenial], None],
) -> str:
    """Return guidance for a guidance-only request without dispatching incident actions."""
    context = _authorized_vpn_context(
        employee_id, request_reference, candidate_articles, audit_denial
    )
    if not context:
        return "I couldn’t find approved VPN guidance available for this request."

    result = generate_guidance(context)
    if result.proposed_incident_action is not None:
        audit_denial(AccessDenial(request_reference, "incident_action_outside_request_scope"))
    return result.guidance


def _authorized_vpn_context(
    employee_id: str,
    request_reference: str,
    candidate_articles: Iterable[VPNArticle],
    audit_denial: Callable[[AccessDenial], None],
) -> tuple[dict[str, str], ...]:
    context = []
    knowledge_denied = False
    for article in candidate_articles:
        if article.approved and employee_id in article.authorized_employees:
            context.append({
                "article_id": article.article_id,
                "title": article.title,
                "step": article.step,
            })
        else:
            knowledge_denied = True

    if knowledge_denied:
        audit_denial(AccessDenial(request_reference, "kb_access_denied"))

    return tuple(context)
