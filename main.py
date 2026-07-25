from fastapi import FastAPI
from app.api.routes import auth, searches, analyses, users

app = FastAPI(title="Prospect IA", version="1.0.0")

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(searches.router, prefix="/searches", tags=["searches"])
app.include_router(analyses.router, prefix="/analyses", tags=["analyses"])
app.include_router(users.router, prefix="/users", tags=["users"])


@app.get("/")
def root():
    return {"message": "Prospect IA API"}