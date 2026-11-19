
import asyncio
import uuid

from app.catalog_client import CatalogClient


async def main():
    order_id = str(uuid.uuid4())

    async with CatalogClient("localhost:50051") as catalog:
        before = await catalog.get_product(1)
        print("Остаток до теста:", before.stock)

        first = await catalog.reserve_stock(1, 1, order_id)
        second = await catalog.reserve_stock(1, 1, order_id)

        after_reserve = await catalog.get_product(1)

        print("Первое резервирование:", first.success, first.message)
        print("Повторное резервирование:", second.success, second.message)
        print("Остаток после резервирования:", after_reserve.stock)

        first_release = await catalog.release_stock(1, 1, order_id)
        second_release = await catalog.release_stock(1, 1, order_id)

        after_release = await catalog.get_product(1)

        print("Первый возврат:", first_release.success)
        print("Повторный возврат:", second_release.success)
        print("Остаток после возврата:", after_release.stock)

        assert first.success
        assert second.success
        assert after_reserve.stock == before.stock - 1
        assert first_release.success
        assert second_release.success
        assert after_release.stock == before.stock

        print("ТЕСТ ПРОЙДЕН")


asyncio.run(main())