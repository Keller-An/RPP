
def final_price(amount: int) -> int:
    """Рассчитывает итоговую стоимость заказа с учетом скидки."""
    if amount <= 0:
        raise ValueError("Сумма заказа должна быть положительной")

    if amount >= 5000:
        return amount * 95 // 100

    return amount
