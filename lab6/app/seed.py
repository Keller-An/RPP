import asyncio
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
