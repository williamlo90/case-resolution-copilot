import pytest
from fastapi.testclient import TestClient

from app.analysis.operator_drafts import operator_draft_authorization
from app.config import Settings
from app.domain.cases import CaseStatus
from app.domain.inbox import InboxConflict
from app.main import create_app
from app.persistence.case_persistence.inbox_drafts import CaseDraftReader
from app.persistence.case_repository import CaseRepository
from app.persistence.database import Database
from app.persistence.decision_brief_queries import DecisionBriefQueryRepository
from app.persistence.policies.queries import PolicyQueryRepository
from scripts.seed_identity import seed_identity
from scripts.seed_interview_demo import demo_case, seed_policy


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_verified_information_draft_needs_no_supervisor(
    database: Database,
    test_database_url: str,
    line_ending: str,
) -> None:
    seed_identity(database_url=test_database_url, environment="test")
    seed_policy(database)
    with database.session() as session:
        CaseRepository(session).seed_case(
            organization_public_id="ORG-0001",
            command=demo_case().model_copy(update={"status": CaseStatus.INVESTIGATING}),
            correlation_id="test:operator-draft",
        )
    settings = Settings(
        environment="test",
        database_url=test_database_url,
        auth_mode="deterministic_development",
        model_provider="deterministic",
        embedding_provider="deterministic",
        policy_retrieval_mode="v1",
        _env_file=None,
    )
    with TestClient(create_app(settings)) as client:
        generated = client.post(
            "/api/cases/CS-DEMO-001/proposals",
            headers={"X-Actor-ID": "USR-0003"},
            json={"expected_case_version": 1},
        )
        assert generated.status_code == 201, generated.text
    with database.session() as session:
        brief = DecisionBriefQueryRepository(session).get_latest(
            organization_public_id="ORG-0001",
            case_public_id="CS-DEMO-001",
        )
        assert brief is not None
        response = brief.response_draft
        workspace = CaseRepository(session).save_draft(
            organization_public_id="ORG-0001",
            case_public_id="CS-DEMO-001",
            actor_id="USR-0003",
            actor_type="human",
            expected_version=0,
            subject=response.subject,
            body=response.body.replace("\n", line_ending),
            correlation_id="test:save",
        )
        assert workspace.draft is not None
        assert workspace.draft.status == "ready"
        context = CaseDraftReader(session).current(
            organization_public_id="ORG-0001",
            case_public_id="CS-DEMO-001",
            expected_draft_version=1,
        )
        assert context.operator_authorization is not None
        assert context.operator_authorization.review_id is None
        evidence = PolicyQueryRepository(session).list_evidence_for_case(
            organization_public_id="ORG-0001",
            case_public_id="CS-DEMO-001",
        )
        for field, value in (("version", workspace.case.version + 1), ("impact_amount", 10)):
            altered = workspace.model_copy(
                update={
                    "case": workspace.case.model_copy(update={field: value}),
                }
            )
            assert (
                operator_draft_authorization(
                    workspace=altered,
                    brief=brief,
                    evidence=evidence,
                    subject=response.subject,
                    body=response.body,
                )
                is None
            )
        changed = CaseRepository(session).save_draft(
            organization_public_id="ORG-0001",
            case_public_id="CS-DEMO-001",
            actor_id="USR-0003",
            actor_type="human",
            expected_version=1,
            subject=response.subject,
            body=response.body + " Refund approved.",
            correlation_id="test:changed",
        )
        assert changed.draft is not None
        assert changed.draft.status == "draft"
        with pytest.raises(InboxConflict):
            CaseDraftReader(session).current(
                organization_public_id="ORG-0001",
                case_public_id="CS-DEMO-001",
                expected_draft_version=2,
            )
