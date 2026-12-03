# Reliability and Evaluation

The FastAPI service uses request IDs, structured stage logs, bounded concurrency (four requests per process and one per user by default), and controlled 429/503 responses. Provider timeouts and no automatic retry limit repeated requests. Admission is process-local; no distributed limiter is implemented. Logs avoid prompt and response content at the new log sites.

Recoverable cross-encoder failures fall back to hybrid retrieval. Embedding output is validated before writes. Liveness and database readiness are separate checks. Background ingestion is still in-process and may be lost on restart.

## Reproduce

From `ai-service/`:

```bash
python -m evaluation.phase7.load
python -m evaluation.phase7.quality
```

Load tests use actual ASGI routes with mocked authentication and retrieval and a simulated 100 ms generation response. They test bounded provider concurrency, controlled rejection, request recovery and failure cases, not real production capacity.

The answer rubric uses authored positive/negative controls. Actual model answers require human source-entailment review. The [reference run and release checklist](../../docs/release-verification.md) report verified measurements and limitations.

See also [retrieval benchmark](phase3/README.md) and [conversations and streaming](CONVERSATION.md).
