from sqlalchemy.orm import Session

from app.analysis.operator_drafts import operator_draft_authorization
from app.domain.inbox import ReviewDraftAuthorization
from app.persistence.case_persistence.queries import CaseQueryRepository
from app.persistence.decision_brief_queries import DecisionBriefQueryRepository
from app.persistence.policies.queries import PolicyQueryRepository


def current_operator_authorization(
    session: Session,
    *,
    organization_public_id: str,
    case_public_id: str,
    subject: str,
    body: str,
) -> ReviewDraftAuthorization | None:
    workspace = CaseQueryRepository(session).get_workspace(
        organization_public_id=organization_public_id,
        case_public_id=case_public_id,
    )
    if workspace is None:
        return None
    brief = DecisionBriefQueryRepository(session).get_latest(
        organization_public_id=organization_public_id,
        case_public_id=case_public_id,
    )
    evidence = PolicyQueryRepository(session).list_evidence_for_case(
        organization_public_id=organization_public_id,
        case_public_id=case_public_id,
    )
    return operator_draft_authorization(
        workspace=workspace,
        brief=brief,
        evidence=evidence,
        subject=subject,
        body=body,
    )
