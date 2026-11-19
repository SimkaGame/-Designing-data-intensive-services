
import os
import asyncio

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from app.catalog_client import CatalogClient


app = FastAPI(
    title="Highload Shop API Gateway",
    version="1.0.0"
)

USERS_URL = os.getenv(
    "USERS_URL",
    "http://users-service:8001"
)

ORDERS_URL = os.getenv(
    "ORDERS_URL",
    "http://orders-service:8003"
)

CATALOG_GRPC_HOST = os.getenv(
    "CATALOG_GRPC_HOST",
    "catalog-service:50051"
)


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "api-gateway"
    }


async def get_product(catalog, product_id):
    product = await catalog.get_product(product_id)

    if product is None:
        return None

    return {
        "id": product.id,
        "sku": product.sku,
        "name": product.name,
        "price": product.price,
        "stock": product.stock
    }


@app.post("/api/orders", status_code=201)
async def create_order(payload: dict):
    timeout = httpx.Timeout(30.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(
                f"{ORDERS_URL}/orders",
                json=payload
            )
        except httpx.RequestError as error:
            raise HTTPException(
                status_code=502,
                detail=f"Orders service unavailable: {error}"
            )

    return JSONResponse(
        status_code=response.status_code,
        content=response.json()
    )


@app.get("/api/order-details/{order_id}")
async def get_order_details(order_id: int):
    timeout = httpx.Timeout(5.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            order_response = await client.get(
                f"{ORDERS_URL}/orders/{order_id}"
            )
        except httpx.RequestError as error:
            raise HTTPException(
                status_code=502,
                detail=f"Orders service unavailable: {error}"
            )

        if order_response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        if not order_response.is_success:
            raise HTTPException(
                status_code=502,
                detail="Orders service returned an error"
            )

        order = order_response.json()

        try:
            async with CatalogClient(CATALOG_GRPC_HOST) as catalog:
                user_task = client.get(
                    f"{USERS_URL}/users/{order['user_id']}"
                )

                product_tasks = [
                    get_product(catalog, item["product_id"])
                    for item in order.get("items", [])
                ]

                results = await asyncio.gather(
                    user_task,
                    *product_tasks,
                    return_exceptions=True
                )

            user_response = results[0]

            if isinstance(user_response, Exception):
                raise user_response

            if not user_response.is_success:
                user = None
            else:
                user = user_response.json()

            products = []

            for result in results[1:]:
                if isinstance(result, Exception):
                    raise result

                products.append(result)

        except Exception as error:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to aggregate order data: {error}"
            )

        return {
            "order": order,
            "user": user,
            "products": products
        }