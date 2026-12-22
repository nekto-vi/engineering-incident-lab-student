import os

import boto3
from botocore.config import Config

_failed_order_ids: set[str] = set()


def get_boto3_client(service_name: str, config: Config | None = None):
    return boto3.client(
        service_name,
        endpoint_url=os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566"),
        region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
        aws_session_token=os.getenv("AWS_SESSION_TOKEN", "test"),
        config=config,
    )


def save_order(dynamodb_client, table_name: str, order: dict) -> None:
    order_id = order["order_id"]

    fail_once_order_ids = set()
    raw_env = os.getenv("DB_FAIL_ONCE_ORDER_IDS", "")
    items = raw_env.split(",")

    for item in items:
        cleaned_id = item.strip()
        if cleaned_id:
            fail_once_order_ids.add(cleaned_id)

    if order_id in fail_once_order_ids and order_id not in _failed_order_ids:
        _failed_order_ids.add(order_id)
        raise ConnectionError("DynamoDB transient write timeout")

    dynamodb_client.put_item(
        TableName=table_name,
        Item={
            "order_id": {"S": order_id},
            "user_id": {"S": order["user_id"]},
            "amount": {"N": str(order["amount"])},
            "item": {"S": order["item"]},
        },
    )
