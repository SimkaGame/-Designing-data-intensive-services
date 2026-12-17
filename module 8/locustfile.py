
from locust import HttpUser, task, between

class ShopUser(HttpUser):
    host = "http://shop.local:8080"
    wait_time = between(0.1, 0.5)

    @task(3)
    def catalog(self):
        self.client.get("/api/catalog/products")

    @task(1)
    def health(self):
        self.client.get("/health")
