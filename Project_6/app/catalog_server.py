
import asyncio
import grpc

from sqlalchemy import select, text

from app.database import async_session_factory
from app.models import Product
from app.generated import catalog_pb2, catalog_pb2_grpc


class CatalogServicer(catalog_pb2_grpc.CatalogServiceServicer):

    async def GetProduct(self, request, context):
        async with async_session_factory() as db:
            product = await db.get(Product, request.id)

            if product is None:
                await context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "Product not found"
                )

            return catalog_pb2.Product(
                id=product.id,
                sku=product.sku,
                name=product.name,
                price=str(product.price),
                stock=product.stock
            )

    async def ListProducts(self, request, context):
        async with async_session_factory() as db:
            result = await db.execute(
                select(Product)
                .limit(request.limit if request.limit > 0 else 100)
                .offset(max(request.offset, 0))
            )

            products = result.scalars().all()

            return catalog_pb2.ListProductsResponse(
                products=[
                    catalog_pb2.Product(
                        id=p.id,
                        sku=p.sku,
                        name=p.name,
                        price=str(p.price),
                        stock=p.stock
                    )
                    for p in products
                ],
                total=len(products)
            )

    async def ReserveStock(self, request, context):
        if not request.order_id or request.quantity <= 0:
            return catalog_pb2.ReserveStockResponse(
                success=False,
                message="Invalid order_id or quantity"
            )

        async with async_session_factory() as db:
            async with db.begin():
                result = await db.execute(
                    select(Product)
                    .where(Product.id == request.product_id)
                    .with_for_update()
                )
                product = result.scalar_one_or_none()

                if product is None:
                    return catalog_pb2.ReserveStockResponse(
                        success=False,
                        message="Product not found"
                    )

                reservation = await db.execute(
                    text("""
                        SELECT quantity, status
                        FROM stock_reservations
                        WHERE order_id = :order_id
                          AND product_id = :product_id
                        FOR UPDATE
                    """),
                    {
                        "order_id": request.order_id,
                        "product_id": request.product_id
                    }
                )

                existing = reservation.mappings().first()

                if existing is not None:
                    if (
                        existing["status"] == "reserved"
                        and existing["quantity"] == request.quantity
                    ):
                        return catalog_pb2.ReserveStockResponse(
                            success=True,
                            message="Stock already reserved"
                        )

                    return catalog_pb2.ReserveStockResponse(
                        success=False,
                        message="Reservation already exists with different state or quantity"
                    )

                if product.stock < request.quantity:
                    return catalog_pb2.ReserveStockResponse(
                        success=False,
                        message="Insufficient stock"
                    )

                product.stock -= request.quantity

                await db.execute(
                    text("""
                        INSERT INTO stock_reservations (
                            order_id,
                            product_id,
                            quantity,
                            status
                        )
                        VALUES (
                            :order_id,
                            :product_id,
                            :quantity,
                            'reserved'
                        )
                    """),
                    {
                        "order_id": request.order_id,
                        "product_id": request.product_id,
                        "quantity": request.quantity
                    }
                )

            return catalog_pb2.ReserveStockResponse(
                success=True,
                message=f"Reserved {request.quantity}"
            )

    async def ReleaseStock(self, request, context):
        if not request.order_id:
            return catalog_pb2.ReleaseStockResponse(success=False)

        async with async_session_factory() as db:
            async with db.begin():
                result = await db.execute(
                    select(Product)
                    .where(Product.id == request.product_id)
                    .with_for_update()
                )
                product = result.scalar_one_or_none()

                if product is None:
                    return catalog_pb2.ReleaseStockResponse(success=False)

                reservation = await db.execute(
                    text("""
                        SELECT quantity, status
                        FROM stock_reservations
                        WHERE order_id = :order_id
                          AND product_id = :product_id
                        FOR UPDATE
                    """),
                    {
                        "order_id": request.order_id,
                        "product_id": request.product_id
                    }
                )

                existing = reservation.mappings().first()

                if existing is None:
                    return catalog_pb2.ReleaseStockResponse(success=False)

                if existing["status"] == "released":
                    return catalog_pb2.ReleaseStockResponse(success=True)

                if (
                    request.quantity > 0
                    and request.quantity != existing["quantity"]
                ):
                    return catalog_pb2.ReleaseStockResponse(success=False)

                product.stock += existing["quantity"]

                await db.execute(
                    text("""
                        UPDATE stock_reservations
                        SET status = 'released',
                            released_at = NOW()
                        WHERE order_id = :order_id
                          AND product_id = :product_id
                    """),
                    {
                        "order_id": request.order_id,
                        "product_id": request.product_id
                    }
                )

            return catalog_pb2.ReleaseStockResponse(success=True)


async def serve():
    server = grpc.aio.server()

    catalog_pb2_grpc.add_CatalogServiceServicer_to_server(
        CatalogServicer(),
        server
    )

    server.add_insecure_port("[::]:50051")
    await server.start()

    print("gRPC catalog service listening on :50051")

    await server.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(serve())