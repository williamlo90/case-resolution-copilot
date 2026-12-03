from app.domain.cases import (
    BusinessObjectRecord,
    BusinessObjectType,
    CaseCategory,
    CaseRisk,
    CaseWorkspaceRecord,
    CustomerTier,
    SourceFreshness,
)


def order_status_context(workspace: CaseWorkspaceRecord) -> BusinessObjectRecord | None:
    """Recognize a bounded read-only status inquiry, never a consequential change."""
    if (
        workspace.case.category is not CaseCategory.SERVICE_EXCEPTION
        or workspace.case.risk is not CaseRisk.LOW
        or workspace.case.impact_amount is not None
        or workspace.case.impact_currency is not None
        or workspace.customer.tier is not CustomerTier.STANDARD
        or workspace.case.source_freshness is not SourceFreshness.CURRENT
        or workspace.collections.business_contexts.has_more
        or len(workspace.business_contexts) != 1
    ):
        return None
    context = workspace.business_contexts[0]
    if (
        context.type is not BusinessObjectType.ORDER
        or context.source_freshness is not SourceFreshness.CURRENT
        or context.status not in {"shipped", "delivered"}
        or context.fields.get("request_kind") != "order_status"
        or not context.fields.get("tracking_reference", "").strip()
    ):
        return None
    return context
