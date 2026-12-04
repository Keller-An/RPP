
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import OrderItemModel, OrderModel
from app.db.queries import (
    get_dish,
    get_order,
    get_restaurant,
)
from app.events.bus import OrderStatusChanged, publish


class NotFound(Exception):
    """Запрашиваемая сущность не найдена."""


class TransitionNotAllowed(Exception):
    """Переход заказа в новое состояние запрещён."""


class OrderValidationError(Exception):
    """Нарушены правила оформления или изменения заказа."""


def money(value: Decimal) -> Decimal:
    return value.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )


async def create_order(
    session: AsyncSession,
    restaurant_id: int,
    customer_name: str,
    delivery_address: str,
    items: list[dict],
):
    customer_name = customer_name.strip()
    delivery_address = delivery_address.strip()

    if not customer_name:
        raise OrderValidationError(
            "Имя клиента не может быть пустым"
        )

    if not delivery_address:
        raise OrderValidationError(
            "Адрес доставки не может быть пустым"
        )

    if not 1 <= len(items) <= 10:
        raise OrderValidationError(
            "Заказ должен содержать от 1 до 10 позиций"
        )

    restaurant = await get_restaurant(
        session,
        restaurant_id
    )

    if restaurant is None:
        raise NotFound(
            f"Ресторан с ID {restaurant_id} не найден"
        )

    dish_ids = [
        int(item["dish_id"])
        for item in items
    ]

    if len(dish_ids) != len(set(dish_ids)):
        raise OrderValidationError(
            "Одно блюдо не может повторяться "
            "в нескольких позициях заказа"
        )

    prepared_items = []
    total = Decimal("0.00")

    for item in items:
        dish_id = int(item["dish_id"])
        quantity = int(item["quantity"])

        dish = await get_dish(session, dish_id)

        if dish is None:
            raise NotFound(
                f"Блюдо с ID {dish_id} не найдено"
            )

        if dish.restaurant_id != restaurant_id:
            raise OrderValidationError(
                "Все блюда должны принадлежать "
                "выбранному ресторану"
            )

        if not 1 <= quantity <= 20:
            raise OrderValidationError(
                "Количество блюда должно быть от 1 до 20"
            )

        price = money(Decimal(dish.price))

        prepared_items.append({
            "dish_id": dish.id,
            "quantity": quantity,
            "price": price
        })

        total += price * quantity

    order = OrderModel(
        restaurant_id=restaurant_id,
        customer_name=customer_name,
        delivery_address=delivery_address,
        status="CREATED",
        total=money(total),
    )

    session.add(order)
    await session.flush()

    for item in prepared_items:
        session.add(
            OrderItemModel(
                order_id=order.id,
                **item
            )
        )

    await session.commit()
    await session.refresh(order)

    return order


async def change_status(
    session: AsyncSession,
    order_id: int,
    expected_status: str,
    new_status: str,
):
    order = await get_order(session, order_id)

    if order is None:
        raise NotFound(
            f"Заказ с ID {order_id} не найден"
        )

    if order.status != expected_status:
        raise TransitionNotAllowed(
            f"Событие перехода недопустимо "
            f"в состоянии {order.status}"
        )

    order.status = new_status

    await session.commit()
    await session.refresh(order)

    publish(
        OrderStatusChanged(
            order_id=order.id,
            status=new_status
        )
    )

    return order


async def accept(
    session: AsyncSession,
    order_id: int
):
    return await change_status(
        session,
        order_id,
        "CREATED",
        "ACCEPTED"
    )


async def mark_ready(
    session: AsyncSession,
    order_id: int
):
    return await change_status(
        session,
        order_id,
        "ACCEPTED",
        "READY"
    )


async def mark_delivered(
    session: AsyncSession,
    order_id: int
):
    return await change_status(
        session,
        order_id,
        "READY",
        "DELIVERED"
    )


async def cancel(
    session: AsyncSession,
    order_id: int,
    reason: str
):
    reason = reason.strip()

    if not 3 <= len(reason) <= 200:
        raise OrderValidationError(
            "Причина отмены должна содержать от 3 до 200 символов"
        )

    order = await get_order(session, order_id)

    if order is None:
        raise NotFound(
            f"Заказ с ID {order_id} не найден"
        )

    if order.status not in ("CREATED", "ACCEPTED"):
        raise TransitionNotAllowed(
            f"Событие cancel недопустимо "
            f"в состоянии {order.status}"
        )

    order.status = "CANCELLED"
    order.cancel_reason = reason

    await session.commit()
    await session.refresh(order)

    publish(
        OrderStatusChanged(
            order_id=order.id,
            status="CANCELLED"
        )
    )

    return order
