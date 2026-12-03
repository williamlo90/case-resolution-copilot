from hashlib import sha256
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.domain.cases import (
    BusinessEvidenceConflict,
    BusinessEvidenceCreate,
    CaseActorNotAssignable,
    CaseNotFound,
    CaseStatus,
    CaseWorkspaceRecord,
    DraftConcurrencyConflict,
    MessageAuthorType,
    MessageChannel,
)
from app.persistence.models import (
    BusinessObjectSnapshotModel,
    ConversationMessageModel,
    ConversationThreadModel,
    MembershipModel,
    ResponseDraftModel,
    utc_now,
)

from ._base import CaseRepositoryBase


class CaseCommandRepository(CaseRepositoryBase):
    def assign_to_actor(
        self,
        *,
        organization_public_id: str,
        case_public_id: str,
        actor_id: str,
        actor_type: str,
        expected_version: int,
        correlation_id: str,
    ) -> CaseWorkspaceRecord:
        case = self._required_case(organization_public_id, case_public_id)
        member = self._session.scalar(
            select(MembershipModel).where(
                MembershipModel.organization_id == case.organization_id,
                MembershipModel.status == "active",
                or_(
                    MembershipModel.public_id == actor_id,
                    MembershipModel.subject_id == actor_id,
                ),
            )
        )
        if member is None:
            raise CaseActorNotAssignable("The actor is not an active organization member.")
        updated = self._update_case(
            case=case,
            expected_version=expected_version,
            values={"owner_id": member.id},
        )
        self._audit(
            case=updated,
            actor_id=actor_id,
            actor_type=actor_type,
            event_type="case.assigned",
            summary=f"Case assigned to {member.name}.",
            data={"owner_id": member.public_id},
            correlation_id=correlation_id,
        )
        return self._required_workspace(organization_public_id, case_public_id)

    def change_status(
        self,
        *,
        organization_public_id: str,
        case_public_id: str,
        actor_id: str,
        actor_type: str,
        expected_version: int,
        target: CaseStatus,
        correlation_id: str,
    ) -> CaseWorkspaceRecord:
        case = self._required_case(organization_public_id, case_public_id)
        previous_status = case.status
        updated = self._update_case(
            case=case,
            expected_version=expected_version,
            values={"status": target.value},
        )
        self._audit(
            case=updated,
            actor_id=actor_id,
            actor_type=actor_type,
            event_type="case.status_changed",
            summary=f"Case moved from {previous_status} to {target.value}.",
            data={"from": previous_status, "to": target.value},
            correlation_id=correlation_id,
        )
        return self._required_workspace(organization_public_id, case_public_id)

    def add_message(
        self,
        *,
        organization_public_id: str,
        case_public_id: str,
        actor_id: str,
        actor_name: str,
        actor_type: str,
        expected_case_version: int,
        channel: MessageChannel,
        body: str,
        correlation_id: str,
    ) -> CaseWorkspaceRecord:
        case = self._required_case(organization_public_id, case_public_id)
        updated = self._update_case(
            case=case,
            expected_version=expected_case_version,
            values={},
        )
        thread = self._session.scalar(
            select(ConversationThreadModel).where(
                ConversationThreadModel.organization_id == case.organization_id,
                ConversationThreadModel.case_id == case.id,
            )
        )
        if thread is None:
            raise CaseNotFound("The case conversation was not found.")
        now = utc_now()
        thread.version += 1
        thread.updated_at = now
        internal = channel is MessageChannel.INTERNAL_NOTE
        message = ConversationMessageModel(
            public_id=f"MSG-{uuid4().hex[:12].upper()}",
            organization_id=case.organization_id,
            case_id=case.id,
            thread_id=thread.id,
            author_type=(
                MessageAuthorType.MEMBER.value
                if actor_type == "member"
                else MessageAuthorType.SYSTEM.value
            ),
            author_id=actor_id,
            author_name=actor_name,
            channel=channel.value,
            body=body,
            internal=internal,
            source_reference=None,
            version=1,
            created_at=now,
        )
        self._session.add(message)
        self._audit(
            case=updated,
            actor_id=actor_id,
            actor_type=actor_type,
            event_type="case.note_added" if internal else "case.message_added",
            summary="Internal note added." if internal else "Conversation message added.",
            data={"channel": channel.value, "internal": internal},
            correlation_id=correlation_id,
        )
        self._session.flush()
        return self._required_workspace(organization_public_id, case_public_id)

    def add_business_evidence(
        self,
        *,
        organization_public_id: str,
        case_public_id: str,
        actor_id: str,
        actor_type: str,
        expected_case_version: int,
        evidence: BusinessEvidenceCreate,
        correlation_id: str,
    ) -> CaseWorkspaceRecord:
        case = self._required_case(organization_public_id, case_public_id)
        existing = self._session.scalar(
            select(BusinessObjectSnapshotModel).where(
                BusinessObjectSnapshotModel.organization_id == case.organization_id,
                BusinessObjectSnapshotModel.case_id == case.id,
                BusinessObjectSnapshotModel.object_type == evidence.type.value,
                BusinessObjectSnapshotModel.source_reference == evidence.source_reference,
            )
        )
        if existing is not None:
            if self._matches_business_evidence(existing, evidence):
                return self._required_workspace(organization_public_id, case_public_id)
            raise BusinessEvidenceConflict(
                "A record with this type and source reference already exists."
            )

        updated = self._update_case(
            case=case,
            expected_version=expected_case_version,
            values={},
        )
        now = utc_now()
        reference_fingerprint = (
            sha256(
                "\0".join([case.public_id, evidence.type.value, evidence.source_reference]).encode(
                    "utf-8"
                )
            )
            .hexdigest()[:16]
            .upper()
        )
        record = BusinessObjectSnapshotModel(
            public_id=f"CTX-MAN-{reference_fingerprint}",
            organization_id=case.organization_id,
            case_id=case.id,
            object_type=evidence.type.value,
            label=evidence.label,
            source=evidence.source,
            source_reference=evidence.source_reference,
            status=evidence.status,
            fields=evidence.fields,
            captured_at=now,
            source_freshness="current",
            source_checked_at=now,
            version=1,
        )
        self._session.add(record)
        self._audit(
            case=updated,
            actor_id=actor_id,
            actor_type=actor_type,
            event_type="case.evidence_added",
            summary=f"Verified {evidence.type.value} record added.",
            data={
                "record_id": record.public_id,
                "record_type": evidence.type.value,
            },
            correlation_id=correlation_id,
        )
        self._session.flush()
        return self._required_workspace(organization_public_id, case_public_id)

    def save_draft(
        self,
        *,
        organization_public_id: str,
        case_public_id: str,
        actor_id: str,
        actor_type: str,
        expected_version: int,
        subject: str,
        body: str,
        correlation_id: str,
    ) -> CaseWorkspaceRecord:
        case = self._required_case(organization_public_id, case_public_id)
        current_draft = self._session.scalar(
            select(ResponseDraftModel).where(
                ResponseDraftModel.organization_id == case.organization_id,
                ResponseDraftModel.case_id == case.id,
            )
        )
        now = utc_now()
        if current_draft is None:
            if expected_version != 0:
                raise DraftConcurrencyConflict(
                    expected_version=expected_version,
                    current_version=0,
                )
            draft = self._session.scalar(
                insert(ResponseDraftModel)
                .values(
                    public_id=f"DFT-{uuid4().hex[:12].upper()}",
                    organization_id=case.organization_id,
                    case_id=case.id,
                    subject=subject,
                    body=body,
                    status="draft",
                    version=1,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["organization_id", "case_id"])
                .returning(ResponseDraftModel)
            )
            if draft is None:
                concurrent_version = self._session.scalar(
                    select(ResponseDraftModel.version).where(
                        ResponseDraftModel.organization_id == case.organization_id,
                        ResponseDraftModel.case_id == case.id,
                    )
                )
                raise DraftConcurrencyConflict(
                    expected_version=expected_version,
                    current_version=concurrent_version or 1,
                )
        else:
            draft = self._session.scalar(
                update(ResponseDraftModel)
                .where(
                    ResponseDraftModel.id == current_draft.id,
                    ResponseDraftModel.organization_id == case.organization_id,
                    ResponseDraftModel.version == expected_version,
                )
                .values(
                    subject=subject,
                    body=body,
                    status="draft",
                    version=ResponseDraftModel.version + 1,
                    updated_at=now,
                )
                .returning(ResponseDraftModel)
            )
            if draft is None:
                current_version = self._session.scalar(
                    select(ResponseDraftModel.version).where(
                        ResponseDraftModel.id == current_draft.id,
                        ResponseDraftModel.organization_id == case.organization_id,
                    )
                )
                if current_version is None:
                    raise CaseNotFound("The response draft was not found.")
                raise DraftConcurrencyConflict(
                    expected_version=expected_version,
                    current_version=current_version,
                )
        from app.persistence.inbox.operator_authorization import current_operator_authorization

        operator_authorization = current_operator_authorization(
            self._session,
            organization_public_id=organization_public_id,
            case_public_id=case_public_id,
            subject=draft.subject,
            body=draft.body,
        )
        if operator_authorization is not None:
            draft.status = "ready"
        self._audit(
            case=case,
            actor_id=actor_id,
            actor_type=actor_type,
            event_type="case.draft_saved",
            summary="Response draft saved.",
            data={
                "draft_version": draft.version,
                "authorization": "operator_information"
                if operator_authorization
                else "pending_review",
            },
            correlation_id=correlation_id,
        )
        self._session.flush()
        return self._required_workspace(organization_public_id, case_public_id)

    @staticmethod
    def _matches_business_evidence(
        existing: BusinessObjectSnapshotModel,
        evidence: BusinessEvidenceCreate,
    ) -> bool:
        return (
            existing.label == evidence.label
            and existing.source == evidence.source
            and existing.status == evidence.status
            and existing.fields == evidence.fields
            and existing.source_freshness == "current"
        )
