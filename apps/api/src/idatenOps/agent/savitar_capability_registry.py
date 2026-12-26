"""Central controlled capability registry for Agent Savitar.

Every tool or operation Savitar can invoke must be registered here with
explicit schemas, permissions, risk level, allowed actor types, timeout,
retry policy, idempotency flag, audit requirement, and customer-safety flag.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ValidationError

from idatenops.audit.audit_service import AuditService
from idatenops.auth.auth_models import ActorType
from idatenops.tenancy.tenant_context import TenantContext


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    RESTRICTED = "restricted"


CapabilityHandler = Callable[[TenantContext, BaseModel], BaseModel]


@dataclass(frozen=True, slots=True)
class CapabilityExecutionResult:
    capability_name: str
    success: bool
    output: dict[str, Any] | None = None
    error_code: str | None = None
    attempts: int = 1


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    """Declarative security and runtime contract for one Savitar capability."""

    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    required_permissions: frozenset[str]
    risk_level: RiskLevel
    allowed_actor_types: frozenset[ActorType]
    default_autonomy_level: int
    handler: CapabilityHandler
    timeout_seconds: float = 15.0
    max_retries: int = 0
    requires_idempotency: bool = False
    audit_required: bool = True
    is_customer_safe: bool = False
    tested: bool = True

    def __post_init__(self) -> None:
        if not self.name or "." not in self.name:
            raise ValueError("Capability name must use dotted '<domain>.<action>' format.")
        if self.default_autonomy_level not in {1, 2, 3}:
            raise ValueError("default_autonomy_level must be 1, 2, or 3.")
        if self.max_retries < 0 or self.max_retries > 3:
            raise ValueError("max_retries must be between 0 and 3.")


class SavitarCapabilityRegistry:
    """Allowlisted capability executor enforcing permissions, actors, schemas, and audit."""

    def __init__(self, *, audit_service: AuditService | None = None) -> None:
        self._capabilities: dict[str, CapabilitySpec] = {}
        self._audit = audit_service

    def register(self, spec: CapabilitySpec) -> None:
        if spec.name in self._capabilities:
            raise ValueError(f"Capability already registered: {spec.name}")
        self._capabilities[spec.name] = spec

    def get(self, name: str) -> CapabilitySpec | None:
        return self._capabilities.get(name)

    def list_specs(self, *, customer_safe_only: bool = False) -> list[CapabilitySpec]:
        specs = list(self._capabilities.values())
        if customer_safe_only:
            return [s for s in specs if s.is_customer_safe]
        return specs

    def invoke(
        self,
        *,
        ctx: TenantContext,
        capability_name: str,
        raw_input: dict[str, Any],
        idempotency_key: str | None = None,
        customer_profile_only: bool = False,
    ) -> CapabilityExecutionResult:
        spec = self._capabilities.get(capability_name)
        if spec is None:
            return CapabilityExecutionResult(capability_name, False, error_code="unknown_capability")

        if customer_profile_only and not spec.is_customer_safe:
            self._audit_call(ctx, spec, outcome="blocked", validation="customer_profile_denied")
            return CapabilityExecutionResult(capability_name, False, error_code="capability_not_customer_safe")

        if ctx.actor.actor_type not in spec.allowed_actor_types:
            self._audit_call(ctx, spec, outcome="blocked", validation="actor_type_denied")
            return CapabilityExecutionResult(capability_name, False, error_code="actor_type_not_allowed")

        missing_perms = [p for p in spec.required_permissions if not ctx.actor.has_permission(p)]
        if missing_perms:
            self._audit_call(ctx, spec, outcome="blocked", validation="permission_denied")
            return CapabilityExecutionResult(capability_name, False, error_code="permission_denied")

        if spec.requires_idempotency and not (idempotency_key and idempotency_key.strip()):
            return CapabilityExecutionResult(capability_name, False, error_code="idempotency_key_required")

        try:
            validated_input = spec.input_schema.model_validate(raw_input)
        except ValidationError:
            return CapabilityExecutionResult(capability_name, False, error_code="invalid_input")

        attempts = 0
        while True:
            attempts += 1
            try:
                raw_output = spec.handler(ctx, validated_input)
                validated_output = spec.output_schema.model_validate(
                    raw_output.model_dump() if isinstance(raw_output, BaseModel) else raw_output
                )
                self._audit_call(ctx, spec, outcome="success", validation="passed")
                return CapabilityExecutionResult(
                    capability_name=capability_name,
                    success=True,
                    output=validated_output.model_dump(mode="json"),
                    attempts=attempts,
                )
            except ValidationError:
                self._audit_call(ctx, spec, outcome="failed", validation="invalid_output")
                return CapabilityExecutionResult(
                    capability_name, False, error_code="invalid_output", attempts=attempts
                )
            except Exception:
                if attempts > spec.max_retries:
                    self._audit_call(ctx, spec, outcome="failed", validation="handler_error")
                    return CapabilityExecutionResult(
                        capability_name, False, error_code="capability_execution_failed", attempts=attempts
                    )

    def _audit_call(
        self,
        ctx: TenantContext,
        spec: CapabilitySpec,
        *,
        outcome: str,
        validation: str,
    ) -> None:
        if not self._audit or not spec.audit_required:
            return
        self._audit.record(
            ctx=ctx,
            action_name="savitar_capability_invoked",
            capability_name=spec.name,
            target_type="capability",
            outcome=outcome,
            validation_result=validation,
            after_state={"risk_level": spec.risk_level.value},
        )
