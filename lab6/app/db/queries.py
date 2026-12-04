
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    DishModel,
    OrderItemModel,
    OrderModel,
    RestaurantModel,
)


async def get_restaurant(session: AsyncSession, id: int):
    return await session.get(RestaurantModel, id)


async def get_dish(session: AsyncSession, id: int):
    return await session.get(DishModel, id)


async def get_order(session: AsyncSession, id: int):
    result = await session.execute(
        select(OrderModel)
        .where(OrderModel.id == id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def get_items(session: AsyncSession, order_id: int):
    result = await session.execute(
        select(OrderItemModel).where(
            OrderItemModel.order_id == order_id
        )
    )
    return result.scalars().all()


async def get_restaurants(session: AsyncSession, ids: list[int]):
    if not ids:
        return {}

    result = await session.execute(
        select(RestaurantModel).where(
            RestaurantModel.id.in_(ids)
        )
    )
    return {row.id: row for row in result.scalars().all()}


async def get_dishes(session: AsyncSession, ids: list[int]):
    if not ids:
        return {}

    result = await session.execute(
        select(DishModel).where(DishModel.id.in_(ids))
    )
    return {row.id: row for row in result.scalars().all()}


async def get_items_by_orders(
    session: AsyncSession,
    order_ids: list[int]
):
    if not order_ids:
        return {}

    result = await session.execute(
        select(OrderItemModel).where(
            OrderItemModel.order_id.in_(order_ids)
        )
    )

    grouped = {order_id: [] for order_id in order_ids}

    for item in result.scalars().all():
        grouped[item.order_id].append(item)

    return grouped


async def list_orders(
    session: AsyncSession,
    status: str | None = None
):
    query = select(OrderModel)

    if status is not None:
        query = query.where(OrderModel.status == status)

    query = query.order_by(OrderModel.created_at.desc())

    result = await session.execute(query)
    return result.scalars().all()


async def list_restaurants(session: AsyncSession):
    result = await session.execute(
        select(RestaurantModel)
    )
    return result.scalars().all()


async def list_dishes(
    session: AsyncSession,
    restaurant_id: int
):
    """Возвращает все блюда ресторана одним SQL-запросом."""

    result = await session.execute(
        select(DishModel).where(
            DishModel.restaurant_id == restaurant_id
        )
    )
    return result.scalars().all()


# Совместимость с прежним названием функции.
get_dishes_by_restaurant = list_dishes
