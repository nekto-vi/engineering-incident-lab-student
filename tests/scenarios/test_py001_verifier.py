import importlib.util
import json
import os
from collections import Counter
from pathlib import Path
from time import monotonic

import pytest
from botocore.config import Config

from engineering_incident_lab import aws as aws_module
from engineering_incident_lab.aws import get_boto3_client

pytestmark = pytest.mark.integration

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
FAIL_ONCE_ORDER_IDS = ("ORD-103", "ORD-106", "ORD-109")
AWS_CLIENT_CONFIG = Config(
    connect_timeout=2,
    read_timeout=3,
    retries={"max_attempts": 0},
)


def load_worker(relative_path: str):
    file_path = ROOT_DIR / relative_path
    spec = importlib.util.spec_from_file_location("worker_mod", file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load worker module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_orders():
    fixtures_path = ROOT_DIR / "scenarios/py001/fixtures/orders.json"
    with open(fixtures_path) as f:
        return json.load(f)


@pytest.fixture
def aws_env(monkeypatch):
    sqs = get_boto3_client("sqs", config=AWS_CLIENT_CONFIG)
    dynamodb = get_boto3_client("dynamodb", config=AWS_CLIENT_CONFIG)

    unique_id = os.urandom(4).hex()
    queue_name = f"py-001-verifier-{unique_id}"
    table_name = f"py-001-verifier-{unique_id}"
    queue_url = sqs.create_queue(
        QueueName=queue_name,
        Attributes={"VisibilityTimeout": "1"},
    )["QueueUrl"]
    dynamodb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": "order_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "order_id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.get_waiter("table_exists").wait(
        TableName=table_name,
        WaiterConfig={"Delay": 1, "MaxAttempts": 5},
    )
    original_failed_order_ids = aws_module._failed_order_ids.copy()
    aws_module._failed_order_ids.clear()
    monkeypatch.setenv("DYNAMODB_TABLE", table_name)
    monkeypatch.setenv("DB_FAIL_ONCE_ORDER_IDS", ",".join(FAIL_ONCE_ORDER_IDS))

    try:
        yield sqs, dynamodb, queue_url, table_name
    finally:
        sqs.delete_queue(QueueUrl=queue_url)
        dynamodb.delete_table(TableName=table_name)
        aws_module._failed_order_ids.clear()
        aws_module._failed_order_ids.update(original_failed_order_ids)


def process_queue_messages(sqs, dynamodb, queue_url, worker_module):
    deadline = monotonic() + 20
    empty_queue_polls = 0
    received_order_ids = Counter()
    while monotonic() < deadline:
        response = sqs.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=1,
        )
        messages = response.get("Messages", [])
        if not messages:
            queue_attributes = sqs.get_queue_attributes(
                QueueUrl=queue_url,
                AttributeNames=[
                    "ApproximateNumberOfMessages",
                    "ApproximateNumberOfMessagesNotVisible",
                ],
            )["Attributes"]
            visible = int(queue_attributes.get("ApproximateNumberOfMessages", "0"))
            in_flight = int(queue_attributes.get("ApproximateNumberOfMessagesNotVisible", "0"))
            if visible == 0 and in_flight == 0:
                empty_queue_polls += 1
                if empty_queue_polls == 2:
                    return received_order_ids
            else:
                empty_queue_polls = 0
            continue

        empty_queue_polls = 0
        message = messages[0]
        order_id = json.loads(message["Body"])["order_id"]
        received_order_ids[order_id] += 1
        try:
            worker_module.process_message(sqs, dynamodb, queue_url, message)
        except Exception as exc:
            is_expected_transient_failure = (
                order_id in FAIL_ONCE_ORDER_IDS and received_order_ids[order_id] == 1
            )
            if not is_expected_transient_failure:
                raise AssertionError(f"Unexpected worker failure on {order_id}: {exc}") from exc
    raise TimeoutError("Queue did not drain before the verification timeout.")


def assert_orders_persisted(dynamodb, table_name, orders):
    stored_orders = dynamodb.scan(TableName=table_name)["Items"]
    actual = {
        item["order_id"]["S"]: {
            "user_id": item["user_id"]["S"],
            "amount": item["amount"]["N"],
            "item": item["item"]["S"],
        }
        for item in stored_orders
        if "order_id" in item and "user_id" in item and "amount" in item and "item" in item
    }
    expected = {
        order["order_id"]: {
            "user_id": order["user_id"],
            "amount": str(order["amount"]),
            "item": order["item"],
        }
        for order in orders
    }
    assert actual == expected, (
        f"Заказы в DynamoDB не совпадают с ожидаемыми: сохранено {len(actual)}, ожидалось {len(expected)}"
    )


def assert_queue_empty(sqs, queue_url):
    attributes = sqs.get_queue_attributes(
        QueueUrl=queue_url,
        AttributeNames=[
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
        ],
    )["Attributes"]
    remaining = int(attributes.get("ApproximateNumberOfMessages", "0")) + int(
        attributes.get("ApproximateNumberOfMessagesNotVisible", "0")
    )
    assert remaining == 0, f"В очереди осталось сообщений: {remaining}"


def assert_failed_orders_were_redelivered(received_order_ids):
    for order_id in FAIL_ONCE_ORDER_IDS:
        assert received_order_ids[order_id] >= 2, (
            f"Заказ {order_id} после временного сбоя не был доставлен повторно."
        )


class TestBlackBoxVerifier:
    def test_scenario_worker_recovers_all_orders(self, aws_env):
        sqs, dynamodb, queue_url, table_name = aws_env
        scenario_worker = load_worker("scenarios/py001/workspace/worker.py")
        orders = load_orders()

        for order in orders:
            sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(order))
        sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(orders[0]))
        sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(orders[1]))

        received_order_ids = process_queue_messages(sqs, dynamodb, queue_url, scenario_worker)
        assert_orders_persisted(dynamodb, table_name, orders)
        assert_queue_empty(sqs, queue_url)
        assert_failed_orders_were_redelivered(received_order_ids)