from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from strawberry.fastapi import GraphQLRouter
from app.db.database import init_db, SessionLocal, engine
from app.graphql.schema import schema
from app.graphql.loaders import create_loaders

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    await engine.dispose()

app = FastAPI(lifespan=lifespan)

async def get_context():
    async with SessionLocal() as session:
        yield {"session": session, **create_loaders(session)}

graphql_router = GraphQLRouter(schema, context_getter=get_context, graphql_ide="graphiql")
app.include_router(graphql_router, prefix="/graphql")

@app.get("/")
async def root():
    return {"message": "Food Delivery GraphQL API", "graphql": "/graphql"}

@app.get("/health")
async def health():
    return {"status": "ok"}
