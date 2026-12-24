"""Pure deterministic reconciliation engine (docs/phase-01/04-reconciliation-spec.md).

This package has zero imports of FastAPI, SQLAlchemy, pandas, filesystem,
network, or application settings.
"""

from app.engine.pipeline import reconcile
from app.engine.types import (
    Detail,
    EngineConfig,
    EngineConfigError,
    FieldRule,
    Outcome,
    RecordResult,
    Stats,
)

__all__ = [
    "Detail",
    "EngineConfig",
    "EngineConfigError",
    "FieldRule",
    "Outcome",
    "RecordResult",
    "Stats",
    "reconcile",
]
