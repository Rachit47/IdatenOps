"""Parameterized MySQL 8 repository for tenant-scoped CRM operations."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.infrastructure.errors import ConflictError
from idatenops.leads.crm_models import (
    LeadCreate,
    LeadFilterParams,
    LeadNoteCreate,
    LeadNoteView,
    LeadRecordView,
    LeadStage,
    ProspectCreate,
    ProspectView,
)

# Static allowlist prevents SQL injection via sort_by / sort_dir.
_SORT_COLUMNS: dict[str, str] = {
    "created_at": "created_at",
    "next_follow_up_at": "next_follow_up_at",
    "stage": "stage",
    "lead_id": "lead_id",
}

INSERT_PROSPECT_SQL = text(
    """
    INSERT INTO prospects (
        tenant_id, prospect_code, display_name, email, phone_e164, city,
        preferred_contact_channel, contact_permission,
        budget_min, budget_max, preferred_make, preferred_model,
        preferred_body_type, preferred_fuel_type, preferred_transmission,
        purchase_timeframe
    ) VALUES (
        :tenant_id, :prospect_code, :display_name, :email, :phone_e164, :city,
        :preferred_contact_channel, :contact_permission,
        :budget_min, :budget_max, :preferred_make, :preferred_model,
        :preferred_body_type, :preferred_fuel_type, :preferred_transmission,
        :purchase_timeframe
    )
    """
)

GET_PROSPECT_SQL = text(
    "SELECT * FROM prospects WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id"
)

INSERT_LEAD_SQL = text(
    """
    INSERT INTO sales_leads (
        tenant_id, lead_code, prospect_id, location_id,
        assigned_team_member_id, primary_listing_id, lead_source, stage,
        requested_budget_min, requested_budget_max,
        requested_make, requested_model, requested_body_type,
        requested_fuel_type, requested_transmission,
        purchase_timeframe, next_follow_up_at
    ) VALUES (
        :tenant_id, :lead_code, :prospect_id, :location_id,
        :assigned_team_member_id, :primary_listing_id, :lead_source, 'new',
        :requested_budget_min, :requested_budget_max,
        :requested_make, :requested_model, :requested_body_type,
        :requested_fuel_type, :requested_transmission,
        :purchase_timeframe, :next_follow_up_at
    )
    """
)

GET_LEAD_SQL = text(
    "SELECT * FROM sales_leads WHERE tenant_id = :tenant_id AND lead_id = :lead_id"
)

UPDATE_LEAD_STAGE_SQL = text(
    """
    UPDATE sales_leads
    SET stage = :new_stage, closed_at = :closed_at, closed_reason = :closed_reason
    WHERE tenant_id = :tenant_id AND lead_id = :lead_id
    """
)

ASSIGN_LEAD_SQL = text(
    """
    UPDATE sales_leads
    SET assigned_team_member_id = :team_member_id
    WHERE tenant_id = :tenant_id AND lead_id = :lead_id
    """
)

INSERT_NOTE_SQL = text(
    """
    INSERT INTO lead_notes (
        tenant_id, lead_id, author_user_id, author_type, note_text, is_private
    ) VALUES (
        :tenant_id, :lead_id, :author_user_id, :author_type, :note_text, :is_private
    )
    """
)

PIPELINE_COUNTS_SQL = text(
    """
    SELECT stage, COUNT(*) AS cnt
    FROM sales_leads
    WHERE tenant_id = :tenant_id
    GROUP BY stage
    """
)

OPEN_LEADS_FOR_PROSPECT_SQL = text(
    """
    SELECT * FROM sales_leads
    WHERE tenant_id = :tenant_id
      AND prospect_id = :prospect_id
      AND stage NOT IN ('won', 'lost', 'invalid')
    ORDER BY created_at DESC, lead_id DESC
    """
)


def _utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _row_to_prospect(r: Any) -> ProspectView:
    return ProspectView(
        prospect_id=int(r["prospect_id"]),
        tenant_id=int(r["tenant_id"]),
        prospect_code=str(r["prospect_code"]),
        display_name=str(r["display_name"]),
        email=r.get("email"),
        phone_e164=r.get("phone_e164"),
        city=str(r["city"]),
        preferred_contact_channel=str(r["preferred_contact_channel"]),
        contact_permission=str(r["contact_permission"]),
        budget_min=Decimal(str(r["budget_min"])) if r.get("budget_min") is not None else None,
        budget_max=Decimal(str(r["budget_max"])) if r.get("budget_max") is not None else None,
        preferred_make=r.get("preferred_make"),
        preferred_model=r.get("preferred_model"),
        preferred_body_type=r.get("preferred_body_type"),
        preferred_fuel_type=r.get("preferred_fuel_type"),
        preferred_transmission=r.get("preferred_transmission"),
        purchase_timeframe=str(r.get("purchase_timeframe") or "unknown"),
    )


def _row_to_lead(r: Any) -> LeadRecordView:
    return LeadRecordView(
        lead_id=int(r["lead_id"]),
        tenant_id=int(r["tenant_id"]),
        lead_code=str(r["lead_code"]),
        prospect_id=int(r["prospect_id"]),
        location_id=int(r["location_id"]),
        assigned_team_member_id=int(r["assigned_team_member_id"]) if r.get("assigned_team_member_id") is not None else None,
        primary_listing_id=int(r["primary_listing_id"]) if r.get("primary_listing_id") is not None else None,
        lead_source=str(r["lead_source"]),
        stage=LeadStage(r["stage"]),
        requested_budget_min=Decimal(str(r["requested_budget_min"])) if r.get("requested_budget_min") is not None else None,
        requested_budget_max=Decimal(str(r["requested_budget_max"])) if r.get("requested_budget_max") is not None else None,
        requested_make=r.get("requested_make"),
        requested_model=r.get("requested_model"),
        requested_body_type=r.get("requested_body_type"),
        requested_fuel_type=r.get("requested_fuel_type"),
        requested_transmission=r.get("requested_transmission"),
        purchase_timeframe=str(r.get("purchase_timeframe") or "unknown"),
        next_follow_up_at_utc=_utc_aware(r.get("next_follow_up_at")),
        last_contact_at_utc=_utc_aware(r.get("last_contact_at")),
        closed_at_utc=_utc_aware(r.get("closed_at")),
        closed_reason=r.get("closed_reason"),
        created_at_utc=_utc_aware(r.get("created_at")),
    )


class MySQLCRMRepository:
    """Tenant-scoped MySQL 8 adapter implementing CRMRepository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_prospect(
        self, *, tenant_id: int, prospect_code: str, data: ProspectCreate
    ) -> ProspectView:
        res = self._session.execute(
            INSERT_PROSPECT_SQL,
            {"tenant_id": tenant_id, "prospect_code": prospect_code, **data.model_dump()},
        )
        created = self.get_prospect(tenant_id=tenant_id, prospect_id=int(res.lastrowid))
        if created is None:
            raise RuntimeError("Inserted prospect could not be reloaded.")
        return created

    def get_prospect(self, *, tenant_id: int, prospect_id: int) -> ProspectView | None:
        row = self._session.execute(
            GET_PROSPECT_SQL, {"tenant_id": tenant_id, "prospect_id": prospect_id}
        ).mappings().first()
        return _row_to_prospect(row) if row else None

    def create_lead(
        self, *, tenant_id: int, lead_code: str, data: LeadCreate
    ) -> LeadRecordView:
        params = data.model_dump()
        params["next_follow_up_at"] = _utc_naive(params.pop("next_follow_up_at_utc", None))
        res = self._session.execute(
            INSERT_LEAD_SQL, {"tenant_id": tenant_id, "lead_code": lead_code, **params}
        )
        created = self.get_lead(tenant_id=tenant_id, lead_id=int(res.lastrowid))
        if created is None:
            raise RuntimeError("Inserted lead could not be reloaded.")
        return created

    def get_lead(self, *, tenant_id: int, lead_id: int) -> LeadRecordView | None:
        row = self._session.execute(
            GET_LEAD_SQL, {"tenant_id": tenant_id, "lead_id": lead_id}
        ).mappings().first()
        return _row_to_lead(row) if row else None

    def list_leads(
        self, *, tenant_id: int, filters: LeadFilterParams, now_utc: datetime
    ) -> tuple[list[LeadRecordView], int]:
        clauses = ["tenant_id = :tenant_id"]
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if filters.stage is not None:
            clauses.append("stage = :stage")
            params["stage"] = filters.stage.value
        if filters.location_id is not None:
            clauses.append("location_id = :location_id")
            params["location_id"] = filters.location_id
        if filters.assigned_team_member_id is not None:
            clauses.append("assigned_team_member_id = :assignee_id")
            params["assignee_id"] = filters.assigned_team_member_id
        if filters.preferred_body_type:
            clauses.append("LOWER(requested_body_type) = LOWER(:body_type)")
            params["body_type"] = filters.preferred_body_type.strip()
        if filters.search:
            escaped = (
                filters.search.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            clauses.append(
                "(lead_code LIKE :search ESCAPE '\\\\' "
                "OR requested_make LIKE :search ESCAPE '\\\\' "
                "OR requested_model LIKE :search ESCAPE '\\\\')"
            )
            params["search"] = f"%{escaped}%"
        if filters.overdue_only:
            clauses.append("next_follow_up_at < :now_utc AND stage NOT IN ('won','lost','invalid')")
            params["now_utc"] = _utc_naive(now_utc)

        where_sql = " AND ".join(clauses)
        total = int(
            self._session.execute(
                text(f"SELECT COUNT(*) FROM sales_leads WHERE {where_sql}"), params
            ).scalar_one()
        )
        sort_col = _SORT_COLUMNS[filters.sort_by]
        sort_dir = "ASC" if filters.sort_dir == "asc" else "DESC"
        offset = (filters.page - 1) * filters.page_size
        rows = self._session.execute(
            text(
                f"SELECT * FROM sales_leads WHERE {where_sql} "
                f"ORDER BY {sort_col} {sort_dir}, lead_id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": filters.page_size, "offset": offset},
        ).mappings().all()
        return [_row_to_lead(r) for r in rows], total

    def update_lead_stage(
        self,
        *,
        tenant_id: int,
        lead_id: int,
        new_stage: LeadStage,
        closed_at_utc: datetime | None,
        closed_reason: str | None,
        expected_stage: LeadStage | None = None,
    ) -> LeadRecordView:
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "lead_id": lead_id,
            "new_stage": new_stage.value,
            "closed_at": _utc_naive(closed_at_utc),
            "closed_reason": closed_reason,
        }
        if expected_stage is not None:
            params["expected_stage"] = expected_stage.value
            res = self._session.execute(
                text(
                    "UPDATE sales_leads "
                    "SET stage = :new_stage, closed_at = :closed_at, closed_reason = :closed_reason "
                    "WHERE tenant_id = :tenant_id AND lead_id = :lead_id AND stage = :expected_stage"
                ),
                params,
            )
            if (res.rowcount or 0) != 1:
                raise ConflictError(
                    "Lead stage changed concurrently; please refresh and retry.",
                    error_code="lead_stage_conflict",
                )
        else:
            self._session.execute(UPDATE_LEAD_STAGE_SQL, params)
        updated = self.get_lead(tenant_id=tenant_id, lead_id=lead_id)
        if updated is None:
            raise RuntimeError("Updated lead could not be reloaded.")
        return updated

    def assign_lead(
        self, *, tenant_id: int, lead_id: int, team_member_id: int | None
    ) -> LeadRecordView:
        self._session.execute(
            ASSIGN_LEAD_SQL,
            {"tenant_id": tenant_id, "lead_id": lead_id, "team_member_id": team_member_id},
        )
        updated = self.get_lead(tenant_id=tenant_id, lead_id=lead_id)
        if updated is None:
            raise RuntimeError("Assigned lead could not be reloaded.")
        return updated

    def add_note(
        self,
        *,
        tenant_id: int,
        lead_id: int,
        author_user_id: int | None,
        author_type: str,
        note: LeadNoteCreate,
    ) -> LeadNoteView:
        res = self._session.execute(
            INSERT_NOTE_SQL,
            {
                "tenant_id": tenant_id,
                "lead_id": lead_id,
                "author_user_id": author_user_id,
                "author_type": author_type,
                "note_text": note.note_text,
                "is_private": note.is_private,
            },
        )
        return LeadNoteView(
            lead_note_id=int(res.lastrowid),
            tenant_id=tenant_id,
            lead_id=lead_id,
            author_user_id=author_user_id,
            author_type=author_type,
            note_text=note.note_text,
            is_private=note.is_private,
            created_at_utc=datetime.now(timezone.utc),
        )

    def list_notes(
        self, *, tenant_id: int, lead_id: int, include_private: bool = True
    ) -> list[LeadNoteView]:
        clause = "tenant_id = :tenant_id AND lead_id = :lead_id"
        if not include_private:
            clause += " AND is_private = FALSE"
        rows = self._session.execute(
            text(f"SELECT * FROM lead_notes WHERE {clause} ORDER BY created_at DESC, lead_note_id DESC"),
            {"tenant_id": tenant_id, "lead_id": lead_id},
        ).mappings().all()
        return [
            LeadNoteView(
                lead_note_id=int(r["lead_note_id"]),
                tenant_id=int(r["tenant_id"]),
                lead_id=int(r["lead_id"]),
                author_user_id=int(r["author_user_id"]) if r.get("author_user_id") is not None else None,
                author_type=str(r["author_type"]),
                note_text=str(r["note_text"]),
                is_private=bool(r["is_private"]),
                created_at_utc=_utc_aware(r["created_at"]) or datetime.now(timezone.utc),
            )
            for r in rows
        ]

    def find_open_leads_for_prospect(
        self, *, tenant_id: int, prospect_id: int
    ) -> list[LeadRecordView]:
        rows = self._session.execute(
            OPEN_LEADS_FOR_PROSPECT_SQL,
            {"tenant_id": tenant_id, "prospect_id": prospect_id},
        ).mappings().all()
        return [_row_to_lead(r) for r in rows]

    def pipeline_counts(self, *, tenant_id: int) -> dict[str, int]:
        rows = self._session.execute(
            PIPELINE_COUNTS_SQL, {"tenant_id": tenant_id}
        ).mappings().all()
        return {str(r["stage"]): int(r["cnt"]) for r in rows}
