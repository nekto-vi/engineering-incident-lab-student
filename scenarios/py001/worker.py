import json
import logging
import os
from typing import Any

from engineering_incident_lab.aws import get_boto3_client, save_order


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_payload = {
            "time": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        return json.dumps(log_payload)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler])


# вызывается как сценарий, чтобы запустить воркер
def process_message(sqs_client: Any, dynamodb_client: Any, queue_url: str, message: dict) -> bool:
    order = json.loads(message["Body"])
    order_id = order["order_id"]

    logging.info(f'{{"event": "message_received", "order_id": "{order_id}"}}')

    sqs_client.delete_message(
        QueueUrl=queue_url,
        ReceiptHandle=message["ReceiptHandle"],
    )
    logging.info(f'{{"event": "message_deleted", "order_id": "{order_id}"}}')

    try:
        table_name = os.getenv("DYNAMODB_TABLE", "py-001-orders")
        save_order(dynamodb_client, table_name, order)
        logging.info(f'{{"event": "order_saved", "order_id": "{order_id}"}}')
        return True
    except Exception as exc:
        logging.error(
            f'{{"event": "save_failed", "order_id": "{order_id}", "error": "{str(exc)}"}}'
        )
        return False


# обрабатывает сообщения из очереди SQS и сохраняет их в DynamoDB
def run_worker() -> None:
    sqs_client = get_boto3_client("sqs")
    dynamodb_client = get_boto3_client("dynamodb")

    queue_name = os.getenv("QUEUE_NAME", "py-001-queue")
    queue_url = sqs_client.create_queue(QueueName=queue_name)["QueueUrl"]

    logging.info(f'{{"event": "worker_started", "queue_url": "{queue_url}"}}')

    while True:
        response = sqs_client.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=5,
        )
        messages = response.get("Messages", [])
        if not messages:
            continue

        message = messages[0]
        process_message(sqs_client, dynamodb_client, queue_url, message)


if __name__ == "__main__":
    run_worker()
