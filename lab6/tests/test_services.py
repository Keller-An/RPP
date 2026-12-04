import pytest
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
