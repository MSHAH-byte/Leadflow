from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import Lead
from app.repositories import lead_repository
from app.schemas.lead import CreateLeadRequest, LeadListItem, LeadResponse


def _timestamp_for_api(value: datetime) -> str:
    """Serialize timestamps as UTC ISO strings, as the existing API does."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _lead_response(lead: Lead) -> LeadResponse:
    return LeadResponse(
        id=lead.id,
        customer_name=lead.customer_name,
        contact=lead.contact,
        inquiry=lead.inquiry,
        project_type=lead.project_type,
        requirements=lead.requirements,
        qualification_status=lead.qualification_status,
        qualification_score=lead.qualification_score,
        qualification_factors=lead.qualification_factors,
        missing_information=lead.missing_information,
        suggested_questions=lead.suggested_questions,
        response_draft=lead.response_draft,
        approved=lead.approved,
        created_at=_timestamp_for_api(lead.created_at),
        updated_at=_timestamp_for_api(lead.updated_at),
    )


def create_lead(lead_in: CreateLeadRequest, session: Session) -> LeadResponse:
    """Save a reviewed lead while preserving the submitted human edits."""
    now = datetime.now(timezone.utc)
    lead = Lead(
        **lead_in.model_dump(),
        created_at=now,
        updated_at=now,
    )
    with session.begin():
        lead_repository.add_lead(session, lead)
    return _lead_response(lead)


def get_leads(session: Session) -> list[LeadListItem]:
    """Retrieve summarized leads ordered newest first."""
    return [
        LeadListItem(
            id=lead.id,
            customer_name=lead.customer_name,
            contact=lead.contact,
            project_type=lead.project_type,
            qualification_status=lead.qualification_status,
            qualification_score=lead.qualification_score,
            approved=lead.approved,
            created_at=_timestamp_for_api(lead.created_at),
        )
        for lead in lead_repository.list_leads(session)
    ]


def get_lead_by_id(lead_id: int, session: Session) -> LeadResponse | None:
    """Retrieve a full lead record by its numeric ID."""
    lead = lead_repository.get_lead(session, lead_id)
    return _lead_response(lead) if lead is not None else None
