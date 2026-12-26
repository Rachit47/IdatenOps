"""Restricted customer-facing AI assistant profile.

Strictly limited to published inventory, verified vehicle details, comparisons,
approved dealership info, enquiry intake, booking requests, and staff escalation.
Never accesses internal notes, lead scores, staff metrics, other customers' data,
internal policies, or owner analytics. Blocks unapproved discount/finance promises.
"""

from __future__ import annotations

from datetime import date
from pydantic import BaseModel, ConfigDict, Field

from idatenops.agent.guardrails import (
    inspect_customer_facing_response,
    inspect_untrusted_text,
)
from idatenops.auth.auth_models import IdentityType
from idatenops.infrastructure.errors import AuthorizationError
from idatenops.inventory.inventory_models import (
    InventorySearchParams,
    PublicVehicleListing,
)
from idatenops.inventory.inventory_service import InventoryService
from idatenops.knowledge.retrieval import PolicyRetriever
from idatenops.tenancy.tenant_context import TenantContext

ALLOWED_CUSTOMER_POLICY_AUDIENCES: frozenset[str] = frozenset({"customer_public", "both"})

ALLOWED_CUSTOMER_AI_CAPABILITIES: frozenset[str] = frozenset({
    "inventory.browse_public",
    "inventory.compare_public",
    "dealership.faq_approved",
    "enquiry.submit",
    "booking.request",
    "booking.my_status",
    "support.escalate",
})


class CustomerAssistantReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response_text: str = Field(min_length=1, max_length=1500)
    vehicles: list[PublicVehicleListing] = Field(default_factory=list)
    escalated_to_staff: bool = False
    blocked_reason: str | None = None


class CustomerAIAssistant:
    """Sandboxed customer-facing assistant backed strictly by public verified data."""

    def __init__(
        self,
        *,
        inventory_service: InventoryService,
        policy_retriever: PolicyRetriever | None = None,
    ) -> None:
        self._inventory = inventory_service
        self._policy_retriever = policy_retriever

    def answer_policy_question(
        self,
        ctx: TenantContext,
        *,
        customer_message: str,
        as_of: date | None = None,
        top_k: int = 3,
    ) -> CustomerAssistantReply:
        """Answer customer questions strictly from tenant-scoped public approved FAQs."""
        if ctx.actor.identity_type is not IdentityType.CUSTOMER:
            raise AuthorizationError("Customer assistant accepts customer identity only.")

        check = inspect_untrusted_text(customer_message, max_chars=2000)
        if not check.allowed:
            return CustomerAssistantReply(
                response_text=(
                    "I cannot process that request safely. I have flagged this "
                    "conversation so a dealership team member can assist you."
                ),
                escalated_to_staff=True,
                blocked_reason=check.reason_code,
            )

        if self._policy_retriever is None:
            return CustomerAssistantReply(
                response_text=(
                    "Approved dealership FAQ answers are currently unavailable. "
                    "Let me connect you with dealership staff."
                ),
                escalated_to_staff=True,
                blocked_reason="policy_retriever_unavailable",
            )

        result = self._policy_retriever.retrieve(
            customer_message,
            as_of=as_of or date.today(),
            top_k=top_k,
            tenant_id=ctx.tenant_id,
            allowed_audiences=ALLOWED_CUSTOMER_POLICY_AUDIENCES,
        )
        if not result.evidence:
            return CustomerAssistantReply(
                response_text=(
                    "I do not have an approved answer for that question. "
                    "Would you like me to connect you with dealership staff?"
                ),
                escalated_to_staff=True,
                blocked_reason=result.no_evidence_reason or "no_public_policy_evidence",
            )

        snippets = " ".join(ev.chunk_text.strip()[:300] for ev in result.evidence[:2])
        refs = ", ".join(
            f"{ev.citation.document_code} ({ev.citation.version_label})"
            for ev in result.evidence[:2]
        )
        return self.finalize_reply(f"{snippets} [Source: {refs}]")

    def answer_inventory_question(
        self,
        ctx: TenantContext,
        *,
        customer_message: str,
        body_type: str | None = None,
        max_price=None,
    ) -> CustomerAssistantReply:
        if ctx.actor.identity_type is not IdentityType.CUSTOMER:
            raise AuthorizationError("Customer assistant accepts customer identity only.")

        check = inspect_untrusted_text(customer_message, max_chars=2000)
        if not check.allowed:
            return CustomerAssistantReply(
                response_text=(
                    "I cannot process that request safely. I have flagged this "
                    "conversation so a dealership team member can assist you."
                ),
                escalated_to_staff=True,
                blocked_reason=check.reason_code,
            )

        vehicles, _ = self._inventory.search_public(
            tenant_id=ctx.tenant_id,
            params=InventorySearchParams(body_type=body_type, max_price=max_price, page_size=5),
        )
        if not vehicles:
            reply_text = (
                "No currently available vehicles match those filters. "
                "Would you like me to connect you with dealership staff?"
            )
        else:
            names = ", ".join(
                f"{v.registration_year} {v.make} {v.model_name} (INR {v.asking_price})"
                for v in vehicles
            )
            reply_text = (
                f"Here are verified available vehicles matching your request: {names}. "
                "Final pricing and availability are confirmed by the dealership team."
            )

        return self.finalize_reply(reply_text, vehicles=vehicles)

    @staticmethod
    def finalize_reply(
        draft_text: str,
        *,
        vehicles: list[PublicVehicleListing] | None = None,
    ) -> CustomerAssistantReply:
        """Apply output leak and unapproved-promise checks before returning text."""
        out_check = inspect_customer_facing_response(draft_text)
        if not out_check.allowed:
            return CustomerAssistantReply(
                response_text=(
                    "I cannot confirm discounts, financing approval, or unverified promises. "
                    "Let me connect you with dealership staff for an official quote."
                ),
                vehicles=[],
                escalated_to_staff=True,
                blocked_reason=out_check.reason_code,
            )
        return CustomerAssistantReply(
            response_text=draft_text,
            vehicles=list(vehicles or []),
        )
