
import logging
from datetime import datetime
from decimal import Decimal
from enum import Enum

import strawberry
from graphql import GraphQLError
from strawberry.types import Info

from app.db.queries import (
    get_order,
    list_dishes,
    list_orders,
    list_restaurants,
)

from app.events.bus import (
    subscribe,
    unsubscribe,
)

from app.services.orders import (
    NotFound,
    OrderValidationError,
    TransitionNotAllowed,
    accept,
    cancel,
    create_order,
    mark_delivered,
    mark_ready,
)


logger = logging.getLogger(__name__)

FINAL_STATUSES = {"DELIVERED", "CANCELLED"}


def gql_error(exc: Exception) -> GraphQLError:
    if isinstance(exc, NotFound):
        code = "NOT_FOUND"
        message = str(exc)

    elif isinstance(exc, TransitionNotAllowed):
        code = "TRANSITION_NOT_ALLOWED"
        message = str(exc)

    elif isinstance(exc, OrderValidationError):
        code = "VALIDATION_ERROR"
        message = str(exc)

    else:
        logger.error(
            "Ошибка при выполнении GraphQL-операции",
            exc_info=(
                type(exc),
                exc,
                exc.__traceback__
            ),
        )

        code = "INTERNAL_ERROR"
        message = "Internal error"

    return GraphQLError(
        message,
        extensions={"code": code}
    )


def raise_gql_error(exc: Exception):
    raise gql_error(exc) from exc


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
    async def dishes(
        self,
        info: Info
    ) -> list["Dish"]:

        # Меню ресторана загружается одним SQL-запросом.

        rows = await list_dishes(
            info.context["session"],
            int(self.id)
        )

        return rows


@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal

    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(
        self,
        info: Info
    ) -> Restaurant | None:

        return await info.context[
            "restaurant_loader"
        ].load(self.restaurant_id)


@strawberry.type
class OrderItem:
    dish_id: strawberry.Private[int]
    quantity: int
    price: Decimal

    @strawberry.field
    async def dish(
        self,
        info: Info
    ) -> Dish | None:

        return await info.context[
            "dish_loader"
        ].load(self.dish_id)

    @strawberry.field
    def amount(self) -> Decimal:
        return self.price * self.quantity


@strawberry.type
class Order:
    id: strawberry.ID
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None

    restaurant_id: strawberry.Private[int]

    status: OrderStatus = strawberry.field(
        resolver=lambda root: OrderStatus(root.status)
    )

    @strawberry.field
    async def restaurant(
        self,
        info: Info
    ) -> Restaurant | None:

        return await info.context[
            "restaurant_loader"
        ].load(self.restaurant_id)

    @strawberry.field
    async def items(
        self,
        info: Info
    ) -> list[OrderItem]:

        return await info.context[
            "items_loader"
        ].load(int(self.id))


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
    async def order(
        self,
        info: Info,
        id: strawberry.ID
    ) -> Order | None:

        return await get_order(
            info.context["session"],
            int(id)
        )

    @strawberry.field
    async def orders(
        self,
        info: Info,
        status: OrderStatus | None = None
    ) -> list[Order]:

        return await list_orders(
            info.context["session"],
            status.value if status else None
        )

    @strawberry.field
    async def restaurants(
        self,
        info: Info
    ) -> list[Restaurant]:

        return await list_restaurants(
            info.context["session"]
        )


@strawberry.type
class Mutation:

    @strawberry.mutation
    async def create_order(
        self,
        info: Info,
        input: CreateOrderInput
    ) -> Order | None:

        try:
            return await create_order(
                info.context["session"],
                int(input.restaurant_id),
                input.customer_name,
                input.delivery_address,
                [
                    {
                        "dish_id": int(item.dish_id),
                        "quantity": item.quantity
                    }
                    for item in input.items
                ],
            )

        except Exception as exc:
            raise_gql_error(exc)

    @strawberry.mutation
    async def accept_order(
        self,
        info: Info,
        id: strawberry.ID
    ) -> Order | None:

        try:
            return await accept(
                info.context["session"],
                int(id)
            )

        except Exception as exc:
            raise_gql_error(exc)

    @strawberry.mutation
    async def mark_order_ready(
        self,
        info: Info,
        id: strawberry.ID
    ) -> Order | None:

        try:
            return await mark_ready(
                info.context["session"],
                int(id)
            )

        except Exception as exc:
            raise_gql_error(exc)

    @strawberry.mutation
    async def mark_order_delivered(
        self,
        info: Info,
        id: strawberry.ID
    ) -> Order | None:

        try:
            return await mark_delivered(
                info.context["session"],
                int(id)
            )

        except Exception as exc:
            raise_gql_error(exc)

    @strawberry.mutation
    async def cancel_order(
        self,
        info: Info,
        id: strawberry.ID,
        reason: str
    ) -> Order | None:

        try:
            return await cancel(
                info.context["session"],
                int(id),
                reason
            )

        except Exception as exc:
            raise_gql_error(exc)


@strawberry.type
class Subscription:

    @strawberry.subscription
    async def order_status_changed(
        self,
        info: Info,
        order_id: strawberry.ID
    ) -> Order:

        order_id_int = int(order_id)

        # Сначала регистрируем подписчика,
        # чтобы не потерять событие.

        queue = subscribe(order_id_int)

        try:
            order = await get_order(
                info.context["session"],
                order_id_int
            )

            if order is None:
                raise GraphQLError(
                    f"Заказ с ID {order_id_int} не найден",
                    extensions={"code": "NOT_FOUND"}
                )

            yield order

            current_status = order.status

            if current_status in FINAL_STATUSES:
                return

            while current_status not in FINAL_STATUSES:

                event = await queue.get()

                current_status = event.status

                updated_order = await get_order(
                    info.context["session"],
                    order_id_int
                )

                if updated_order is None:
                    raise GraphQLError(
                        f"Заказ с ID {order_id_int} не найден",
                        extensions={"code": "NOT_FOUND"}
                    )

                # Состояние берётся из события,
                # а не из текущего значения в БД.

                updated_order.status = event.status

                yield updated_order

        finally:
            unsubscribe(
                order_id_int,
                queue
            )


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription
)
