
import os
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import async_session_factory, init_db
from app.models import User, Order, OrderItem, Outbox
from app.catalog_client import CatalogClient
from app.saga import OrderSaga, SagaStep


app = FastAPI(
    title="Orders Service",
    version="1.0.0"
)

from app.observability import setup_observability

setup_observability(app, "orders-service")

CATALOG_GRPC_HOST = os.getenv(
    "CATALOG_GRPC_HOST",
    "catalog-service:50051"
)


class OrderItemRequest(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class OrderCreateRequest(BaseModel):
    user_id: int = Field(gt=0)
    items: list[OrderItemRequest] = Field(min_length=1)


@app.on_event("startup")
async def startup():
    await init_db()


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "orders-service"
    }


@app.get("/orders/{order_id}")
async def get_order(order_id: int):
    async with async_session_factory() as db:
        result = await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.id == order_id)
        )

        order = result.scalar_one_or_none()

        if order is None:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        return {
            "id": order.id,
            "user_id": order.user_id,
            "status": order.status,
            "total": str(order.total),
            "created_at": order.created_at,
            "items": [
                {
                    "id": item.id,
                    "product_id": item.product_id,
                    "quantity": item.quantity,
                    "unit_price": str(item.unit_price)
                }
                for item in order.items
            ]
        }


@app.post("/orders", status_code=201)
async def create_order(request: OrderCreateRequest):
    product_ids = [item.product_id for item in request.items]

    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=400,
            detail="Duplicate product IDs are not allowed"
        )

    async with async_session_factory() as db:
        user = await db.get(User, request.user_id)

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="User not found"
            )

    async with CatalogClient(CATALOG_GRPC_HOST) as catalog:
        items_data = []
        total = Decimal("0.00")

        for item in request.items:
            product = await catalog.get_product(item.product_id)

            if product is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Product {item.product_id} not found"
                )

            unit_price = Decimal(product.price)

            items_data.append({
                "product_id": item.product_id,
                "quantity": item.quantity,
                "unit_price": str(unit_price)
            })

            total += unit_price * item.quantity

        saga = None
        steps = []

        context = {
            "user_id": request.user_id,
            "items": items_data,
            "total": str(total),
            "order_id": None
        }

        for item in items_data:
            product_id = item["product_id"]
            quantity = item["quantity"]

            async def reserve_stock(ctx, pid=product_id, qty=quantity):
                result = await catalog.reserve_stock(
                    product_id=pid,
                    quantity=qty,
                    order_id=ctx["reservation_id"]
                )

                if not result.success:
                    raise RuntimeError(
                        f"Stock reservation failed for product {pid}: "
                        f"{result.message}"
                    )

            async def release_stock(ctx, pid=product_id, qty=quantity):
                result = await catalog.release_stock(
                    product_id=pid,
                    quantity=qty,
                    order_id=ctx["reservation_id"]
                )

                if not result.success:
                    raise RuntimeError(
                        f"Stock release failed for product {pid}"
                    )

            steps.append(
                SagaStep(
                    name=f"reserve_stock_{product_id}",
                    action=reserve_stock,
                    compensation=release_stock
                )
            )

        async def save_order(ctx):
            async with async_session_factory() as db:
                async with db.begin():
                    order = Order(
                        user_id=ctx["user_id"],
                        status="pending",
                        total=Decimal(ctx["total"])
                    )

                    db.add(order)
                    await db.flush()

                    for item in ctx["items"]:
                        db.add(
                            OrderItem(
                                order_id=order.id,
                                product_id=item["product_id"],
                                quantity=item["quantity"],
                                unit_price=Decimal(item["unit_price"])
                            )
                        )

                    event_id = f"order-created-{ctx['reservation_id']}"

                    db.add(
                        Outbox(
                            topic="orders",
                            event_id=event_id,
                            payload={
                                "event_type": "OrderCreated",
                                "order_id": order.id,
                                "user_id": ctx["user_id"],
                                "total": ctx["total"],
                                "items": ctx["items"]
                            }
                        )
                    )

                    ctx["order_id"] = order.id

        async def no_compensation(ctx):
            pass

        steps.append(
            SagaStep(
                name="create_order",
                action=save_order,
                compensation=no_compensation
            )
        )

        saga = OrderSaga(steps)
        context["reservation_id"] = str(saga.saga_id)

        result = await saga.execute(context)

    saga_status = (
        result.status.value
        if hasattr(result.status, "value")
        else str(result.status)
    )

    if saga_status != "completed":
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Order creation failed",
                "saga_id": str(result.saga_id),
                "status": saga_status,
                "completed_steps": result.completed_steps,
                "compensated_steps": result.compensated_steps,
                "error": result.error
            }
        )

    return {
        "message": "Order created successfully",
        "order_id": context["order_id"],
        "saga_id": str(result.saga_id),
        "status": "pending",
        "total": str(total)
    }