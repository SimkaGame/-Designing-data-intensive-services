import os
import asyncio

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from tenacity import retry, stop_after_attempt, wait_exponential_jitter, retry_if_exception_type

from app.catalog_client import CatalogClient
from app.circuit_breaker import get_product_with_fallback


app = FastAPI(
    title="Highload Shop API Gateway",
    version="1.0.0"
)

from app.observability import setup_observability

setup_observability(app, "api-gateway")

USERS_URL = os.getenv("USERS_URL", "http://users-service:8001")
ORDERS_URL = os.getenv("ORDERS_URL", "http://orders-service:8003")
CATALOG_GRPC_HOST = os.getenv("CATALOG_GRPC_HOST", "catalog-service:50051")


@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential_jitter(initial=0.5, max=10),
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
    reraise=True,
)
async def get_with_retry(client, url):
    return await client.get(url)


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "api-gateway"}


@app.get("/api/catalog/products")
async def list_catalog_products(limit: int = 100, offset: int = 0):
    try:
        async with CatalogClient(CATALOG_GRPC_HOST) as catalog:
            result = await catalog.list_products(limit=limit, offset=offset)
            return {
                "products": [
                    {
                        "id": item.id,
                        "sku": item.sku,
                        "name": item.name,
                        "price": item.price,
                        "stock": item.stock
                    }
                    for item in result.products
                ],
                "total": result.total
            }
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Catalog service unavailable: {error}")


@app.post("/api/orders", status_code=201)
async def create_order(payload: dict):
    timeout = httpx.Timeout(30.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(f"{ORDERS_URL}/orders", json=payload)
        except httpx.RequestError as error:
            raise HTTPException(status_code=502, detail=f"Orders service unavailable: {error}")

    return JSONResponse(status_code=response.status_code, content=response.json())


async def get_product(catalog, product_id):
    product = await get_product_with_fallback(product_id)
    if product is None:
        return None
    return product


@app.get("/api/order-details/{order_id}")
async def get_order_details(order_id: int):
    timeout = httpx.Timeout(5.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            order_response = await get_with_retry(client, f"{ORDERS_URL}/orders/{order_id}")
        except httpx.RequestError as error:
            raise HTTPException(status_code=502, detail=f"Orders service unavailable: {error}")

        if order_response.status_code == 404:
            raise HTTPException(status_code=404, detail="Order not found")
        if not order_response.is_success:
            raise HTTPException(status_code=502, detail="Orders service returned an error")

        order = order_response.json()

        try:
            user_task = get_with_retry(client, f"{USERS_URL}/users/{order['user_id']}")
            product_tasks = [
                get_product(None, item["product_id"])
                for item in order.get("items", [])
            ]
            results = await asyncio.gather(user_task, *product_tasks, return_exceptions=True)

            user_response = results[0]
            if isinstance(user_response, Exception):
                raise user_response
            user = user_response.json() if user_response.is_success else None

            products = []
            for result in results[1:]:
                if isinstance(result, Exception):
                    raise result
                products.append(result)

        except Exception as error:
            raise HTTPException(status_code=502, detail=f"Failed to aggregate order data: {error}")

        return {"order": order, "user": user, "products": products}
