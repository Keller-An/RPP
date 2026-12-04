from pathlib import Path

ROOT = Path(".")
FILES = {
"requirements.txt": """fastapi
uvicorn[standard]
strawberry-graphql
sqlalchemy>=2.0
asyncpg
python-dotenv
pytest
pytest-asyncio
httpx
aiosqlite
""",
".env": """DATABASE_URL=postgresql+asyncpg://postgres:postgres@postgres:5432/food_delivery
""",
".gitignore": """__pycache__/
*.pyc
.env
.pytest_cache/
.venv/
venv/
.idea/
.vscode/
""",
"app/__init__.py": "",
"app/config.py": """import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/food_delivery",
)
""",
"app/db/__init__.py": "",
"app/db/database.py": """from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config import DATABASE_URL

engine = create_async_engine(DATABASE_URL, echo=True)

class Base(DeclarativeBase):
    pass

SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

async def init_db():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
""",
"app/db/models.py": """from datetime import datetime
from sqlalchemy import String, Integer, Float, ForeignKey, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

class RestaurantModel(Base):
    __tablename__ = "restaurants"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str] = mapped_column(String(200), nullable=False)

class DishModel(Base):
    __tablename__ = "dishes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)

class OrderModel(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    total: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

class OrderItemModel(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
""",
"app/db/queries.py": """from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import RestaurantModel, DishModel, OrderModel, OrderItemModel

async def get_restaurant(session: AsyncSession, id: int):
    return await session.get(RestaurantModel, id)

async def get_dish(session: AsyncSession, id: int):
    return await session.get(DishModel, id)

async def get_order(session: AsyncSession, id: int):
    result = await session.execute(
        select(OrderModel).where(OrderModel.id == id).execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()

async def get_items(session: AsyncSession, order_id: int):
    result = await session.execute(select(OrderItemModel).where(OrderItemModel.order_id == order_id))
    return result.scalars().all()

async def get_restaurants(session: AsyncSession, ids: list[int]):
    if not ids:
        return {}
    result = await session.execute(select(RestaurantModel).where(RestaurantModel.id.in_(ids)))
    return {obj.id: obj for obj in result.scalars().all()}

async def get_dishes(session: AsyncSession, ids: list[int]):
    if not ids:
        return {}
    result = await session.execute(select(DishModel).where(DishModel.id.in_(ids)))
    return {obj.id: obj for obj in result.scalars().all()}

async def get_items_by_orders(session: AsyncSession, order_ids: list[int]):
    if not order_ids:
        return {}
    result = await session.execute(select(OrderItemModel).where(OrderItemModel.order_id.in_(order_ids)))
    grouped = {order_id: [] for order_id in order_ids}
    for item in result.scalars().all():
        grouped[item.order_id].append(item)
    return grouped

async def list_orders(session: AsyncSession, status: str | None = None):
    query = select(OrderModel)
    if status is not None:
        query = query.where(OrderModel.status == status)
    query = query.order_by(OrderModel.created_at.desc())
    result = await session.execute(query)
    return result.scalars().all()

async def list_restaurants(session: AsyncSession):
    result = await session.execute(select(RestaurantModel))
    return result.scalars().all()

async def get_dishes_by_restaurant(session: AsyncSession, restaurant_id: int):
    result = await session.execute(select(DishModel).where(DishModel.restaurant_id == restaurant_id))
    return result.scalars().all()
""",
"app/events/__init__.py": "",
"app/events/bus.py": """import asyncio
from dataclasses import dataclass

@dataclass
class OrderStatusChanged:
    order_id: int
    status: str

subscribers: dict[int, list[asyncio.Queue]] = {}

def subscribe(order_id: int) -> asyncio.Queue:
    queue = asyncio.Queue()
    subscribers.setdefault(order_id, []).append(queue)
    return queue

def unsubscribe(order_id: int, queue: asyncio.Queue):
    queues = subscribers.get(order_id, [])
    if queue in queues:
        queues.remove(queue)
    if not queues:
        subscribers.pop(order_id, None)

def publish(event: OrderStatusChanged):
    for queue in list(subscribers.get(event.order_id, [])):
        queue.put_nowait(event)
""",
"app/services/__init__.py": "",
"app/services/orders.py": """from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import OrderModel, OrderItemModel
from app.db.queries import get_order, get_dish, get_restaurant
from app.events.bus import OrderStatusChanged, publish

class NotFound(Exception):
    pass

class TransitionNotAllowed(Exception):
    pass

class OrderValidationError(Exception):
    pass

async def create_order(session: AsyncSession, restaurant_id: int, customer_name: str,
                       delivery_address: str, items: list[dict]):
    if not customer_name.strip():
        raise OrderValidationError("Имя клиента не может быть пустым")
    if not delivery_address.strip():
        raise OrderValidationError("Адрес доставки не может быть пустым")
    if not 1 <= len(items) <= 10:
        raise OrderValidationError("Заказ должен содержать от 1 до 10 позиций")
    restaurant = await get_restaurant(session, restaurant_id)
    if restaurant is None:
        raise NotFound(f"Ресторан с ID {restaurant_id} не найден")

    total = 0.0
    prepared = []
    for item in items:
        dish = await get_dish(session, item["dish_id"])
        if dish is None:
            raise NotFound(f"Блюдо с ID {item['dish_id']} не найдено")
        if dish.restaurant_id != restaurant_id:
            raise OrderValidationError("Все блюда должны принадлежать выбранному ресторану")
        qty = item["quantity"]
        if not 1 <= qty <= 20:
            raise OrderValidationError("Количество блюда должно быть от 1 до 20")
        prepared.append({"dish_id": dish.id, "quantity": qty, "price": dish.price})
        total += dish.price * qty

    order = OrderModel(
        restaurant_id=restaurant_id,
        customer_name=customer_name,
        delivery_address=delivery_address,
        status="CREATED",
        total=round(total, 2),
    )
    session.add(order)
    await session.flush()
    for item in prepared:
        session.add(OrderItemModel(order_id=order.id, **item))
    await session.commit()
    await session.refresh(order)
    return order

async def change_status(session: AsyncSession, order_id: int, expected_status: str, new_status: str):
    order = await get_order(session, order_id)
    if order is None:
        raise NotFound(f"Заказ с ID {order_id} не найден")
    if order.status != expected_status:
        raise TransitionNotAllowed(f"Недопустимый переход из состояния {order.status}")
    order.status = new_status
    await session.commit()
    await session.refresh(order)
    publish(OrderStatusChanged(order_id=order.id, status=order.status))
    return order

async def accept(session: AsyncSession, order_id: int):
    return await change_status(session, order_id, "CREATED", "ACCEPTED")

async def mark_ready(session: AsyncSession, order_id: int):
    return await change_status(session, order_id, "ACCEPTED", "READY")

async def mark_delivered(session: AsyncSession, order_id: int):
    return await change_status(session, order_id, "READY", "DELIVERED")

async def cancel(session: AsyncSession, order_id: int, reason: str):
    if not 3 <= len(reason.strip()) <= 200:
        raise OrderValidationError("Причина отмены должна содержать от 3 до 200 символов")
    order = await get_order(session, order_id)
    if order is None:
        raise NotFound(f"Заказ с ID {order_id} не найден")
    if order.status not in ("CREATED", "ACCEPTED"):
        raise TransitionNotAllowed(f"Недопустимая отмена из состояния {order.status}")
    order.status = "CANCELLED"
    order.cancel_reason = reason.strip()
    await session.commit()
    await session.refresh(order)
    publish(OrderStatusChanged(order_id=order.id, status=order.status))
    return order
""",
"app/graphql/__init__.py": "",
"app/graphql/loaders.py": """from strawberry.dataloader import DataLoader
from app.db.queries import get_restaurants, get_dishes, get_items_by_orders

def create_loaders(session):
    async def load_restaurants(ids):
        data = await get_restaurants(session, ids)
        return [data.get(key) for key in ids]
    async def load_dishes(ids):
        data = await get_dishes(session, ids)
        return [data.get(key) for key in ids]
    async def load_items(ids):
        data = await get_items_by_orders(session, ids)
        return [data.get(key, []) for key in ids]
    return {
        "restaurant_loader": DataLoader(load_fn=load_restaurants),
        "dish_loader": DataLoader(load_fn=load_dishes),
        "items_loader": DataLoader(load_fn=load_items),
    }
""",
"app/graphql/schema.py": """from enum import Enum
import strawberry
from strawberry.types import Info
from graphql import GraphQLError
from app.db.queries import get_order, list_orders, list_restaurants, get_dishes_by_restaurant
from app.services.orders import create_order, accept, mark_ready, mark_delivered, cancel, NotFound, TransitionNotAllowed, OrderValidationError
from app.events.bus import subscribe, unsubscribe

def gql_error(exc: Exception):
    if isinstance(exc, NotFound):
        code = "NOT_FOUND"
    elif isinstance(exc, TransitionNotAllowed):
        code = "TRANSITION_NOT_ALLOWED"
    elif isinstance(exc, OrderValidationError):
        code = "VALIDATION_ERROR"
    else:
        code = "INTERNAL_ERROR"
    return GraphQLError(str(exc), extensions={"code": code})

@strawberry.enum
class OrderStatus(Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"

@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self, info: Info) -> list["Dish"]:
        return await get_dishes_by_restaurant(info.context["session"], int(self.id))

@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: float
    restaurant_id: int

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant | None:
        return await info.context["restaurant_loader"].load(self.restaurant_id)

@strawberry.type
class OrderItem:
    dish_id: int
    quantity: int
    price: float

    @strawberry.field
    async def dish(self, info: Info) -> Dish | None:
        return await info.context["dish_loader"].load(self.dish_id)

    @strawberry.field
    def amount(self) -> float:
        return round(self.price * self.quantity, 2)

@strawberry.type
class Order:
    id: strawberry.ID
    total: float
    created_at: strawberry.datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: int

    status: OrderStatus = strawberry.field(resolver=lambda root: OrderStatus(root.status))

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant | None:
        return await info.context["restaurant_loader"].load(self.restaurant_id)

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:
        return await info.context["items_loader"].load(int(self.id))

@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int

@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]

@strawberry.type
class Query:
    @strawberry.field
    async def order(self, info: Info, id: strawberry.ID) -> Order | None:
        return await get_order(info.context["session"], int(id))

    @strawberry.field
    async def orders(self, info: Info, status: OrderStatus | None = None) -> list[Order]:
        return await list_orders(info.context["session"], status.value if status else None)

    @strawberry.field
    async def restaurants(self, info: Info) -> list[Restaurant]:
        return await list_restaurants(info.context["session"])

@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, info: Info, input: CreateOrderInput) -> Order:
        try:
            return await create_order(info.context["session"], int(input.restaurant_id),
                input.customer_name, input.delivery_address,
                [{"dish_id": int(item.dish_id), "quantity": item.quantity} for item in input.items])
        except (NotFound, TransitionNotAllowed, OrderValidationError) as exc:
            raise gql_error(exc)

    @strawberry.mutation
    async def accept_order(self, info: Info, id: strawberry.ID) -> Order:
        try:
            return await accept(info.context["session"], int(id))
        except (NotFound, TransitionNotAllowed, OrderValidationError) as exc:
            raise gql_error(exc)

    @strawberry.mutation
    async def mark_order_ready(self, info: Info, id: strawberry.ID) -> Order:
        try:
            return await mark_ready(info.context["session"], int(id))
        except (NotFound, TransitionNotAllowed, OrderValidationError) as exc:
            raise gql_error(exc)

    @strawberry.mutation
    async def mark_order_delivered(self, info: Info, id: strawberry.ID) -> Order:
        try:
            return await mark_delivered(info.context["session"], int(id))
        except (NotFound, TransitionNotAllowed, OrderValidationError) as exc:
            raise gql_error(exc)

    @strawberry.mutation
    async def cancel_order(self, info: Info, id: strawberry.ID, reason: str) -> Order:
        try:
            return await cancel(info.context["session"], int(id), reason)
        except (NotFound, TransitionNotAllowed, OrderValidationError) as exc:
            raise gql_error(exc)

@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(self, info: Info, order_id: strawberry.ID):
        oid = int(order_id)
        order = await get_order(info.context["session"], oid)
        if order is None:
            raise GraphQLError(f"Заказ с ID {oid} не найден", extensions={"code": "NOT_FOUND"})
        queue = subscribe(oid)
        try:
            yield order
            if order.status in ("DELIVERED", "CANCELLED"):
                return
            while True:
                event = await queue.get()
                order = await get_order(info.context["session"], oid)
                if order is None:
                    return
                yield order
                if event.status in ("DELIVERED", "CANCELLED"):
                    return
        finally:
            unsubscribe(oid, queue)

schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
""",
"app/main.py": """from contextlib import asynccontextmanager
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

graphql_router = GraphQLRouter(schema, context_getter=Depends(get_context), graphiql=True)
app.include_router(graphql_router, prefix="/graphql")

@app.get("/")
async def root():
    return {"message": "Food Delivery GraphQL API", "graphql": "/graphql"}

@app.get("/health")
async def health():
    return {"status": "ok"}
""",
"app/seed.py": """import asyncio
import random
from datetime import datetime, timedelta
from app.db.database import SessionLocal, init_db
from app.db.models import RestaurantModel, DishModel, OrderModel, OrderItemModel

async def seed():
    await init_db()
    async with SessionLocal() as session:
        from sqlalchemy import select
        exists = await session.execute(select(RestaurantModel.id).limit(1))
        if exists.scalar_one_or_none() is not None:
            print("База уже содержит данные — повторное заполнение пропущено.")
            return

        restaurants = [RestaurantModel(name=f"Ресторан {n}", address=f"Улица Примерная, дом {n}") for n in range(1, 6)]
        session.add_all(restaurants)
        await session.flush()
        dishes = []
        for restaurant in restaurants:
            for n in range(1, 11):
                dish = DishModel(restaurant_id=restaurant.id, name=f"Блюдо {n} ресторана {restaurant.id}", price=100 + n * 50)
                session.add(dish)
                dishes.append(dish)
        await session.flush()

        statuses = ["CREATED", "ACCEPTED", "READY", "DELIVERED", "CANCELLED"]
        for n in range(1, 101):
            restaurant = random.choice(restaurants)
            options = [d for d in dishes if d.restaurant_id == restaurant.id]
            status = statuses[(n - 1) % len(statuses)]
            order = OrderModel(restaurant_id=restaurant.id, customer_name=f"Клиент {n}",
                delivery_address=f"Адрес доставки {n}", status=status,
                cancel_reason="Отмена тестового заказа" if status == "CANCELLED" else None,
                total=0, created_at=datetime.utcnow() - timedelta(minutes=n * 10))
            session.add(order)
            await session.flush()
            total = 0
            for dish in random.sample(options, random.randint(1, 3)):
                quantity = random.randint(1, 3)
                session.add(OrderItemModel(order_id=order.id, dish_id=dish.id, quantity=quantity, price=dish.price))
                total += dish.price * quantity
            order.total = round(total, 2)
        await session.commit()
    print("Тестовые данные добавлены: 5 ресторанов, 50 блюд, 100 заказов.")

if __name__ == "__main__":
    asyncio.run(seed())
""",
"tests/__init__.py": "",
"pytest.ini": "[pytest]\nasyncio_mode = auto\n",
"tests/test_services.py": """import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.db.database import Base
from app.db.models import RestaurantModel, DishModel, OrderModel
from app.services.orders import accept, mark_ready, mark_delivered, cancel, NotFound, TransitionNotAllowed, OrderValidationError

@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    TestSession = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with TestSession() as db:
        restaurant = RestaurantModel(id=1, name="Test Restaurant", address="Test Street")
        db.add(restaurant)
        await db.flush()
        db.add(DishModel(id=1, restaurant_id=1, name="Test Dish", price=100.0))
        db.add(OrderModel(id=1, restaurant_id=1, customer_name="Test", delivery_address="Address", status="CREATED", total=100))
        db.add(OrderModel(id=2, restaurant_id=1, customer_name="Test2", delivery_address="Address", status="CANCELLED", total=0))
        await db.commit()
        yield db
    await engine.dispose()

@pytest.mark.asyncio
async def test_order_lifecycle(session):
    order = await accept(session, 1)
    assert order.status == "ACCEPTED"
    order = await mark_ready(session, 1)
    assert order.status == "READY"
    order = await mark_delivered(session, 1)
    assert order.status == "DELIVERED"

@pytest.mark.asyncio
async def test_cancel_order(session):
    order = await cancel(session, 1, "Customer requested cancellation")
    assert order.status == "CANCELLED"
    assert order.cancel_reason == "Customer requested cancellation"

@pytest.mark.asyncio
async def test_invalid_transition(session):
    with pytest.raises(TransitionNotAllowed):
        await accept(session, 2)

@pytest.mark.asyncio
async def test_order_not_found(session):
    with pytest.raises(NotFound):
        await accept(session, 99999)

@pytest.mark.asyncio
async def test_invalid_cancel_reason(session):
    with pytest.raises(OrderValidationError):
        await cancel(session, 1, "ab")
""",
"Dockerfile": """FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
""",
"docker-compose.yml": """services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: food_delivery
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres -d food_delivery"]
      interval: 5s
      timeout: 5s
      retries: 5

  api:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      postgres:
        condition: service_healthy

volumes:
  postgres_data:
"""
}

for name, content in FILES.items():
    path = ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"Создан: {path}")

print(f"\\nГотово! Создано файлов: {len(FILES)}")
print("Далее установи зависимости и запускай Docker Compose.")
