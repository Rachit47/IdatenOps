"""MySQL 8 dialect compilation, tenant-scoping, and SQL-injection safety tests for Part 10 repositories."""

from __future__ import annotations

import pytest
from sqlalchemy.dialects import mysql

from idatenops.agent.savitar_memory_repository import (
    LIST_MEMORY_SQL,
    SOFT_DELETE_MEMORY_SQL,
    UPSERT_MEMORY_SQL,
)
from idatenops.communications.communication_repository import (
    GET_BY_IDEMPOTENCY_SQL,
    GET_ENABLED_CHANNELS_SQL,
    GET_PERMISSION_SQL,
    GET_TEMPLATE_SQL,
    INSERT_DELIVERY_SQL,
    INSERT_OPT_OUT_SQL,
    IS_OPTED_OUT_SQL,
)
from idatenops.customer_portal.customer_portal_repository import (
    GET_CUSTOMER_PROFILE_SQL,
    INSERT_DOC_META_SQL,
    LIST_CUSTOMER_ENQUIRIES_SQL,
    REMOVE_SAVED_VEHICLE_SQL,
    SAVE_VEHICLE_SQL,
)
from idatenops.follow_ups.follow_up_task_repository import (
    GET_TASK_SQL,
    INSERT_TASK_SQL,
    UPDATE_TASK_STATUS_SQL,
)
from idatenops.inventory.inventory_repository import (
    ACTIVE_CHECKOUT_SQL,
    GET_LISTING_SQL,
    INSERT_LISTING_SQL,
    LIST_MEDIA_SQL,
    UPDATE_INSPECTION_STATUS_SQL,
    UPDATE_LISTING_STATUS_SQL,
)
from idatenops.knowledge.policy_lifecycle_repository import (
    GET_POLICY_SQL,
    INSERT_INGESTION_JOB_SQL,
    LIST_FAILED_JOBS_SQL,
    UPDATE_POLICY_STATUS_SQL,
)
from idatenops.leads.crm_repository import (
    ASSIGN_LEAD_SQL,
    GET_LEAD_SQL,
    GET_PROSPECT_SQL,
    INSERT_LEAD_SQL,
    INSERT_NOTE_SQL,
    INSERT_PROSPECT_SQL,
    OPEN_LEADS_FOR_PROSPECT_SQL,
    PIPELINE_COUNTS_SQL,
    UPDATE_LEAD_STAGE_SQL,
)
from idatenops.owner.workflow_controls_repository import (
    LIST_CONTROLS_SQL,
    UPSERT_CONTROL_SQL,
)
from idatenops.test_drives.booking_lifecycle_repository import (
    GET_BOOKING_LIFECYCLE_SQL,
    INSERT_SLOT_SQL,
    MySQLBookingLifecycleRepository,
)

ALL_TENANT_SCOPED_SQL = (
    INSERT_PROSPECT_SQL, GET_PROSPECT_SQL, INSERT_LEAD_SQL, GET_LEAD_SQL,
    UPDATE_LEAD_STAGE_SQL, ASSIGN_LEAD_SQL, INSERT_NOTE_SQL,
    PIPELINE_COUNTS_SQL, OPEN_LEADS_FOR_PROSPECT_SQL,
    INSERT_LISTING_SQL, GET_LISTING_SQL, UPDATE_LISTING_STATUS_SQL,
    UPDATE_INSPECTION_STATUS_SQL, LIST_MEDIA_SQL, ACTIVE_CHECKOUT_SQL,
    INSERT_TASK_SQL, GET_TASK_SQL, UPDATE_TASK_STATUS_SQL,
    INSERT_SLOT_SQL, GET_BOOKING_LIFECYCLE_SQL,
    GET_TEMPLATE_SQL, GET_BY_IDEMPOTENCY_SQL, IS_OPTED_OUT_SQL,
    INSERT_OPT_OUT_SQL, GET_PERMISSION_SQL, GET_ENABLED_CHANNELS_SQL,
    INSERT_DELIVERY_SQL,
    GET_CUSTOMER_PROFILE_SQL, LIST_CUSTOMER_ENQUIRIES_SQL,
    SAVE_VEHICLE_SQL, REMOVE_SAVED_VEHICLE_SQL, INSERT_DOC_META_SQL,
    UPSERT_MEMORY_SQL, LIST_MEMORY_SQL, SOFT_DELETE_MEMORY_SQL,
    GET_POLICY_SQL, UPDATE_POLICY_STATUS_SQL, INSERT_INGESTION_JOB_SQL,
    LIST_FAILED_JOBS_SQL,
    UPSERT_CONTROL_SQL, LIST_CONTROLS_SQL,
)


def test_all_new_mysql_repository_queries_compile_and_scope_tenant_id():
    dialect = mysql.dialect()
    for stmt in ALL_TENANT_SCOPED_SQL:
        compiled = str(stmt.compile(dialect=dialect))
        assert "tenant_id" in compiled, f"Missing tenant_id scoping in: {compiled}"
        assert "sqlite" not in compiled.lower()


def test_booking_lifecycle_repo_rejects_disallowed_update_column():
    repo = MySQLBookingLifecycleRepository(session=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Disallowed booking update column"):
        repo.update_booking_fields(
            tenant_id=1,
            booking_id=1,
            updates={"idempotency_key; DROP TABLE test_drive_bookings": "evil"},
        )
