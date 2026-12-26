"""FastAPI dependency for lazy, application-scoped policy runtime creation."""
from __future__ import annotations

from threading import Lock

from fastapi import HTTPException, Request, status

from idatenops.knowledge.runtime import (
    PolicyKnowledgeRuntime,
    build_policy_knowledge_runtime,
)


def get_policy_knowledge_runtime(request: Request) -> PolicyKnowledgeRuntime:
    """Return one knowledge runtime per app, creating it on first use.

    Model loading and Chroma client creation can be expensive. They are not
    performed at module import or during FastAPI startup. The lock prevents two
    first requests from creating separate model and vector-store instances.
    """
    runtime = getattr(request.app.state, "policy_knowledge_runtime", None)
    if runtime is not None:
        return runtime

    lock: Lock = request.app.state.policy_runtime_lock
    with lock:
        runtime = getattr(request.app.state, "policy_knowledge_runtime", None)
        if runtime is None:
            try:
                runtime = build_policy_knowledge_runtime(
                    settings=request.app.state.settings
                )
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "The policy knowledge runtime is unavailable. Check "
                        "the embedding, Chroma and database dependencies."
                    ),
                ) from exc
            request.app.state.policy_knowledge_runtime = runtime
    return runtime
