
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
    """Saga для оформления заказа."""

    def __init__(self, steps: list[SagaStep]):
        self.steps = steps
        self.saga_id = str(uuid.uuid4())

    async def _save(
        self,
        status: SagaStatus,
        context: dict,
        completed: list[str],
        current_step: Optional[str] = None,
        error: Optional[str] = None
    ):
        async with async_session_factory() as db:
            await db.execute(
                text("""
                    INSERT INTO sagas (
                        id,
                        type,
                        status,
                        context,
                        completed_steps,
                        current_step,
                        error
                    )
                    VALUES (
                        :id,
                        'create_order',
                        :status,
                        CAST(:context AS jsonb),
                        :completed,
                        :current_step,
                        :error
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        status = EXCLUDED.status,
                        context = EXCLUDED.context,
                        completed_steps = EXCLUDED.completed_steps,
                        current_step = EXCLUDED.current_step,
                        error = EXCLUDED.error,
                        updated_at = NOW()
                """),
                {
                    "id": self.saga_id,
                    "status": status.value,
                    "context": json.dumps(context, default=str),
                    "completed": completed,
                    "current_step": current_step,
                    "error": error
                }
            )
            await db.commit()

    async def execute(self, context: dict) -> SagaResult:
        completed = []

        await self._save(
            SagaStatus.PENDING,
            context,
            completed,
            current_step="starting"
        )

        for step in self.steps:
            try:
                logger.info(
                    "[Saga %s] Executing step: %s",
                    self.saga_id,
                    step.name
                )

                await self._save(
                    SagaStatus.PENDING,
                    context,
                    completed,
                    current_step=step.name
                )

                await step.action(context)
                completed.append(step.name)

                await self._save(
                    SagaStatus.PENDING,
                    context,
                    completed,
                    current_step=step.name
                )

                logger.info(
                    "[Saga %s] Step %s completed",
                    self.saga_id,
                    step.name
                )

            except Exception as error:
                logger.error(
                    "[Saga %s] Step %s failed: %s",
                    self.saga_id,
                    step.name,
                    error
                )

                await self._save(
                    SagaStatus.COMPENSATING,
                    context,
                    completed,
                    current_step="compensation",
                    error=str(error)
                )

                compensated = await self._compensate(
                    completed,
                    context
                )

                compensation_failed = (
                    len(compensated) != len(completed)
                )

                final_status = (
                    SagaStatus.FAILED
                    if compensation_failed
                    else SagaStatus.FAILED
                )

                await self._save(
                    final_status,
                    context,
                    completed,
                    current_step="compensation_finished",
                    error=str(error)
                )

                return SagaResult(
                    saga_id=self.saga_id,
                    status=final_status,
                    completed_steps=completed,
                    compensated_steps=compensated,
                    error=str(error)
                )

        await self._save(
            SagaStatus.COMPLETED,
            context,
            completed,
            current_step="completed"
        )

        return SagaResult(
            saga_id=self.saga_id,
            status=SagaStatus.COMPLETED,
            completed_steps=completed,
            compensated_steps=[]
        )

    async def _compensate(
        self,
        completed: list[str],
        context: dict
    ) -> list[str]:
        compensated = []
        failed = []

        steps_by_name = {
            step.name: step
            for step in self.steps
        }

        for step_name in reversed(completed):
            step = steps_by_name[step_name]

            try:
                logger.warning(
                    "[Saga %s] Compensating: %s",
                    self.saga_id,
                    step.name
                )

                await step.compensation(context)
                compensated.append(step.name)

            except Exception as error:
                failed.append(step.name)

                logger.critical(
                    "[Saga %s] Compensation of %s failed: %s",
                    self.saga_id,
                    step.name,
                    error
                )

        return compensated


async def create_order_saga(
    order_data: dict,
    catalog_client,
    payment_client
):
    context = {
        "order_id": str(uuid.uuid4()),
        "product_id": order_data["product_id"],
        "quantity": order_data["quantity"],
        "amount": order_data["amount"],
        "user_id": order_data["user_id"],
    }

    async def reserve_stock(ctx):
        result = await catalog_client.reserve_stock(
            product_id=ctx["product_id"],
            quantity=ctx["quantity"],
            order_id=ctx["order_id"],
        )

        if not result.success:
            raise Exception(
                f"Stock reservation failed: {result.message}"
            )

    async def release_stock(ctx):
        result = await catalog_client.release_stock(
            product_id=ctx["product_id"],
            quantity=ctx["quantity"],
            order_id=ctx["order_id"],
        )

        if not result.success:
            raise Exception("Stock release failed")

    async def charge_payment(ctx):
        result = await payment_client.charge(
            user_id=ctx["user_id"],
            amount=ctx["amount"],
            idempotency_key=ctx["order_id"],
        )

        if not result.success:
            raise Exception(f"Payment failed: {result.message}")

    async def refund_payment(ctx):
        await payment_client.refund(
            idempotency_key=ctx["order_id"],
        )

    saga = OrderSaga([
        SagaStep("reserve_stock", reserve_stock, release_stock),
        SagaStep("charge_payment", charge_payment, refund_payment),
    ])

    return await saga.execute(context)