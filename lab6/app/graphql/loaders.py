
from strawberry.dataloader import DataLoader

from app.db.queries import (
    get_dishes,
    get_items_by_orders,
    get_restaurants,
)


def create_loaders(session):

    async def load_restaurants(ids: list[int]):
        found = await get_restaurants(session, ids)

        return [
            found.get(item_id)
            for item_id in ids
        ]

    async def load_dishes(ids: list[int]):
        found = await get_dishes(session, ids)

        return [
            found.get(item_id)
            for item_id in ids
        ]

    async def load_items(order_ids: list[int]):
        found = await get_items_by_orders(
            session,
            order_ids
        )

        return [
            found.get(order_id, [])
            for order_id in order_ids
        ]

    # Новый набор DataLoader создаётся для каждого
    # GraphQL-запроса.

    return {
        "restaurant_loader": DataLoader(
            load_fn=load_restaurants
        ),

        "dish_loader": DataLoader(
            load_fn=load_dishes
        ),

        "items_loader": DataLoader(
            load_fn=load_items
        ),
    }
