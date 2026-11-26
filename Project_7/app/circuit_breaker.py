import asyncio
import json
import os

import grpc
import pybreaker
import redis.asyncio as redis

from app.generated import catalog_pb2, catalog_pb2_grpc
from app.observability import circuit_breaker_state


class MetricsListener(pybreaker.CircuitBreakerListener):
    def __init__(self, service_name):
        self.service_name = service_name
        circuit_breaker_state.labels(service=service_name).set(0)

    def state_change(self, cb, old_state, new_state):
        state_map = {"closed": 0, "half-open": 1, "open": 2}
        circuit_breaker_state.labels(service=self.service_name).set(
            state_map.get(new_state.name, 0)
        )


catalog_breaker = pybreaker.CircuitBreaker(
    fail_max=5,
    reset_timeout=30,
    exclude=[ValueError],
    listeners=[MetricsListener("catalog-service")],
)


def _call_catalog_sync(product_id: int):
    channel = grpc.insecure_channel(
        os.getenv("CATALOG_GRPC_HOST", "catalog-service:50051"),
        options=(("grpc.service_config", '{"loadBalancingConfig":[{"round_robin":{}}]}'),)
    )
    try:
        stub = catalog_pb2_grpc.CatalogServiceStub(channel)
        product = stub.GetProduct(
            catalog_pb2.GetProductRequest(id=product_id),
            timeout=5.0
        )
        return {
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "price": product.price,
            "stock": product.stock
        }
    except grpc.RpcError as error:
        if error.code() == grpc.StatusCode.NOT_FOUND:
            raise ValueError("Product not found")
        raise
    finally:
        channel.close()


async def get_product_with_fallback(product_id: int):
    redis_client = redis.from_url(
        os.getenv("REDIS_URL", "redis://redis:6379/0"),
        decode_responses=True
    )
    try:
        try:
            product = await asyncio.to_thread(
                catalog_breaker.call,
                _call_catalog_sync,
                product_id
            )
            await redis_client.setex(
                f"product:fallback:{product_id}",
                300,
                json.dumps(product)
            )
            return product
        except pybreaker.CircuitBreakerError:
            cached = await redis_client.get(f"product:fallback:{product_id}")
            return json.loads(cached) if cached else {
                "id": product_id,
                "error": "service_unavailable",
                "degraded": True
            }
    finally:
        await redis_client.aclose()
