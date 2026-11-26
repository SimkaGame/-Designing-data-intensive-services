from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional
import json
import logging
import uuid

from sqlalchemy import text

from app.database import async_session_factory

logger = logging.getLogger(__name__)


class SagaStatus(Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    COMPENSATING = "compensating"
    FAILED = "failed"


@dataclass
class SagaStep:
    name: str
    action: Callable
    compensation: Callable


@dataclass
class SagaResult:
    saga_id: str
    status: SagaStatus
    completed_steps: list[str]
    compensated_steps: list[str]
    error: Optional[str] = None


class OrderSaga:
    def __init__(self, steps: list[SagaStep]):
        self.steps = steps
        self.saga_id = str(uuid.uuid4())

    async def _save(self, status, context, completed, current_step=None, error=None):
        async with async_session_factory() as db:
            await db.execute(text("""
                INSERT INTO sagas (
                    id, type, status, context, completed_steps, current_step, error
                )
                VALUES (
                    :id, 'create_order', :status, CAST(:context AS jsonb),
                    :completed, :current_step, :error
                )
                ON CONFLICT (id) DO UPDATE SET
                    status = EXCLUDED.status,
                    context = EXCLUDED.context,
                    completed_steps = EXCLUDED.completed_steps,
                    current_step = EXCLUDED.current_step,
                    error = EXCLUDED.error,
                    updated_at = NOW()
            """), {
                "id": uuid.UUID(self.saga_id),
                "status": status.value,
                "context": json.dumps(context, default=str),
                "completed": completed,
                "current_step": current_step,
                "error": error
            })
            await db.commit()

    async def execute(self, context: dict) -> SagaResult:
        completed = []
        await self._save(SagaStatus.PENDING, context, completed, current_step="starting")

        for step in self.steps:
            try:
                logger.info("[Saga %s] Executing step: %s", self.saga_id, step.name)
                await self._save(SagaStatus.PENDING, context, completed, current_step=step.name)
                await step.action(context)
                completed.append(step.name)
                await self._save(SagaStatus.PENDING, context, completed, current_step=step.name)
            except Exception as error:
                logger.error("[Saga %s] Step %s failed: %s", self.saga_id, step.name, error)
                await self._save(
                    SagaStatus.COMPENSATING, context, completed,
                    current_step="compensation", error=str(error)
                )
                compensated = await self._compensate(completed, context)
                await self._save(
                    SagaStatus.FAILED, context, completed,
                    current_step="compensation_finished", error=str(error)
                )
                return SagaResult(
                    saga_id=self.saga_id,
                    status=SagaStatus.FAILED,
                    completed_steps=completed,
                    compensated_steps=compensated,
                    error=str(error)
                )

        await self._save(SagaStatus.COMPLETED, context, completed, current_step="completed")
        return SagaResult(
            saga_id=self.saga_id,
            status=SagaStatus.COMPLETED,
            completed_steps=completed,
            compensated_steps=[]
        )

    async def _compensate(self, completed: list[str], context: dict) -> list[str]:
        compensated = []
        steps_by_name = {step.name: step for step in self.steps}
        for step_name in reversed(completed):
            step = steps_by_name[step_name]
            try:
                logger.warning("[Saga %s] Compensating: %s", self.saga_id, step.name)
                await step.compensation(context)
                compensated.append(step.name)
            except Exception:
                logger.exception("[Saga %s] Compensation failed: %s", self.saga_id, step.name)
        return compensated
