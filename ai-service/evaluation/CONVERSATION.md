# Conversations and Streaming

Temporary multi-turn chat is the default. The retrieval service builds a bounded follow-up query from recent user questions; previous answers are not treated as source evidence. Every turn retrieves current eligible course material. Follow-up detection is heuristic and can miss ambiguous references.

Saved chats are opt-in. They have bounded history and course ownership checks; optimistic revision checks prevent lost updates. The [saved conversation migration](../sql/saved_conversations.sql) is required for persistent chats. Old messages may retain historical references after a document is removed.

Gemini streaming uses SSE status, delta, complete and error events. Only the completed response is persisted. Browser cancellation aborts the fetch and releases provider capacity when the upstream stream closes; blocking retrieval already in progress may finish. Completed responses are converted to structured text blocks. Source buttons retrieve current accessible chunks; citation numbering is checked, not semantic entailment.

Tests cover course isolation, concurrency, streaming completion and cancellation, and reference validation. A six-query synthetic contextual retrieval fixture is recorded in the [release verification](../../docs/release-verification.md). No claim about production streaming latency or model factual accuracy is made.
