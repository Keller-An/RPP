
import os
import time
import threading

import psycopg


INSTANCE_ID = os.getenv("INSTANCE_ID", "instance-1")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "host=localhost port=5433 dbname=lab7_db "
    "user=lab7_user password=lab7_password"
)

# Ключ общей блокировки для всех экземпляров
LOCK_KEY = 12345

# Интервал выполнения задачи в секундах
JOB_INTERVAL = 10


def execute_job():
    """Пытается выполнить задачу, используя распределенную блокировку."""

    slot = int(time.time()) // JOB_INTERVAL * JOB_INTERVAL

    try:
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cursor:

                # Пытаемся получить транзакционную блокировку
                cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(%s)",
                    (LOCK_KEY,)
                )

                lock_acquired = cursor.fetchone()[0]

                if not lock_acquired:
                    print(
                        f"[{INSTANCE_ID}] "
                        f"Пропуск: блокировка занята"
                    )
                    return

                # Проверяем, выполнялась ли задача в этом интервале
                cursor.execute(
                    "SELECT 1 FROM job_runs WHERE slot = %s",
                    (slot,)
                )

                if cursor.fetchone():
                    print(
                        f"[{INSTANCE_ID}] "
                        f"Пропуск: задача уже выполнена в интервале {slot}"
                    )
                    return

                # Выполняем задачу и сохраняем результат
                cursor.execute(
                    """
                    INSERT INTO job_runs (slot, instance_id)
                    VALUES (%s, %s)
                    """,
                    (slot, INSTANCE_ID)
                )

                print(
                    f"[{INSTANCE_ID}] "
                    f"Задача выполнена. Интервал: {slot}"
                )

    except Exception as error:
        print(f"[{INSTANCE_ID}] Ошибка фоновой задачи: {error}")


def start_worker():
    """Запускает фоновый поток с периодическим выполнением задачи."""

    def worker_loop():
        while True:
            execute_job()
            time.sleep(JOB_INTERVAL)

    thread = threading.Thread(
        target=worker_loop,
        daemon=True
    )

    thread.start()
