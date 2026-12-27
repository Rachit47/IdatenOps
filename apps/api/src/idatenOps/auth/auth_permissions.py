"""Flexible permission catalogue for IdatenOps's minimal 5-identity model.

Instead of mandatory fixed Sales Executive / Sales Manager / Inventory Manager
roles, dealership staff receive composable permission sets and team assignments.
"""

from __future__ import annotations

from idatenops.auth.auth_models import IdentityType

# Complete permission catalogue.
ALL_PERMISSIONS: frozenset[str] = frozenset({
    "platform.manage",
    "tenant.manage",
    "users.read",
    "users.manage",
    "locations.read",
    "locations.manage",
    "teams.manage",
    "leads.read",
    "leads.write",
    "leads.assign",
    "inventory.read",
    "inventory.write",
    "tasks.read",
    "tasks.write",
    "bookings.read",
    "bookings.write",
    "bookings.lifecycle",
    "proposals.read",
    "proposals.approve",
    "comms.read",
    "comms.send",
    "comms.configure",
    "policies.read",
    "policies.manage",
    "reports.read",
    "owner.dashboard",
    "ai.invoke",
    "ai.govern",
    "ai.memory.read",
    "ai.memory.write",
    "audit.read",
    "observability.read",
    "customer.self",
})

# Permissions strictly prohibited for AI agents & automated system identities.
HUMAN_ONLY_PERMISSIONS: frozenset[str] = frozenset({
    "platform.manage",
    "proposals.approve",
    "ai.govern",
    "users.manage",
    "policies.manage",
})

# Default permission bundles per primary identity type.
DEFAULT_PERMISSIONS_BY_IDENTITY: dict[IdentityType, frozenset[str]] = {
    IdentityType.PLATFORM_ADMIN: ALL_PERMISSIONS,
    IdentityType.DEALERSHIP_OWNER: ALL_PERMISSIONS - {"platform.manage"},
    IdentityType.DEALERSHIP_ADMIN: frozenset({
        "users.read",
        "users.manage",
        "locations.read",
        "locations.manage",
        "teams.manage",
        "leads.read",
        "leads.write",
        "leads.assign",
        "inventory.read",
        "inventory.write",
        "tasks.read",
        "tasks.write",
        "bookings.read",
        "bookings.write",
        "bookings.lifecycle",
        "proposals.read",
        "proposals.approve",
        "comms.read",
        "comms.send",
        "comms.configure",
        "policies.read",
        "policies.manage",
        "reports.read",
        "ai.invoke",
        "ai.memory.read",
        "ai.memory.write",
        "audit.read",
    }),
    IdentityType.CUSTOMER: frozenset({"customer.self"}),
    IdentityType.AI_AGENT: frozenset({
        "leads.read",
        "inventory.read",
        "tasks.read",
        "bookings.read",
        "proposals.read",
        "policies.read",
        "reports.read",
        "ai.memory.read",
        "ai.memory.write",
    }),
    IdentityType.SYSTEM: frozenset({
        "leads.read",
        "inventory.read",
        "tasks.read",
        "bookings.read",
        "comms.send",
        "policies.read",
    }),
}

# Reusable optional permission presets (NOT mandatory roles!).
OPTIONAL_PERMISSION_PRESETS: dict[str, frozenset[str]] = {
    "lead_operations": frozenset({"leads.read", "leads.write", "tasks.read", "tasks.write", "bookings.read", "bookings.write", "inventory.read", "ai.invoke"}),
    "inventory_operations": frozenset({"inventory.read", "inventory.write", "locations.read", "reports.read", "ai.invoke"}),
    "appointment_desk": frozenset({"bookings.read", "bookings.write", "bookings.lifecycle", "leads.read", "inventory.read"}),
    "read_only_reviewer": frozenset({"leads.read", "inventory.read", "tasks.read", "bookings.read", "proposals.read", "reports.read", "audit.read"}),
}


def validate_permissions_for_identity(
    identity_type: IdentityType,
    permissions: set[str] | frozenset[str],
) -> frozenset[str]:
    """Validate permission codes and block human-only privileges on AI/system identities."""
    unknown = set(permissions) - ALL_PERMISSIONS
    if unknown:
        raise ValueError(f"Unknown permission codes: {sorted(unknown)}")

    if identity_type is IdentityType.CUSTOMER:
        forbidden = set(permissions) - {"customer.self"}
        if forbidden:
            raise ValueError("Customer identity cannot receive internal permissions.")

    if identity_type is not IdentityType.PLATFORM_ADMIN and "platform.manage" in permissions:
        raise ValueError(
            f"{identity_type.value} identity cannot hold human-only platform.manage permission."
        )

    if identity_type in {IdentityType.AI_AGENT, IdentityType.SYSTEM}:
        forbidden = set(permissions) & HUMAN_ONLY_PERMISSIONS
        if forbidden:
            raise ValueError(
                f"{identity_type.value} identity cannot hold human-only permissions: {sorted(forbidden)}"
            )

    return frozenset(permissions)


def effective_permissions(
    identity_type: IdentityType,
    extra_grants: set[str] | frozenset[str] = frozenset(),
) -> frozenset[str]:
    """Combine default identity permissions with validated flexible grants."""
    base = DEFAULT_PERMISSIONS_BY_IDENTITY[identity_type]
    if not extra_grants:
        return base
    validated = validate_permissions_for_identity(identity_type, extra_grants)
    return base | validated
