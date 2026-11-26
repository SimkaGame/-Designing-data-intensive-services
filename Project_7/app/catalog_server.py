import asyncio
import logging
import time

import grpc
from grpc import aio
from prometheus_client import Counter, Histogram, start_http_server
from sqlalchemy import select

from app.database import async_session_factory, init_db
from app.models import Product
from app.generated import catalog_pb2, catalog_pb2_grpc

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

catalog_requests_total = Counter(
    "catalog_grpc_requests_total", "Total catalog gRPC requests", ["method", "status"]
)
catalog_request_duration = Histogram(
    "catalog_grpc_request_duration_seconds", "Catalog gRPC request duration", ["method"]
)


class CatalogServicer(catalog_pb2_grpc.CatalogServiceServicer):
    async def GetProduct(self, request, context):
        started = time.monotonic()
        try:
            async with async_session_factory() as db:
                product = await db.get(Product, request.id)
                if product is None:
                    catalog_requests_total.labels("GetProduct", "not_found").inc()
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Product not found")
                catalog_requests_total.labels("GetProduct", "ok").inc()
                return catalog_pb2.Product(
                    id=product.id, sku=str(product.sku), name=product.name,
                    price=str(product.price), stock=product.stock
                )
        except Exception:
            catalog_requests_total.labels("GetProduct", "error").inc()
            raise
        finally:
            catalog_request_duration.labels("GetProduct").observe(time.monotonic() - started)

    async def ListProducts(self, request, context):
        started = time.monotonic()
        try:
            limit = min(max(request.limit or 100, 1), 500)
            offset = max(request.offset, 0)
            async with async_session_factory() as db:
                result = await db.execute(select(Product).limit(limit).offset(offset))
                products = result.scalars().all()
                catalog_requests_total.labels("ListProducts", "ok").inc()
                return catalog_pb2.ListProductsResponse(
                    products=[
                        catalog_pb2.Product(
                            id=p.id, sku=str(p.sku), name=p.name,
                            price=str(p.price), stock=p.stock
                        ) for p in products
                    ],
                    total=len(products),
                )
        except Exception:
            catalog_requests_total.labels("ListProducts", "error").inc()
            raise
        finally:
            catalog_request_duration.labels("ListProducts").observe(time.monotonic() - started)

    async def ReserveStock(self, request, context):
        if request.quantity <= 0:
            return catalog_pb2.ReserveStockResponse(success=False, message="Quantity must be positive")
        async with async_session_factory() as db:
            async with db.begin():
                product = await db.get(Product, request.product_id, with_for_update=True)
                if product is None:
                    return catalog_pb2.ReserveStockResponse(success=False, message="Product not found")
                if product.stock < request.quantity:
                    return catalog_pb2.ReserveStockResponse(success=False, message="Insufficient stock")
                product.stock -= request.quantity
        return catalog_pb2.ReserveStockResponse(success=True, message=f"Reserved {request.quantity}")

    async def ReleaseStock(self, request, context):
        if request.quantity <= 0:
            return catalog_pb2.ReleaseStockResponse(success=False)
        async with async_session_factory() as db:
            async with db.begin():
                product = await db.get(Product, request.product_id, with_for_update=True)
                if product is not None:
                    product.stock += request.quantity
        return catalog_pb2.ReleaseStockResponse(success=True)


async def serve():
    await init_db()
    start_http_server(8002)
    server = aio.server()
    catalog_pb2_grpc.add_CatalogServiceServicer_to_server(CatalogServicer(), server)
    server.add_insecure_port("[::]:50051")
    await server.start()
    logger.info("gRPC catalog service listening on :50051")
    await server.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(serve())
