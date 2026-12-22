# PY-001: Missing Customer Orders

Read the [learner-facing incident brief](../../docs/incidents/py001.md) first. This file is the operational guide; it does not include a diagnosis or reference fix.

## Start

From the repository root, initialize the participant's worker copy if needed,
then start LocalStack, seed the synthetic orders, and launch the worker:

```bash
python eil/cli.py start py001
```

The minimal CLI workflow is:

```bash
python eil/cli.py list
python eil/cli.py start py001
python eil/cli.py restart py001
python eil/cli.py verify py001
python eil/cli.py stop py001
python eil/cli.py reset py001
```

`verify` requires the LocalStack stack to be running. It prints a JSON result and
the captured verifier output. `restart` recreates the Docker environment and its
state, rebuilds the image, and preserves the participant's code. `stop` removes the
containers. Use `reset` for a clean rerun: it restores the original broken worker,
recreates the environment, and overwrites the participant's working copy.

The Compose stack uses dummy AWS credentials and sends SDK requests only to the internal LocalStack service. Only LocalStack is published, bound to `127.0.0.1:4566`; the seed and worker containers have no published ports or host Docker socket mount.

## Investigate

Check container status:

```bash
docker compose -f scenarios/py001/docker-compose.yml ps
```

Follow worker logs:

```bash
docker compose -f scenarios/py001/docker-compose.yml logs -f worker
```

The seed container creates `py-001-queue` and `py-001-orders`, then sends the 10 synthetic records from `fixtures/orders.json`. The worker health check confirms that its process is running; it does not assert that every order was stored.

Three configured orders receive one simulated transient database write failure per worker process. The same orders fail on each clean run; a subsequent attempt to save one of them succeeds. This makes the baseline reproducible without changing the learner-facing incident prompt.

The black-box verifier is run with `python eil/cli.py verify py001`. The scenario
manifest contract and its validator are documented in
[`docs/scenario-manifest.md`](../../docs/scenario-manifest.md).

## Collect Incident Evidence

Check the worker and seed:

```bash
docker compose -f scenarios/py001/docker-compose.yml ps
docker compose -f scenarios/py001/docker-compose.yml logs seed
docker compose -f scenarios/py001/docker-compose.yml logs worker
```

For SQS and DynamoDB counts, run read-only inspection commands inside the worker
container:

```bash
docker compose -f scenarios/py001/docker-compose.yml exec -T worker python -c "import boto3, os; s=boto3.client('sqs',endpoint_url=os.getenv('AWS_ENDPOINT_URL'),region_name='us-east-1',aws_access_key_id='test',aws_secret_access_key='test'); u=s.get_queue_url(QueueName='py-001-queue')['QueueUrl']; print(s.get_queue_attributes(QueueUrl=u,AttributeNames=['ApproximateNumberOfMessages','ApproximateNumberOfMessagesNotVisible'])['Attributes'])"
docker compose -f scenarios/py001/docker-compose.yml exec -T worker python -c "import boto3, os; d=boto3.client('dynamodb',endpoint_url=os.getenv('AWS_ENDPOINT_URL'),region_name='us-east-1',aws_access_key_id='test',aws_secret_access_key='test'); print(d.scan(TableName='py-001-orders')['Items'])"
```

Watch the worker after a restart to correlate each `save_failed` event with the
later SQS retry and DynamoDB state:

```bash
docker compose -f scenarios/py001/docker-compose.yml restart worker
docker compose -f scenarios/py001/docker-compose.yml logs -f worker
```

## Troubleshooting

- **Docker is unavailable:** Start Docker Desktop, then rerun
  `docker compose -f scenarios/py001/docker-compose.yml ps`.
- **LocalStack is not healthy:** Run
  `docker compose -f scenarios/py001/docker-compose.yml ps localstack` and inspect
  `docker compose -f scenarios/py001/docker-compose.yml logs localstack`.
- **Worker is not running:** Follow the worker logs for a startup or import error.
- **Verification cannot connect:** Ensure `python eil/cli.py start py001`
  completed successfully and the LocalStack stack is still running.
- **Previous state interferes with a run:** Use `python eil/cli.py reset py001`
  for a clean worker copy and fresh Compose state.
- **You changed the wrong file:** `worker.py` at the scenario root is the original
  broken template. Make the recovery change in
  `scenarios/py001/workspace/worker.py`; fixture and Compose files must remain unchanged.
- **Verification times out:** Check that the worker container is running and inspect
  both SQS counts and DynamoDB records before rerunning verification.

The participant boundary is the workspace worker copy and its behavior. Do not edit
the fixture, seed, failure-injection settings, or Compose configuration.

## Reset and Teardown

The checked-in `worker.py` is the original broken task. On the first `start`, the
CLI copies it to the ignored `workspace/worker.py`; Compose runs that working copy.
`restart` preserves it, while `reset` recreates it from the original broken file.

Reset the scenario to its original broken state and start it again:

```bash
python eil/cli.py reset py001
```

Reset only changes the scenario's working copy and resources belonging to this
Compose project; it does not reset unrelated files or Docker projects.
