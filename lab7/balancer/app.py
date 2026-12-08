
import threading
import time

import requests
from flask import Flask, jsonify, request, Response

app = Flask(__name__)

# Список экземпляров сервиса
instances = [
    {"host": "service1", "port": 5000, "active": True},
    {"host": "service2", "port": 5000, "active": True},
    {"host": "service3", "port": 5000, "active": True}
]

# Индекс для алгоритма Round Robin
current_index = 0

# Блокировка для безопасной работы с общим списком
instances_lock = threading.Lock()


def get_active_instances():
    """Возвращает список активных экземпляров."""
    with instances_lock:
        return [item.copy() for item in instances if item["active"]]


def get_next_instance():
    """Выбирает следующий экземпляр по алгоритму Round Robin."""
    global current_index

    with instances_lock:
        active = [item for item in instances if item["active"]]

        if not active:
            return None

        instance = active[current_index % len(active)]
        current_index += 1

        return instance.copy()


def health_check():
    """Проверяет доступность экземпляров каждые 5 секунд."""
    while True:
        with instances_lock:
            current_instances = [item.copy() for item in instances]

        for instance in current_instances:
            url = (
                f"http://{instance['host']}:"
                f"{instance['port']}/health"
            )

            try:
                response = requests.get(url, timeout=2)
                is_active = response.status_code == 200
            except requests.RequestException:
                is_active = False

            with instances_lock:
                for item in instances:
                    if (
                        item["host"] == instance["host"]
                        and item["port"] == instance["port"]
                    ):
                        item["active"] = is_active

        time.sleep(5)


@app.route("/instances", methods=["GET"])
def list_instances():
    """Возвращает список экземпляров и их состояние."""
    with instances_lock:
        return jsonify(instances)


@app.route("/instances", methods=["POST"])
def add_instance():
    """Добавляет новый экземпляр."""
    data = request.get_json(silent=True) or {}

    host = data.get("host")
    port = data.get("port")

    if not host or not port:
        return jsonify({"error": "Необходимо указать host и port"}), 400

    try:
        port = int(port)
    except (ValueError, TypeError):
        return jsonify({"error": "Некорректный порт"}), 400

    with instances_lock:
        for item in instances:
            if item["host"] == host and item["port"] == port:
                return jsonify({"error": "Экземпляр уже существует"}), 409

        instances.append({
            "host": host,
            "port": port,
            "active": True
        })

    return jsonify({"message": "Экземпляр добавлен"}), 201


@app.route("/instances/<host>:<int:port>", methods=["DELETE"])
def remove_instance(host, port):
    """Удаляет экземпляр из списка."""
    with instances_lock:
        for item in instances:
            if item["host"] == host and item["port"] == port:
                instances.remove(item)
                return jsonify({"message": "Экземпляр удален"})

    return jsonify({"error": "Экземпляр не найден"}), 404


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def proxy(path):
    """Перенаправляет запрос на выбранный экземпляр."""
    instance = get_next_instance()

    if instance is None:
        return jsonify({"error": "Нет доступных экземпляров"}), 503

    url = (
        f"http://{instance['host']}:"
        f"{instance['port']}/{path}"
    )

    try:
        response = requests.request(
            method=request.method,
            url=url,
            params=request.args,
            data=request.get_data(),
            headers={
                key: value
                for key, value in request.headers
                if key.lower() != "host"
            },
            timeout=10
        )

        return Response(
            response.content,
            status=response.status_code,
            content_type=response.headers.get("Content-Type")
        )

    except requests.RequestException as error:
        return jsonify({
            "error": "Ошибка при обращении к экземпляру",
            "details": str(error)
        }), 502


if __name__ == "__main__":
    # Запускаем проверку доступности в отдельном потоке
    checker = threading.Thread(
        target=health_check,
        daemon=True
    )
    checker.start()

    app.run(
        host="0.0.0.0",
        port=8000,
        debug=False,
        use_reloader=False
    )
