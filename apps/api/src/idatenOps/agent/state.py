"""Compatibility import for the privacy-safe Agent Savitar graph state."""
from idatenops.agent.checkpoint_state import (
    ActivityEvidenceReference,
    SavitarCheckpointState,
)

SavitarState = SavitarCheckpointState

__all__ = ["ActivityEvidenceReference", "SavitarCheckpointState", "SavitarState"]
