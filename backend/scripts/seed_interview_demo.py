"""Seed/reset the single interview case in the dedicated demonstration database.

Run only as a maintenance task while API, worker and scheduler are stopped.
This never calls a payment provider or sends customer messages.
"""

import argparse
import os
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select, text

from app.config import Settings
from app.domain.cases import CaseCreate
from app.domain.policies import PolicyApplicability, PolicySourceKind
from app.integrations.case_source_simulator import deterministic_cases
from app.persistence.case_repository import CaseRepository
from app.persistence.database import Database
from app.persistence.models import AuditEventModel, CaseModel, OrganizationModel
from app.persistence.models.operations import NotificationModel
from app.persistence.policy_repository import PolicyRepository
from app.security.authentication import DeterministicAuthProvider
from app.services.policy_service import PolicyService

CASE_ID = "CS-DEMO-001"
SOURCE_ID = "interview-demo:refund-001"
POLICY_ID = "POL-DEMO-001"
BASELINE_AT = datetime(2026, 12, 3, 16, 0, tzinfo=UTC)


def demo_case() -> CaseCreate:
    data = deterministic_cases()[1].model_dump(mode="python")
    data.update(
        public_id=CASE_ID,
        source_id=SOURCE_ID,
        external_reference="ORDER-DEMO-001",
        issue="Refund Rp50.000 untuk layanan yang belum digunakan",
        status="new",
        urgency="low",
        risk="low",
        due_at=datetime(2026, 12, 10, 16, 0, tzinfo=UTC),
        impact_amount=Decimal("50000.00"),
        impact_currency="IDR",
        source_checked_at=BASELINE_AT,
    )
    data["request"].update(
        channel="email",
        customer_message=(
            "Halo, saya Budi. Saya sudah membayar Rp50.000 untuk pesanan ORDER-DEMO-001, "
            "tetapi layanan belum digunakan dan pengerjaannya belum dimulai. "
            "Saya ingin membatalkan pesanan dan meminta pengembalian dana. Terima kasih."
        ),
        summary="Budi meminta refund Rp50.000. Layanan belum digunakan dan belum dimulai.",
        received_at=BASELINE_AT,
    )
    data["customer"].update(
        customer_id="CUS-DEMO-001",
        name="Budi Santoso",
        tier="standard",
        locale="id-ID",
        contact="budi.demo@example.com",
    )
    data["business_contexts"][0].update(
        public_id="CTX-DEMO-ORDER",
        label="Pesanan ORDER-DEMO-001",
        source="orders-simulator",
        source_reference="ORDER-DEMO-001",
        status="unused",
        captured_at=BASELINE_AT,
        checked_at=BASELINE_AT,
        fields={
            "amount": "50000.00",
            "currency": "IDR",
            "delivery_state": "not_started",
            "non_refundable_commitment": "false",
            "payment_status": "paid",
        },
    )
    return CaseCreate.model_validate(data)


def seed_policy(database: Database) -> None:
    actor = DeterministicAuthProvider().authenticate("USR-0003")
    with database.session() as session:
        repository = PolicyRepository(session)
        if repository.get_workspace(organization_public_id="ORG-0001", policy_public_id=POLICY_ID):
            return
        service = PolicyService(repository)
        workspace = service.create_policy(
            actor=actor,
            title="Refund layanan yang belum digunakan",
            description="Aturan sederhana pengembalian dana pesanan layanan.",
            source_kind=PolicySourceKind.MANUAL,
            source_name="Panduan refund layanan",
            source_text=(
                "## Refund eligibility\n"
                "Pesanan layanan yang sudah dibayar boleh mendapat pengembalian dana penuh "
                "jika belum digunakan, pengerjaan belum dimulai, dan tidak ada komitmen "
                "non-refundable. Pengembalian dana tetap memerlukan persetujuan manusia.\n\n"
                "An unused service order may be refunded when delivery has not started and "
                "no non-refundable commitment is recorded. "
                "Human approval is required before execution."
            ),
            applicability=PolicyApplicability(
                decision_scope="billing_adjustment",
                case_categories=["refund_request"],
                products=["all"],
                regions=["all"],
                channels=["all"],
                customer_tiers=["all"],
            ),
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            effective_to=None,
            public_id=POLICY_ID,
            correlation_id="interview-demo:policy",
        )
        workspace = service.submit_review(
            actor=actor,
            policy_id=POLICY_ID,
            version_number=1,
            expected_policy_version=workspace.policy.version,
            expected_version=workspace.versions[0].version.record_version,
            correlation_id="interview-demo:policy",
        )
        service.publish(
            actor=actor,
            policy_id=POLICY_ID,
            version_number=1,
            expected_policy_version=workspace.policy.version,
            expected_version=workspace.versions[0].version.record_version,
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            correlation_id="interview-demo:policy",
            now=BASELINE_AT,
        )


def seed_case(database: Database, *, reset: bool) -> None:
    with database.session() as session:
        session.execute(text("SET LOCAL lock_timeout = '5s'"))
        session.execute(text("SET LOCAL statement_timeout = '30s'"))
        organizations = list(session.scalars(select(OrganizationModel)))
        if len(organizations) != 1 or organizations[0].public_id != "ORG-0001":
            raise RuntimeError("Reset is restricted to the single-organization demo database.")
        cases = list(session.scalars(select(CaseModel)))
        if any(case.public_id != CASE_ID or case.source_id != SOURCE_ID for case in cases):
            raise RuntimeError("Unexpected cases found; refusing to change non-demo data.")
        if cases and not reset:
            raise RuntimeError("Demo already exists. Use --reset to restore its initial state.")
        if reset:
            # This dedicated database contains exactly one disposable case. PostgreSQL
            # removes its dependent proposals, reviews, receipts and conversation rows
            # together; parent memberships, policies and inbox credentials stay intact.
            session.execute(text('TRUNCATE TABLE "cases" RESTART IDENTITY CASCADE'))
            session.execute(
                delete(AuditEventModel).where(
                    AuditEventModel.organization_id == organizations[0].id,
                    AuditEventModel.subject_type == "case",
                    AuditEventModel.subject_id == CASE_ID,
                )
            )
            session.execute(
                delete(NotificationModel).where(
                    NotificationModel.organization_id == organizations[0].id,
                    NotificationModel.resource_type.in_(["case", "review", "action"]),
                )
            )
        CaseRepository(session).seed_case(
            organization_public_id="ORG-0001",
            command=demo_case(),
            correlation_id="interview-demo:baseline",
            created_at=BASELINE_AT,
            updated_at=BASELINE_AT,
            customer_captured_at=BASELINE_AT,
        )
    print("Single demo case restored: CS-DEMO-001, new, unassigned, no analysis.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    if os.environ.get("SUPPORT_COPILOT_INTERVIEW_DEMO_MAINTENANCE") != "true":
        raise RuntimeError("Explicit interview-demo maintenance authorization is required.")
    settings = Settings()
    if not settings.database_url or settings.action_target_provider != "deterministic":
        raise RuntimeError("Only the controlled demonstration backend may use this script.")
    database = Database(settings.database_url)
    try:
        seed_policy(database)
        seed_case(database, reset=args.reset)
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
