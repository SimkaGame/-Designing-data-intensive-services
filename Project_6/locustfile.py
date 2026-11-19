
from locust import HttpUser, task, between


class ShopUser(HttpUser):
    wait_time = between(1, 3)

    @task(8)
    def get_order_details(self):
        with self.client.get(
            "/api/order-details/4",
            name="/api/order-details/{order_id}",
            catch_response=True
        ) as response:
            if response.status_code != 200:
                response.failure(
                    f"Unexpected status: {response.status_code}"
                )
                return

            try:
                data = response.json()

                if not all(key in data for key in ("order", "user", "products")):
                    response.failure("Invalid aggregated response")
                    return

                if data["order"]["id"] != 4:
                    response.failure("Unexpected order ID")
                    return

                response.success()

            except (ValueError, KeyError, TypeError) as error:
                response.failure(f"Invalid response: {error}")

    @task(2)
    def health_check(self):
        with self.client.get(
            "/health",
            name="/health",
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(
                    f"Unexpected status: {response.status_code}"
                )