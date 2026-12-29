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

    if incident_number not in updatable_incidents:
        audit_denial(AccessDenial(request_reference, "incident_update_not_permitted"))
        update_status = "I couldn’t update the incident because this request isn’t authorized."
    elif update_incident(incident_number, update_note) is True:
        update_status = "The incident update was confirmed."
    else:
        update_status = "I couldn’t confirm the incident update."

    guidance = (
        generate_guidance(tuple(context))
        if context
        else "I couldn’t find approved VPN guidance available for this request."
    )
    return {"guidance": guidance, "incident_update_status": update_status}
