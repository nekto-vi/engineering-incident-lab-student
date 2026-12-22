import json

from engineering_incident_lab.aws import get_boto3_client

sqs_client = get_boto3_client("sqs")
dynamodb_client = get_boto3_client("dynamodb")

# сохраняем адрес, чтобы можно было отправлять заказы
queue_response = sqs_client.create_queue(QueueName="py-001-queue")
queue_url = queue_response["QueueUrl"]

try:
    dynamodb_client.create_table(
        TableName="py-001-orders",
        KeySchema=[{"AttributeName": "order_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "order_id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
except dynamodb_client.exceptions.ResourceInUseException:
    pass

with open("scenarios/py001/fixtures/orders.json") as f:
    orders = json.load(f)

for order in orders:
    sqs_client.send_message(
        QueueUrl=queue_url,
        MessageBody=json.dumps(order),
    )

print(f"Seeded {len(orders)} orders into py-001-queue.")
