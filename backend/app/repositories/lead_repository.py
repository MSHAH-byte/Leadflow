from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Lead


def add_lead(session: Session, lead: Lead) -> Lead:
    """Stage a new lead in the current transaction and assign its ID."""
    session.add(lead)
    session.flush()
    return lead


def list_leads(session: Session) -> list[Lead]:
    """Return leads newest first, preserving the existing list ordering."""
    return list(session.scalars(select(Lead).order_by(Lead.id.desc())).all())


def get_lead(session: Session, lead_id: int) -> Lead | None:
    """Return a lead by its stable numeric identity."""
    return session.get(Lead, lead_id)
