"""Repository protocol and MySQL adapter for dealerships, locations, and teams."""

from __future__ import annotations

import json
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.dealerships.dealership_models import (
    DealershipProfile,
    RetailLocationCreate,
    RetailLocationView,
    TeamCreateRequest,
    TeamView,
)


class DealershipRepository(Protocol):
    def create_tenant(
        self,
        *,
        tenant_code: str,
        display_name: str,
        legal_name: str | None,
        primary_city: str | None,
        primary_state: str | None,
        timezone: str,
    ) -> int: ...
    def get_tenant(self, tenant_id: int) -> DealershipProfile | None: ...
    def update_settings(
        self, *, tenant_id: int, updates: dict[str, Any], updated_by_user_id: int
    ) -> None: ...
    def create_location(self, *, tenant_id: int, payload: RetailLocationCreate) -> int: ...
    def list_locations(self, *, tenant_id: int) -> list[RetailLocationView]: ...
    def create_team(self, *, tenant_id: int, payload: TeamCreateRequest) -> int: ...
    def assign_user_to_team(self, *, tenant_id: int, team_id: int, user_id: int) -> bool: ...
    def list_teams(self, *, tenant_id: int) -> list[TeamView]: ...


class MySQLDealershipRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_tenant(
        self,
        *,
        tenant_code: str,
        display_name: str,
        legal_name: str | None,
        primary_city: str | None,
        primary_state: str | None,
        timezone: str,
    ) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO tenants (
                    tenant_code, display_name, legal_name, primary_city, primary_state, timezone
                ) VALUES (:code, :name, :legal, :city, :state, :tz)
                """
            ),
            {
                "code": tenant_code,
                "name": display_name,
                "legal": legal_name,
                "city": primary_city,
                "state": primary_state,
                "tz": timezone,
            },
        )
        tenant_id = int(res.lastrowid)
        self._session.execute(
            text("INSERT INTO tenant_settings (tenant_id) VALUES (:tid)"),
            {"tid": tenant_id},
        )
        return tenant_id

    def get_tenant(self, tenant_id: int) -> DealershipProfile | None:
        row = self._session.execute(
            text("SELECT * FROM tenants WHERE tenant_id = :tid"),
            {"tid": tenant_id},
        ).mappings().first()
        if not row:
            return None
        return DealershipProfile(
            tenant_id=int(row["tenant_id"]),
            tenant_code=str(row["tenant_code"]),
            display_name=str(row["display_name"]),
            legal_name=row.get("legal_name"),
            primary_city=row.get("primary_city"),
            primary_state=row.get("primary_state"),
            timezone=str(row["timezone"]),
            plan_tier=str(row["plan_tier"]),
            tenant_status=str(row["tenant_status"]),
            created_at_utc=row.get("created_at"),
        )

    def update_settings(
        self, *, tenant_id: int, updates: dict[str, Any], updated_by_user_id: int
    ) -> None:
        allowed_json = {"enabled_channels", "operating_hours", "escalation_thresholds"}
        allowed_scalar = {"default_autonomy_level", "proposal_ttl_minutes", "require_approval_for_comms"}
        sets = ["updated_by_user_id = :uid"]
        params: dict[str, Any] = {"tid": tenant_id, "uid": updated_by_user_id}
        for key, value in updates.items():
            if key in allowed_scalar:
                sets.append(f"{key} = :{key}")
                params[key] = value
            elif key in allowed_json:
                sets.append(f"{key} = :{key}")
                params[key] = json.dumps(value)
        sql = f"UPDATE tenant_settings SET {', '.join(sets)} WHERE tenant_id = :tid"
        self._session.execute(text(sql), params)

    def create_location(self, *, tenant_id: int, payload: RetailLocationCreate) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO retail_locations (
                    tenant_id, location_code, location_name, city, state, timezone
                ) VALUES (:tid, :code, :name, :city, :state, :tz)
                """
            ),
            {
                "tid": tenant_id,
                "code": payload.location_code,
                "name": payload.location_name,
                "city": payload.city,
                "state": payload.state,
                "tz": payload.timezone,
            },
        )
        return int(res.lastrowid)

    def list_locations(self, *, tenant_id: int) -> list[RetailLocationView]:
        rows = self._session.execute(
            text("SELECT * FROM retail_locations WHERE tenant_id = :tid ORDER BY location_name"),
            {"tid": tenant_id},
        ).mappings().all()
        return [
            RetailLocationView(
                location_id=int(r["location_id"]),
                tenant_id=int(r["tenant_id"]) if r.get("tenant_id") is not None else None,
                location_code=str(r["location_code"]),
                location_name=str(r["location_name"]),
                city=str(r["city"]),
                state=str(r["state"]),
                timezone=str(r["timezone"]),
                is_active=bool(r["is_active"]),
            )
            for r in rows
        ]

    def location_exists(self, *, tenant_id: int, location_id: int) -> bool:
        row = self._session.execute(
            text(
                "SELECT 1 FROM retail_locations WHERE location_id = :loc AND tenant_id = :tid"
            ),
            {"loc": location_id, "tid": tenant_id},
        ).first()
        return row is not None

    def create_team(self, *, tenant_id: int, payload: TeamCreateRequest) -> int:
        if payload.location_id is not None and not self.location_exists(
            tenant_id=tenant_id, location_id=payload.location_id
        ):
            raise ValueError("Location does not belong to this dealership.")
        res = self._session.execute(
            text(
                """
                INSERT INTO teams (tenant_id, location_id, team_code, display_name)
                VALUES (:tid, :loc, :code, :name)
                """
            ),
            {
                "tid": tenant_id,
                "loc": payload.location_id,
                "code": payload.team_code,
                "name": payload.display_name,
            },
        )
        return int(res.lastrowid)

    def assign_user_to_team(self, *, tenant_id: int, team_id: int, user_id: int) -> bool:
        team_ok = self._session.execute(
            text("SELECT team_id FROM teams WHERE team_id = :team_id AND tenant_id = :tid"),
            {"team_id": team_id, "tid": tenant_id},
        ).first()
        user_ok = self._session.execute(
            text("SELECT user_id FROM user_accounts WHERE user_id = :uid AND tenant_id = :tid"),
            {"uid": user_id, "tid": tenant_id},
        ).first()
        if not team_ok or not user_ok:
            return False
        self._session.execute(
            text("INSERT IGNORE INTO team_assignments (team_id, user_id) VALUES (:team_id, :uid)"),
            {"team_id": team_id, "uid": user_id},
        )
        return True

    def list_teams(self, *, tenant_id: int) -> list[TeamView]:
        rows = self._session.execute(
            text("SELECT * FROM teams WHERE tenant_id = :tid ORDER BY display_name"),
            {"tid": tenant_id},
        ).mappings().all()
        return [
            TeamView(
                team_id=int(r["team_id"]),
                tenant_id=int(r["tenant_id"]),
                location_id=int(r["location_id"]) if r.get("location_id") is not None else None,
                team_code=str(r["team_code"]),
                display_name=str(r["display_name"]),
                is_active=bool(r["is_active"]),
            )
            for r in rows
        ]
