from fastapi import FastAPI

app = FastAPI(title="Catalog Service")

products = [
    {"id": 1, "name": "Keyboard", "price": 4990},
    {"id": 2, "name": "Mouse", "price": 2990},
    {"id": 3, "name": "Monitor", "price": 18990},
]

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/catalog/products")
def get_products():
    return products
