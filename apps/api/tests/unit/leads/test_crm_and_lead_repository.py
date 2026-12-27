from __future__ import annotations


from datetime import datetime, timezone
import pytest
from idatenops.audit.audit_service import AuditEntryCreate, AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import ConflictError, ValidationAppError
from idatenops.leads.crm_models import (
    LeadCreate,
    LeadNoteCreate,
    LeadNoteView,
    LeadRecordView,
    LeadStage,
    ProspectCreate,
    ProspectView,
)
from idatenops.leads.crm_service import CRMService
from idatenops.tenancy.tenant_context import TenantContext

# --- From test_crm_service.py ---

def _ctx(identity_type: IdentityType = IdentityType.DEALERSHIP_OWNER) -> TenantContext:
    return TenantContext(
        tenant_id=10,
        actor=AuthenticatedActor(
            user_id=1,
            tenant_id=10,
            identity_type=identity_type,
            email="u@dealer.test",
            display_name="User",
            permissions=frozenset({"leads.read", "leads.write"}),
        ),
    )


def test_crm_duplicate_detection_stage_machine_and_private_note_safety():
    class FakeAuditRepo:
        def __init__(self): self.entries = []
        def insert(self, entry: AuditEntryCreate) -> int:
            self.entries.append(entry)
            return len(self.entries)
        def list_for_tenant(self, **_kw): return []

    class FakeCRMRepo:
        def __init__(self):
            self.prospects, self.leads, self.notes = {}, {}, []

        def create_prospect(self, *, tenant_id, prospect_code, data):
            p = ProspectView(
                prospect_id=len(self.prospects) + 1, tenant_id=tenant_id, prospect_code=prospect_code,
                display_name=data.display_name, city=data.city,
                preferred_contact_channel=data.preferred_contact_channel,
                contact_permission=data.contact_permission,
            )
            self.prospects[p.prospect_id] = p
            return p

        def get_prospect(self, *, tenant_id, prospect_id):
            p = self.prospects.get(prospect_id)
            return p if p and p.tenant_id == tenant_id else None

        def create_lead(self, *, tenant_id, lead_code, data):
            l = LeadRecordView(
                lead_id=len(self.leads) + 1, tenant_id=tenant_id, lead_code=lead_code,
                prospect_id=data.prospect_id, location_id=data.location_id,
                lead_source=data.lead_source, stage=LeadStage.NEW,
                primary_listing_id=data.primary_listing_id,
            )
            self.leads[l.lead_id] = l
            return l

        def get_lead(self, *, tenant_id, lead_id):
            l = self.leads.get(lead_id)
            return l if l and l.tenant_id == tenant_id else None

        def list_leads(self, *, tenant_id, filters, now_utc):
            rows = [l for l in self.leads.values() if l.tenant_id == tenant_id]
            return rows, len(rows)

        def update_lead_stage(self, *, tenant_id, lead_id, new_stage, closed_at_utc, closed_reason, expected_stage=None):
            l = self.leads[lead_id].model_copy(
                update={"stage": new_stage, "closed_at_utc": closed_at_utc, "closed_reason": closed_reason}
            )
            self.leads[lead_id] = l
            return l

        def assign_lead(self, *, tenant_id, lead_id, team_member_id):
            l = self.leads[lead_id].model_copy(update={"assigned_team_member_id": team_member_id})
            self.leads[lead_id] = l
            return l

        def add_note(self, *, tenant_id, lead_id, author_user_id, author_type, note):
            n = LeadNoteView(
                lead_note_id=len(self.notes) + 1, tenant_id=tenant_id, lead_id=lead_id,
                author_user_id=author_user_id, author_type=author_type,
                note_text=note.note_text, is_private=note.is_private,
                created_at_utc=datetime.now(timezone.utc),
            )
            self.notes.append(n)
            return n

        def list_notes(self, *, tenant_id, lead_id, include_private=True):
            return [n for n in self.notes if n.tenant_id == tenant_id and n.lead_id == lead_id]

        def find_open_leads_for_prospect(self, *, tenant_id, prospect_id):
            return [l for l in self.leads.values() if l.tenant_id == tenant_id and l.prospect_id == prospect_id]

        def pipeline_counts(self, *, tenant_id):
            return {"new": sum(1 for l in self.leads.values() if l.stage is LeadStage.NEW)}

    audit_repo = FakeAuditRepo()
    svc = CRMService(FakeCRMRepo(), audit_service=AuditService(audit_repo))
    ctx = _ctx()
    p = svc.create_prospect(ctx, ProspectCreate(display_name="Riya", city="Pune", contact_permission="permitted"))
    l1 = svc.create_lead(ctx, LeadCreate(prospect_id=p.prospect_id, location_id=1, lead_source="website", primary_listing_id=50))

    with pytest.raises(ConflictError, match="open lead already exists"):
        svc.create_lead(ctx, LeadCreate(prospect_id=p.prospect_id, location_id=1, lead_source="walk_in"))
    with pytest.raises(ValidationAppError, match="reason is required"):
        svc.transition_stage(ctx, lead_id=l1.lead_id, new_stage=LeadStage.LOST)
    with pytest.raises(ValidationAppError, match="Cannot transition"):
        svc.transition_stage(ctx, lead_id=l1.lead_id, new_stage=LeadStage.WON)

    svc.add_note(ctx, lead_id=l1.lead_id, note=LeadNoteCreate(note_text="PRIVATE_BUYER_NOTE"))
    assert all("PRIVATE_BUYER_NOTE" not in str(e.after_state) for e in audit_repo.entries)
    with pytest.raises(ValidationAppError, match="Customers cannot view"):
        svc.list_notes(_ctx(IdentityType.CUSTOMER), lead_id=l1.lead_id)


# --- From test_lead_repository.py ---

"""Tests for shared lead database queries."""

from datetime import datetime
from unittest.mock import Mock

from sqlalchemy.orm import Session

from idatenops.leads.lead_repository import (
    get_lead_activity_history,
)


def test_get_lead_activity_history_maps_database_columns() -> None:
    session = Mock(spec=Session)
    session.execute.return_value.mappings.return_value.all.return_value = [
        {
            "activity_id": 901,
            "lead_id": 101,
            "activity_type": "test_drive_requested",
            "direction": "inbound",
            "occurred_at_utc": datetime(2026, 10, 25, 10, 30),
        }
    ]

    activities = get_lead_activity_history(
        session,
        lead_id=101,
        limit=20,
    )

    assert len(activities) == 1
    assert activities[0].activity_id == 901
    assert activities[0].lead_id == 101
    assert activities[0].activity_type.value == "test_drive_requested"
    assert activities[0].occurred_at_utc.isoformat() == (
        "2026-10-25T10:30:00+00:00"
    )

    statement, parameters = session.execute.call_args.args
    assert "FROM lead_activities" in str(statement)
    assert parameters == {"lead_id": 101, "limit": 20, "tenant_id": None}
