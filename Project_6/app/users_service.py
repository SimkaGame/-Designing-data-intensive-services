from fastapi import FastAPI, HTTPException

from app.database import async_session_factory
from app.models import User

app = FastAPI(
    title="Users Service",
    version="1.0.0"
)


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "users-service"
    }


@app.get("/users/{user_id}")
async def get_user(user_id: int):
    async with async_session_factory() as db:
        user = await db.get(User, user_id)

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="User not found"
            )

        return {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "created_at": user.created_at
        }