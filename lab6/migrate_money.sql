
-- Изменение типов денежных полей
-- для уже существующей базы данных.

ALTER TABLE dishes
    ALTER COLUMN price TYPE NUMERIC(10, 2)
    USING ROUND(price::numeric, 2);

ALTER TABLE orders
    ALTER COLUMN total TYPE NUMERIC(10, 2)
    USING ROUND(total::numeric, 2);

ALTER TABLE order_items
    ALTER COLUMN price TYPE NUMERIC(10, 2)
    USING ROUND(price::numeric, 2);
