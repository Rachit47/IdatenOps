"""Unit tests for extended tenant-scoped AuditService."""

from __future__ import annotations

from datetime import datetime, timezone

from idatenops.audit.audit_service import AuditEntryCreate, AuditRecordView, AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.tenancy.tenant_context import TenantContext


class FakeAuditRepo:
    def __init__(self) -> None:
        self.entries: list[AuditEntryCreate] = []

    def insert(self, entry: AuditEntryCreate) -> int:
        self.entries.append(entry)
        return len(self.entries)

    def list_for_tenant(self, *, tenant_id, target_type=None, target_id=None, actor_type=None, limit=50):
        return [
            AuditRecordView(
                audit_log_id=idx,
                tenant_id=e.tenant_id,
                actor_type=e.actor_type,
                actor_label=e.actor_label,
                actor_id=e.actor_id,
                requesting_user_id=e.requesting_user_id,
                acting_agent_id=e.acting_agent_id,
                action_name=e.action_name,
                capability_name=e.capability_name,
                target_type=e.target_type,
                target_id=e.target_id,
                action_outcome=e.action_outcome,
                after_state=e.after_state,
                created_at_utc=datetime.now(timezone.utc),
            )
            for idx, e in enumerate(self.entries, 1)
            if e.tenant_id == tenant_id
        ][:limit]


def test_audit_service_separates_human_and_ai_and_redacts_secrets():
    repo = FakeAuditRepo()
    svc = AuditService(repo)
    ctx = TenantContext(
        tenant_id=10,
        actor=AuthenticatedActor(
            user_id=7,
            tenant_id=10,
            identity_type=IdentityType.AI_AGENT,
            email="u7@dealer.test",
            display_name="Savitar",
            acting_agent_code="savitar_ops",
            requesting_user_id=99,
        ),
    )
    svc.record(
        ctx=ctx,
        action_name="lead_investigated",
        capability_name="leads.investigate",
        target_type="sales_lead",
        target_id=42,
        after_state={"email": "buyer@example.com", "password": "secret", "stage": "qualified"},
    )
    entry = repo.entries[0]
    assert entry.actor_type == "ai_agent"
    assert entry.acting_agent_id == "savitar_ops"
    assert entry.requesting_user_id == "99"
    assert entry.after_state["password"] == "[REDACTED]"
    assert entry.after_state["email"] == "[REDACTED]"
    assert entry.after_state["stage"] == "qualified"
