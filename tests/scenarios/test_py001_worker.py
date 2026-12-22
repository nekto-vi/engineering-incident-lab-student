# tests/scenarios/test_py001_worker.py
import json
from unittest.mock import MagicMock, patch

import pytest

from scenarios.py001 import worker as broken_worker


@pytest.fixture
def sample_message():
    return {
        "ReceiptHandle": "fake-receipt-handle-12345",
        "Body": json.dumps(
            {
                "order_id": "ORD-101",
                "user_id": "USR-1",
                "amount": 1500,
                "item": "Mechanical Keyboard",
            }
        ),
    }


class TestBrokenWorkerBaseline:
    def test_broken_worker_deletes_message_even_if_db_fails(self, sample_message):
        mock_sqs = MagicMock()
        mock_dynamo = MagicMock()

        with patch(
            "scenarios.py001.worker.save_order",
            side_effect=ConnectionError("DynamoDB timeout"),
        ):
            success = broken_worker.process_message(
                sqs_client=mock_sqs,
                dynamodb_client=mock_dynamo,
                queue_url="http://fake-queue",
                message=sample_message,
            )

        assert success is False

        mock_sqs.delete_message.assert_called_once_with(
            QueueUrl="http://fake-queue",
            ReceiptHandle=sample_message["ReceiptHandle"],
        )