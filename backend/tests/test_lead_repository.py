from datetime import datetime, timezone

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Lead
from app.repositories import lead_repository


def test_repository_persists_json_fields_and_response_draft_verbatim(
    test_session_factory: sessionmaker[Session],
):
    created_at = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)
    draft = "Hello,\nThis is a human-edited draft. Keep it exactly."
    lead = Lead(
        customer_name="Amina",
        contact=None,
        inquiry="Need a website",
        project_type="Web Development",
        requirements=["booking form", "payments"],
        qualification_status="needs_information",
        qualification_score=62,
        qualification_factors=["Scope is clear"],
        missing_information=["Launch date"],
        suggested_questions=["When should it launch?"],
        response_draft=draft,
        approved=True,
        created_at=created_at,
        updated_at=created_at,
    )

    with test_session_factory() as session:
        with session.begin():
            lead_repository.add_lead(session, lead)
        lead_id = lead.id
        session.expunge_all()

        stored = lead_repository.get_lead(session, lead_id)
        assert stored is not None
        assert stored.requirements == ["booking form", "payments"]
        assert stored.qualification_factors == ["Scope is clear"]
        assert stored.approved is True
        assert stored.response_draft == draft


def test_repository_orders_leads_by_descending_id(test_session_factory: sessionmaker[Session]):
    with test_session_factory() as session:
        with session.begin():
            for name in ("First", "Second"):
                session.add(
                    Lead(
                        customer_name=name,
                        contact=None,
                        inquiry="Inquiry",
                        project_type="General",
                        requirements=[],
                        qualification_status="needs_information",
                        qualification_score=50,
                        qualification_factors=[],
                        missing_information=[],
                        suggested_questions=[],
                        response_draft="Draft",
                        approved=False,
                        created_at=datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc),
                    )
                )

        leads = lead_repository.list_leads(session)
        assert [lead.customer_name for lead in leads] == ["Second", "First"]
