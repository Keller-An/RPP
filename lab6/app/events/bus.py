
import asyncio
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class OrderStatusChanged:
    order_id: int
    status: str


_subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)


def subscribe(order_id: int) -> asyncio.Queue:
    """Создаёт очередь для подписки на изменения заказа."""

    queue: asyncio.Queue = asyncio.Queue()

    _subscribers[order_id].add(queue)

    return queue


def unsubscribe(
    order_id: int,
    queue: asyncio.Queue
) -> None:
    """Удаляет очередь подписчика."""

    queues = _subscribers.get(order_id)

    if queues is None:
        return

    queues.discard(queue)

    if not queues:
        _subscribers.pop(order_id, None)


def publish(event: OrderStatusChanged) -> None:
    """Передаёт событие всем подписчикам конкретного заказа."""

    for queue in tuple(
        _subscribers.get(event.order_id, ())
    ):
        queue.put_nowait(event)
