import json
from datetime import UTC, datetime
from hashlib import sha256

from app.analysis.customer_response_drafting import draft_customer_response
from app.analysis.deterministic_decision_engine import (
    combined_context_fingerprint,
    combined_evidence_fingerprint,
)
from app.analysis.informational_requests import order_status_context
from app.domain.cases import CaseWorkspaceRecord
from app.domain.decision_briefs import (
    AnalysisStatus,
    DecisionBriefRecord,
    DecisionProposalState,
    ProposedActionDraft,
    RiskOutcome,
)
from app.domain.inbox import ReviewDraftAuthorization, response_content_fingerprint
from app.domain.policies import (
    EvidenceRetrievalResult,
    EvidenceRetrievalStatus,
    PolicyEvidenceBundle,
    PolicyLifecycleStatus,
    PolicyVersionStatus,
)


def operator_draft_authorization(
    *,
    workspace: CaseWorkspaceRecord,
    brief: DecisionBriefRecord | None,
    evidence: list[PolicyEvidenceBundle],
    subject: str,
    body: str,
    now: datetime | None = None,
) -> ReviewDraftAuthorization | None:
    """Allow only an unchanged, policy-backed read-only answer to become a Gmail draft.

    Creating a draft does not send mail or authorize any financial/account operation.
    All other proposals continue through the existing supervisor-review path.
    """
    context = order_status_context(workspace)
    if context is None or brief is None:
        return None
    if (
        brief.run.case_id != workspace.case.id
        or brief.run.organization_id != workspace.case.organization_id
        or brief.run.case_version != workspace.case.version
        or brief.run.status is not AnalysisStatus.COMPLETED
        or brief.run.policy_status is not EvidenceRetrievalStatus.RELEVANT
        or brief.proposal.current_version != brief.version.version
        or brief.version.state is not DecisionProposalState.READY_FOR_REVIEW
        or brief.version.impact_amount is not None
        or any(gap.blocking for gap in brief.version.missing_information)
        or any(risk.outcome is not RiskOutcome.PASSED for risk in brief.version.risks)
        or len(brief.proposed_actions) != 1
        or combined_context_fingerprint(workspace) != brief.version.context_fingerprint
    ):
        return None
    action = brief.proposed_actions[0]
    if (
        action.type != "provide_order_status"
        or action.review_required
        or action.impact_amount is not None
        or action.parameters
        != {
            "order_reference": context.source_reference,
            "status": context.status,
            "tracking_reference": context.fields["tracking_reference"],
        }
    ):
        return None
    bound_ids = set(brief.version.evidence_ids)
    bound = [item for item in evidence if item.evidence.public_id in bound_ids]
    if not bound_ids or len(bound) != len(bound_ids):
        return None
    checked_at = now or datetime.now(UTC)
    for item in bound:
        version = item.version
        if (
            item.evidence.freshness != "current"
            or item.evidence.conflict_state != "none"
            or item.policy.status is not PolicyLifecycleStatus.PUBLISHED
            or item.policy.current_version != version.version
            or version.status is not PolicyVersionStatus.PUBLISHED
            or version.effective_from is None
            or version.effective_from > checked_at
            or (version.effective_to is not None and version.effective_to <= checked_at)
            or item.evidence.policy_content_hash != version.content_hash
            or item.evidence.clause_content_hash != item.clause.content_hash
        ):
            return None
    current_evidence = EvidenceRetrievalResult(
        status=EvidenceRetrievalStatus.RELEVANT,
        reason="Current bound policy.",
        evidence=bound,
    )
    if combined_evidence_fingerprint(current_evidence) != brief.version.evidence_fingerprint:
        return None
    baseline = draft_customer_response(
        workspace=workspace,
        state=brief.version.state,
        blocking=[],
        actions=[ProposedActionDraft.model_validate(action.model_dump())],
    )
    content_fingerprint = response_content_fingerprint(subject=subject, body=body)
    # Browser form submissions use CRLF even when the generated text uses LF.
    # Compare equivalent line endings, while binding delivery to the exact saved bytes.
    comparable_content = response_content_fingerprint(
        subject=subject,
        body=body.replace("\r\n", "\n"),
    )
    allowed_content = {
        response_content_fingerprint(
            subject=brief.response_draft.subject,
            body=brief.response_draft.body.replace("\r\n", "\n"),
        ),
        response_content_fingerprint(subject=baseline.subject, body=baseline.body),
    }
    if comparable_content not in allowed_content:
        return None
    policy_fingerprint = sha256(
        (
            brief.version.evidence_fingerprint
            + brief.version.risk_fingerprint
            + brief.version.risk_rule_version
        ).encode()
    ).hexdigest()
    snapshot = {
        "authorization": "operator_information_draft_v1",
        "case_id": str(workspace.case.id),
        "case_version": workspace.case.version,
        "proposal_version": brief.version.version,
        "context": brief.version.context_fingerprint,
        "policy": policy_fingerprint,
        "response": content_fingerprint,
    }
    return ReviewDraftAuthorization(
        review_id=None,
        snapshot_fingerprint=sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest(),
        evidence_fingerprint=brief.version.evidence_fingerprint,
        policy_fingerprint=policy_fingerprint,
        response_content_fingerprint=content_fingerprint,
    )
