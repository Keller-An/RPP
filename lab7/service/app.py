
import os

import psycopg
from flask import Flask, jsonify
from worker import start_worker

app = Flask(__name__)

INSTANCE_ID = os.getenv("INSTANCE_ID", "instance-1")
PORT = int(os.getenv("PORT", "5001"))

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "host=localhost port=5433 dbname=lab7_db "
    "user=lab7_user password=lab7_password"
)


def get_db_connection():
    """Создает подключение к PostgreSQL."""
    return psycopg.connect(DATABASE_URL)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "instance_id": INSTANCE_ID
    })


@app.route("/process", methods=["GET"])
def process():
    return jsonify({
        "instance_id": INSTANCE_ID,
        "message": "Request processed successfully"
    })


@app.route("/visits", methods=["POST"])
def add_visit():
    """Увеличивает общий счетчик посещений в PostgreSQL."""
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE counters
                SET value = value + 1
                WHERE name = 'visits'
                RETURNING value
                """
            )
            visits = cursor.fetchone()[0]

    return jsonify({
        "instance_id": INSTANCE_ID,
        "visits": visits
    })


@app.route("/visits", methods=["GET"])
def get_visits():
    """Получает общее количество посещений из PostgreSQL."""
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT value FROM counters WHERE name = 'visits'"
            )
            result = cursor.fetchone()

    if result is None:
        return jsonify({"error": "Счетчик не найден"}), 404

    return jsonify({
        "instance_id": INSTANCE_ID,
        "visits": result[0]
    })


if __name__ == "__main__":
    start_worker()

    app.run(
        host="0.0.0.0",
        port=PORT,
        debug=False,
        use_reloader=False
    )
