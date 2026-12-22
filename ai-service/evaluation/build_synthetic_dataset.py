"""Build the self-contained CampusAI synthetic academic retrieval dataset.

All passages and queries are original synthetic content (CC0) created for
offline CI testing and failure-mode diagnostics across 7 archetypes:
- multi_passage
- hard_negative
- paraphrase
- exact_term
- table
- multi_hop
- unanswerable

Relevance labels are author-written synthetic labels (`author_synthetic_unverified`),
NOT independently human-verified judgments.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "benchmarks" / "datasets" / "campus_synthetic"

CORPUS: list[dict] = [
    # --- cs101-systems ---
    {
        "doc_id": "sys-vm-paging",
        "course_id": "cs101-systems",
        "title": "Virtual Memory and Demand Paging",
        "text": (
            "Demand paging loads virtual memory pages from secondary storage into physical "
            "frames only when a process touches an unmapped address. On a page fault, the OS "
            "traps into kernel mode, locates the backing store block, evicts a victim frame if "
            "memory is full, updates the page table entry valid bit, and restarts the faulting "
            "instruction. Thrashing occurs when the combined working sets exceed physical RAM "
            "and disk I/O dominates execution time."
        ),
    },
    {
        "doc_id": "sys-tlb-cache",
        "course_id": "cs101-systems",
        "title": "Translation Lookaside Buffer (TLB)",
        "text": (
            "The Translation Lookaside Buffer is a small, fully associative hardware cache "
            "inside the MMU that stores recent virtual-to-physical page translations. A TLB "
            "hit avoids walking multi-level page tables in main memory. On a context switch "
            "between address spaces, entries are flushed unless tagged with an Address Space "
            "Identifier (ASID). Note that a TLB miss is not a page fault: the page may still "
            "reside in physical memory."
        ),
    },
    {
        "doc_id": "sys-sched-table",
        "course_id": "cs101-systems",
        "title": "CPU Scheduling Policy Comparison",
        "text": (
            "Summary of classic CPU scheduling algorithms:\n"
            "| Algorithm | Preemptive | Starvation Risk | Time Quantum | Primary Metric |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| FCFS | No | Low | None | Simplicity |\n"
            "| SJF | No | High | None | Min avg wait |\n"
            "| Round Robin | Yes | None | 10-100 ms | Response time |\n"
            "| MLFQ | Yes | Medium | Tiered | Interactive balance |\n"
            "Aging gradually boosts priority of waiting jobs to mitigate starvation in SJF "
            "and priority queues."
        ),
    },
    {
        "doc_id": "sys-locks-mutex",
        "course_id": "cs101-systems",
        "title": "Mutexes vs Spinlocks",
        "text": (
            "A mutex puts contending threads to sleep via the kernel scheduler when a lock is "
            "already held, avoiding wasted CPU cycles during long critical sections. A spinlock "
            "repeatedly polls an atomic compare-and-swap (CAS) instruction in a tight loop, "
            "which is efficient on multi-core hosts only when hold times are shorter than two "
            "context switches. Disabling interrupts prevents preemption while holding a kernel "
            "spinlock on a single core."
        ),
    },
    {
        "doc_id": "sys-deadlock",
        "course_id": "cs101-systems",
        "title": "Coffman Deadlock Conditions",
        "text": (
            "A resource deadlock can occur only when four Coffman conditions hold "
            "simultaneously: mutual exclusion, hold and wait, no preemption, and circular wait. "
            "Preventing circular wait is typically achieved by imposing a strict global lock "
            "acquisition ordering across all subsystems. The banker's algorithm avoids unsafe "
            "states dynamically by verifying a safe execution sequence before granting resources."
        ),
    },
    {
        "doc_id": "sys-tcp-congestion",
        "course_id": "cs101-systems",
        "title": "TCP Congestion Control Mechanisms",
        "text": (
            "TCP Reno manages the congestion window (cwnd) with slow start, congestion "
            "avoidance (AIMD), fast retransmit, and fast recovery. Three duplicate ACKs signal "
            "mild packet loss and trigger cwnd halving, whereas a retransmission timeout (RTO) "
            "resets cwnd to 1 MSS and re-enters slow start. Error code ECONNRESET indicates the "
            "remote peer abruptly terminated the connection with an RST segment."
        ),
    },
    {
        "doc_id": "sys-tcp-flow",
        "course_id": "cs101-systems",
        "title": "TCP Flow Control and Advertised Window",
        "text": (
            "Unlike congestion control which protects the network path, TCP flow control "
            "prevents a fast sender from overflowing a slow receiver's socket buffer. The "
            "receiver advertises available space in the rwnd header field of every ACK. The "
            "sender caps unacknowledged bytes at min(cwnd, rwnd). Zero-window probes prevent "
            "sender stalls when the receiver temporarily reports rwnd = 0."
        ),
    },
    {
        "doc_id": "sys-signals-exit",
        "course_id": "cs101-systems",
        "title": "POSIX Signals and Exit Statuses",
        "text": (
            "Processes terminated by an unhandled POSIX signal report exit status 128 + signal "
            "number in POSIX shells. SIGTERM (15) can be caught for graceful shutdown and "
            "draining in-flight requests. SIGKILL (9) cannot be caught or ignored, yielding "
            "exit code 137. SIGSEGV (11) produces exit code 139 and indicates an invalid "
            "memory reference."
        ),
    },
    {
        "doc_id": "sys-fs-inode",
        "course_id": "cs101-systems",
        "title": "Unix Inodes and Journaling",
        "text": (
            "A Unix inode stores file metadata—ownership, permissions, timestamps, link count, "
            "and direct/indirect block pointers—but never the filename, which lives inside the "
            "parent directory entry. Hard links share an inode number; unlinking deletes data "
            "only when both link count and open descriptor count drop to zero. Write-ahead "
            "metadata journaling lets ext4 recover consistency after power loss without full "
            "fsck scans."
        ),
    },
    # --- cs220-ml ---
    {
        "doc_id": "ml-l2-regularization",
        "course_id": "cs220-ml",
        "title": "L2 Regularization (Ridge)",
        "text": (
            "L2 regularization adds lambda * ||w||_2^2 to the training loss, shrinking large "
            "weights smoothly toward zero without forcing exact sparsity. In linear regression, "
            "Ridge yields the closed-form solution w = (X^T X + lambda I)^(-1) X^T y, making "
            "the matrix invertible even when features are collinear. It corresponds to a "
            "zero-mean Gaussian prior on model weights."
        ),
    },
    {
        "doc_id": "ml-l1-regularization",
        "course_id": "cs220-ml",
        "title": "L1 Regularization (Lasso)",
        "text": (
            "L1 regularization adds lambda * ||w||_1 to the training loss, producing sparse "
            "weight vectors where weak coefficients become exactly zero and thus performing "
            "implicit feature selection. Unlike Ridge, Lasso has no general closed-form "
            "solution because |w| is non-differentiable at zero; coordinate descent or proximal "
            "gradient methods are used instead. It corresponds to a Laplace prior."
        ),
    },
    {
        "doc_id": "ml-bias-variance",
        "course_id": "cs220-ml",
        "title": "Bias-Variance Tradeoff",
        "text": (
            "Expected squared prediction error decomposes into irreducible noise, squared bias, "
            "and variance. Underfitting models exhibit high bias because their hypothesis class "
            "cannot express the true relationship. Overfitting models exhibit high variance and "
            "memorize training fluctuations. Bagging reduces variance by averaging diverse "
            "high-capacity learners, while boosting primarily reduces bias sequentially."
        ),
    },
    {
        "doc_id": "ml-optim-table",
        "course_id": "cs220-ml",
        "title": "Gradient Optimization Hyperparameters",
        "text": (
            "Reference defaults for deep network optimizers:\n"
            "| Optimizer | Default LR | Momentum / Beta | Memory Overhead | Best Regime |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| SGD | 1e-2 | mu = 0.9 | 1x params | Vision CNNs |\n"
            "| Adam | 1e-3 | beta1=0.9, beta2=0.999 | 2x params | Rapid prototyping |\n"
            "| AdamW | 3e-4 | beta1=0.9, beta2=0.95 | 2x params | Transformers |\n"
            "| Adafactor | 1e-3 | factored v | ~1x params | Very large LLMs |\n"
            "AdamW decouples weight decay from the adaptive gradient scaling term."
        ),
    },
    {
        "doc_id": "ml-roc-pr",
        "course_id": "cs220-ml",
        "title": "ROC AUC vs Precision-Recall AUC",
        "text": (
            "ROC curves plot True Positive Rate against False Positive Rate across thresholds. "
            "When the positive class is very rare (e.g., 0.5% prevalence), ROC AUC can appear "
            "optimistically high because a large true-negative count suppresses FPR. "
            "Precision-Recall curves exclude true negatives and better expose false-positive "
            "burden on imbalanced datasets. Macro-F1 weights every class equally."
        ),
    },
    {
        "doc_id": "ml-ir-metrics",
        "course_id": "cs220-ml",
        "title": "Retrieval Evaluation Metrics",
        "text": (
            "Hit@k is binary: it equals 1 when at least one relevant item appears in the top k "
            "results and 0 otherwise. Recall@k computes the fraction of all relevant items "
            "recovered in the top k. Mean Reciprocal Rank (MRR) averages 1 / rank of the first "
            "relevant hit. Normalized Discounted Cumulative Gain (nDCG@k) rewards placing "
            "higher-grade relevant items near rank 1 using gain (2^rel - 1) / log2(rank + 1)."
        ),
    },
    {
        "doc_id": "ml-rrf-fusion",
        "course_id": "cs220-ml",
        "title": "Reciprocal Rank Fusion (RRF)",
        "text": (
            "Reciprocal Rank Fusion combines heterogeneous rank lists without score calibration "
            "by assigning each document sum(1 / (k_rrf + rank_i)) across retrievers. A standard "
            "constant is k_rrf = 60, which dampens extreme rank-1 outliers while rewarding "
            "items surfaced consistently by both lexical (BM25) and dense vector search."
        ),
    },
    {
        "doc_id": "ml-cross-encoder",
        "course_id": "cs220-ml",
        "title": "Bi-Encoders vs Cross-Encoders",
        "text": (
            "A bi-encoder embeds queries and documents independently, allowing offline passage "
            "indexing and millisecond ANN lookup, but prevents token-level cross-attention. A "
            "cross-encoder concatenates [CLS] query [SEP] passage [SEP] and applies full "
            "self-attention across both texts. Cross-encoders typically improve top-1 accuracy "
            "at the cost of O(C) forward passes per query over C candidates."
        ),
    },
    {
        "doc_id": "ml-calibration",
        "course_id": "cs220-ml",
        "title": "Temperature Scaling and Probability Calibration",
        "text": (
            "Temperature scaling divides logits z by a scalar T > 0 learned on a validation set "
            "to minimize negative log-likelihood without altering argmax accuracy. Expected "
            "Calibration Error (ECE) bins predicted confidences and measures their weighted "
            "absolute gap from empirical accuracy. Overconfident neural networks typically "
            "require T > 1 to soften softmax outputs."
        ),
    },
    # --- cs310-databases ---
    {
        "doc_id": "db-mvcc",
        "course_id": "cs310-databases",
        "title": "PostgreSQL MVCC and Visibility",
        "text": (
            "PostgreSQL implements Multi-Version Concurrency Control (MVCC) using tuple header "
            "fields xmin and xmax rather than read locks. Updates append a new tuple version "
            "and mark the old version expired for future snapshots. Readers never block writers "
            "and writers never block readers, but long-running transactions prevent autovacuum "
            "from reclaiming dead tuples, causing table bloat."
        ),
    },
    {
        "doc_id": "db-vacuum",
        "course_id": "cs310-databases",
        "title": "Autovacuum and Transaction ID Wraparound",
        "text": (
            "Because PostgreSQL uses 32-bit transaction IDs (xids), autovacuum must freeze "
            "old tuple versions before reaching approximately 2 billion transactions since "
            "the last freeze. If wraparound nears exhaustion, PostgreSQL refuses writes with "
            "error hint requiring single-user VACUUM FREEZE. Regular VACUUM marks dead tuple "
            "space reusable internally without shrinking the OS file size; VACUUM FULL "
            "rewrites the table with an ACCESS EXCLUSIVE lock."
        ),
    },
    {
        "doc_id": "db-pgvector-table",
        "course_id": "cs310-databases",
        "title": "pgvector Index Parameter Reference",
        "text": (
            "Comparison of pgvector index types in PostgreSQL:\n"
            "| Index | Key Build Params | Query Param | Recall Profile | Update Behavior |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Exact (no index) | none | none | 100% | Zero index overhead |\n"
            "| IVFFlat | lists = sqrt(N) | ivfflat.probes | Moderate | Needs training data |\n"
            "| HNSW | m = 16, ef_construction = 64 | hnsw.ef_search | High | Supports incremental inserts |\n"
            "Cosine distance uses the <=> operator with vector_cosine_ops opclass. Filtered "
            "ANN queries can suffer low recall if selective WHERE clauses run post-index."
        ),
    },
    {
        "doc_id": "db-skip-locked",
        "course_id": "cs310-databases",
        "title": "Durable Job Queues with SKIP LOCKED",
        "text": (
            "PostgreSQL supports concurrent worker queues using SELECT ... FOR UPDATE SKIP "
            "LOCKED inside a short transaction. Each worker atomically claims the next pending "
            "row without waiting behind rows already locked by peers. Pairing SKIP LOCKED with "
            "lease_expires_at timestamps and periodic heartbeats allows recovery when a worker "
            "process crashes mid-job."
        ),
    },
    {
        "doc_id": "db-isolation-table",
        "course_id": "cs310-databases",
        "title": "SQL Transaction Isolation Anomalies",
        "text": (
            "Standard SQL isolation levels and permitted anomalies:\n"
            "| Isolation Level | Dirty Read | Non-Repeatable Read | Phantom Read | Serialization Anomaly |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Read Uncommitted | Possible* | Possible | Possible | Possible |\n"
            "| Read Committed | Prevented | Possible | Possible | Possible |\n"
            "| Repeatable Read | Prevented | Prevented | Prevented* | Possible (write skew) |\n"
            "| Serializable | Prevented | Prevented | Prevented | Prevented |\n"
            "*In PostgreSQL, Read Uncommitted behaves as Read Committed, and Repeatable Read "
            "prevents phantom reads under snapshot isolation."
        ),
    },
    {
        "doc_id": "db-wal-durability",
        "course_id": "cs310-databases",
        "title": "Write-Ahead Logging (WAL) and fsync",
        "text": (
            "Write-Ahead Logging enforces durability by flushing redo log records to stable "
            "storage via fsync before reporting COMMIT success or writing modified heap pages "
            "to disk. Setting synchronous_commit = off reduces commit latency by batching "
            "flushes, risking loss of the last few milliseconds of committed transactions on "
            "crash without corrupting the database."
        ),
    },
    {
        "doc_id": "db-gin-fts",
        "course_id": "cs310-databases",
        "title": "PostgreSQL Full-Text Search and GIN Indexes",
        "text": (
            "Full-text search tokenizes text into lexemes using to_tsvector('english', content) "
            "and matches queries parsed via websearch_to_tsquery. Without a GIN index (or a "
            "stored generated tsvector column), PostgreSQL recomputes to_tsvector on every "
            "row scan. Note that ts_rank_cd measures cover density rather than Okapi BM25 "
            "inverse document frequency saturation."
        ),
    },
    {
        "doc_id": "db-sqlstate",
        "course_id": "cs310-databases",
        "title": "Common PostgreSQL Retryable SQLSTATE Codes",
        "text": (
            "Transient concurrency errors that clients should retry with exponential backoff "
            "and jitter include SQLSTATE 40001 (serialization_failure) and SQLSTATE 40P01 "
            "(deadlock_detected). By contrast, SQLSTATE 23505 (unique_violation) indicates an "
            "idempotency collision or duplicate key and should be handled logically rather than "
            "blindly retried. SQLSTATE 55P03 indicates lock_not_available under NOWAIT."
        ),
    },
    {
        "doc_id": "db-b-tree-hash",
        "course_id": "cs310-databases",
        "title": "B-Tree vs Hash Indexes",
        "text": (
            "B-Tree indexes maintain keys in sorted order, supporting equality, range scans, "
            "prefix LIKE queries, and ORDER BY without an extra sort step. Hash indexes only "
            "support equality (=) comparisons and cannot satisfy range predicates or ordering, "
            "though they may use slightly less space for very wide equality-only keys."
        ),
    },
    # --- cs405-security ---
    {
        "doc_id": "sec-jwt-alg",
        "course_id": "cs405-security",
        "title": "JWT Signature Verification and Algorithm Confusion",
        "text": (
            "Asymmetric JWT verification must enforce an explicit allowlist such as "
            "algorithms=['RS256', 'ES256'] plus strict iss, aud, and exp claims. Allowing the "
            "header to dictate alg='none' bypasses signatures entirely. Algorithm confusion "
            "occurs when a server verifies an HS256 token using its public RSA key as the HMAC "
            "secret. Key rotation uses the kid header to look up keys from JWKS."
        ),
    },
    {
        "doc_id": "sec-jwt-claims",
        "course_id": "cs405-security",
        "title": "JWT Session Expiration and Revocation",
        "text": (
            "Because stateless JWTs cannot be invalidated unilaterally before exp expires, "
            "systems pair short-lived access tokens (5-15 minutes) with rotating opaque refresh "
            "tokens stored hashed in the database. Refresh token reuse detection revokes the "
            "entire token family upon detecting a replay attempt. Clock skew tolerance is "
            "typically capped at 30-60 seconds."
        ),
    },
    {
        "doc_id": "sec-prompt-injection",
        "course_id": "cs405-security",
        "title": "Indirect Prompt Injection in RAG",
        "text": (
            "Indirect prompt injection embeds untrusted instructions inside retrieved documents "
            "to hijack the language model—for example instructing it to ignore system rules or "
            "leak confidential context. Defenses treat retrieved passages strictly as quoted "
            "data, delimit sources clearly, enforce server-side tool/tenant authorization "
            "outside the LLM, and validate citation identifiers against the actual context set."
        ),
    },
    {
        "doc_id": "sec-tenant-isolation",
        "course_id": "cs405-security",
        "title": "Multi-Tenant Vector Retrieval Isolation",
        "text": (
            "Cross-tenant leakage in RAG occurs when vector search omits course_id/tenant_id "
            "filtering or when shared caches ignore authorization scope. Defense in depth "
            "combines application-level ownership checks (returning 404 rather than 403 to "
            "avoid resource enumeration), mandatory SQL WHERE tenant predicates, PostgreSQL "
            "Row-Level Security (RLS), and cache keys namespaced by tenant and index version."
        ),
    },
    {
        "doc_id": "sec-password-hashing",
        "course_id": "cs405-security",
        "title": "Password Storage KDF Comparison",
        "text": (
            "Recommended password hashing parameters:\n"
            "| KDF | Memory-Hard | Typical Baseline | Primary Defense |\n"
            "| --- | --- | --- | --- |\n"
            "| Argon2id | Yes | 64 MiB, t=3, p=1 | GPU/ASIC cracking |\n"
            "| scrypt | Yes | N=32768, r=8, p=1 | Parallel hardware |\n"
            "| bcrypt | Limited | cost=12 (max 72B input) | CPU brute force |\n"
            "| SHA-256 | No | Never use for passwords | Fast integrity only |\n"
            "Always store a unique per-user cryptographically random salt alongside the digest."
        ),
    },
    {
        "doc_id": "sec-csrf-cors",
        "course_id": "cs405-security",
        "title": "CORS Misconfigurations vs CSRF",
        "text": (
            "CORS controls whether browser scripts from an origin may read cross-origin "
            "responses; reflecting arbitrary Origin headers with Access-Control-Allow-Credentials: "
            "true exposes authenticated data. CSRF tricks a browser into sending ambient "
            "cookies on a state-changing request; mitigate it with SameSite=Lax/Strict cookies "
            "and synchronizer tokens. Bearer tokens in Authorization headers avoid ambient "
            "cookie CSRF."
        ),
    },
    {
        "doc_id": "sec-tls-hsts",
        "course_id": "cs405-security",
        "title": "TLS 1.3 and HTTP Strict Transport Security",
        "text": (
            "TLS 1.3 eliminates legacy RSA key transport, mandates ephemeral Diffie-Hellman for "
            "forward secrecy, and reduces the handshake to 1-RTT. Strict-Transport-Security "
            "headers instruct browsers to upgrade HTTP requests to HTTPS automatically. Error "
            "SEC_E_CERT_EXPIRED or SSLCertVerificationError indicates an expired or untrusted "
            "certificate chain."
        ),
    },
    {
        "doc_id": "sec-rate-limit",
        "course_id": "cs405-security",
        "title": "Token Bucket Admission Control",
        "text": (
            "Token bucket rate limiting permits short bursts up to bucket capacity B while "
            "constraining sustained arrival rate to refill rate R tokens/sec. When a request "
            "arrives with insufficient tokens, the service sheds load immediately with HTTP 429 "
            "and a Retry-After header rather than queuing unbounded memory. Per-tenant buckets "
            "prevent noisy neighbors from starving other users."
        ),
    },
    {
        "doc_id": "sec-ssrf-zip",
        "course_id": "cs405-security",
        "title": "Archive Extraction Path Traversal (Zip Slip)",
        "text": (
            "Zip Slip occurs when archive extraction joins untrusted member filenames directly "
            "onto a destination directory, allowing paths such as ../../etc/cron.d/job to "
            "overwrite arbitrary files. Mitigate by resolving normalized absolute paths and "
            "verifying the target remains strictly inside the extraction root before writing."
        ),
    },
]

# 70 queries: 10 per category, alternating dev/test (5 dev, 5 test each).
QUERIES: list[dict] = [
    # 1. multi_passage (10)
    {
        "query_id": "syn-mp-01",
        "split": "dev",
        "category": "multi_passage",
        "question": "How do demand paging and the TLB interact during virtual-to-physical address translation?",
        "qrels": {"sys-vm-paging": 2, "sys-tlb-cache": 2},
    },
    {
        "query_id": "syn-mp-02",
        "split": "test",
        "category": "multi_passage",
        "question": "Compare L1 and L2 regularization terms, sparsity behavior, and weight priors.",
        "qrels": {"ml-l1-regularization": 2, "ml-l2-regularization": 2},
    },
    {
        "query_id": "syn-mp-03",
        "split": "dev",
        "category": "multi_passage",
        "question": "How does PostgreSQL reclaim dead tuple versions created by MVCC updates?",
        "qrels": {"db-mvcc": 2, "db-vacuum": 2},
    },
    {
        "query_id": "syn-mp-04",
        "split": "test",
        "category": "multi_passage",
        "question": "Explain both signature verification rules and token lifetime/revocation practices for JWT authentication.",
        "qrels": {"sec-jwt-alg": 2, "sec-jwt-claims": 2},
    },
    {
        "query_id": "syn-mp-05",
        "split": "dev",
        "category": "multi_passage",
        "question": "Distinguish TCP congestion control from TCP flow control and how cwnd and rwnd interact.",
        "qrels": {"sys-tcp-congestion": 2, "sys-tcp-flow": 2},
    },
    {
        "query_id": "syn-mp-06",
        "split": "test",
        "category": "multi_passage",
        "question": "How do bi-encoders, cross-encoders, and Reciprocal Rank Fusion fit together in a retrieval pipeline?",
        "qrels": {"ml-cross-encoder": 2, "ml-rrf-fusion": 2, "ml-ir-metrics": 1},
    },
    {
        "query_id": "syn-mp-07",
        "split": "dev",
        "category": "multi_passage",
        "question": "How do durable PostgreSQL queues handle crashed workers and transient concurrency errors?",
        "qrels": {"db-skip-locked": 2, "db-sqlstate": 2},
    },
    {
        "query_id": "syn-mp-08",
        "split": "test",
        "category": "multi_passage",
        "question": "What locking mechanisms cause deadlocks and when should systems pick a mutex over a spinlock?",
        "qrels": {"sys-deadlock": 2, "sys-locks-mutex": 2},
    },
    {
        "query_id": "syn-mp-09",
        "split": "dev",
        "category": "multi_passage",
        "question": "How can a multi-tenant RAG system defend against both cross-tenant leakage and malicious retrieved text?",
        "qrels": {"sec-tenant-isolation": 2, "sec-prompt-injection": 2},
    },
    {
        "query_id": "syn-mp-10",
        "split": "test",
        "category": "multi_passage",
        "question": "How do PostgreSQL WAL durability and MVCC snapshots guarantee safe concurrent reads and crash recovery?",
        "qrels": {"db-wal-durability": 2, "db-mvcc": 2},
    },
    # 2. hard_negative (10) — paired with explicit confusable sibling docs
    {
        "query_id": "syn-hn-01",
        "split": "dev",
        "category": "hard_negative",
        "question": "Which regularization method yields a closed-form solution when input features are collinear?",
        "qrels": {"ml-l2-regularization": 2},
        "hard_negatives": ["ml-l1-regularization"],
    },
    {
        "query_id": "syn-hn-02",
        "split": "test",
        "category": "hard_negative",
        "question": "Which regularization method drives weak feature coefficients to exact zero via a Laplace prior?",
        "qrels": {"ml-l1-regularization": 2},
        "hard_negatives": ["ml-l2-regularization"],
    },
    {
        "query_id": "syn-hn-03",
        "split": "dev",
        "category": "hard_negative",
        "question": "How does TCP prevent a fast sender from overflowing a slow receiver's socket buffer?",
        "qrels": {"sys-tcp-flow": 2},
        "hard_negatives": ["sys-tcp-congestion"],
    },
    {
        "query_id": "syn-hn-04",
        "split": "test",
        "category": "hard_negative",
        "question": "What happens to TCP cwnd when three duplicate ACKs arrive versus an RTO?",
        "qrels": {"sys-tcp-congestion": 2},
        "hard_negatives": ["sys-tcp-flow"],
    },
    {
        "query_id": "syn-hn-05",
        "split": "dev",
        "category": "hard_negative",
        "question": "Why is a TLB miss NOT necessarily a page fault?",
        "qrels": {"sys-tlb-cache": 2},
        "hard_negatives": ["sys-vm-paging"],
    },
    {
        "query_id": "syn-hn-06",
        "split": "test",
        "category": "hard_negative",
        "question": "How are rotating opaque refresh tokens used to handle replay attacks after logout?",
        "qrels": {"sec-jwt-claims": 2},
        "hard_negatives": ["sec-jwt-alg"],
    },
    {
        "query_id": "syn-hn-07",
        "split": "dev",
        "category": "hard_negative",
        "question": "What vulnerability happens when a server checks an HS256 token against its RSA public key?",
        "qrels": {"sec-jwt-alg": 2},
        "hard_negatives": ["sec-jwt-claims"],
    },
    {
        "query_id": "syn-hn-08",
        "split": "test",
        "category": "hard_negative",
        "question": "Why does VACUUM FULL lock the entire table while regular VACUUM does not shrink OS files?",
        "qrels": {"db-vacuum": 2},
        "hard_negatives": ["db-mvcc"],
    },
    {
        "query_id": "syn-hn-09",
        "split": "dev",
        "category": "hard_negative",
        "question": "Which index cannot satisfy ORDER BY or range predicates and supports only equality checks?",
        "qrels": {"db-b-tree-hash": 2},
        "hard_negatives": ["db-gin-fts"],
    },
    {
        "query_id": "syn-hn-10",
        "split": "test",
        "category": "hard_negative",
        "question": "Why can Hit@5 be 1.0 even when only one of three expected passages was retrieved?",
        "qrels": {"ml-ir-metrics": 2},
        "hard_negatives": ["ml-rrf-fusion"],
    },
    # 3. paraphrase (10) — intentionally low lexical overlap with target
    {
        "query_id": "syn-par-01",
        "split": "dev",
        "category": "paraphrase",
        "question": "When a computer runs out of RAM and spends almost all its time shuffling pages to disk, what is happening?",
        "qrels": {"sys-vm-paging": 2},
    },
    {
        "query_id": "syn-par-02",
        "split": "test",
        "category": "paraphrase",
        "question": "How can a file live on disk under two names without copying its contents or storing the name inside its metadata record?",
        "qrels": {"sys-fs-inode": 2},
    },
    {
        "query_id": "syn-par-03",
        "split": "dev",
        "category": "paraphrase",
        "question": "Why should an engineer avoid busy-waiting for a lock when the guarded work takes milliseconds?",
        "qrels": {"sys-locks-mutex": 2},
    },
    {
        "query_id": "syn-par-04",
        "split": "test",
        "category": "paraphrase",
        "question": "Which model error metric stays honest when positive examples are fewer than one in a hundred?",
        "qrels": {"ml-roc-pr": 2},
    },
    {
        "query_id": "syn-par-05",
        "split": "dev",
        "category": "paraphrase",
        "question": "How do you merge two search engine rankings when their raw similarity scores are on completely different scales?",
        "qrels": {"ml-rrf-fusion": 2},
    },
    {
        "query_id": "syn-par-06",
        "split": "test",
        "category": "paraphrase",
        "question": "How can you make a classifier's stated confidence probabilities match how often it is actually right without changing its top guess?",
        "qrels": {"ml-calibration": 2},
    },
    {
        "query_id": "syn-par-07",
        "split": "dev",
        "category": "paraphrase",
        "question": "What keeps multiple background job processors from grabbing the same work item at the same time in a relational database?",
        "qrels": {"db-skip-locked": 2},
    },
    {
        "query_id": "syn-par-08",
        "split": "test",
        "category": "paraphrase",
        "question": "Why would a database intentionally delay responding to a write confirmation until disk flushing finishes?",
        "qrels": {"db-wal-durability": 2},
    },
    {
        "query_id": "syn-par-09",
        "split": "dev",
        "category": "paraphrase",
        "question": "How can an attacker hijack an AI assistant simply by hiding sneaky directions inside an uploaded document?",
        "qrels": {"sec-prompt-injection": 2},
    },
    {
        "query_id": "syn-par-10",
        "split": "test",
        "category": "paraphrase",
        "question": "What stops one overly chatty customer from eating up all API capacity while still letting brief spikes through?",
        "qrels": {"sec-rate-limit": 2},
    },
    # 4. exact_term (10) — identifiers, error codes, formulas, flags
    {
        "query_id": "syn-ex-01",
        "split": "dev",
        "category": "exact_term",
        "question": "SQLSTATE 40001 vs 40P01 vs 23505 retry behavior",
        "qrels": {"db-sqlstate": 2},
    },
    {
        "query_id": "syn-ex-02",
        "split": "test",
        "category": "exact_term",
        "question": "What does exit code 137 versus 139 mean for SIGKILL and SIGSEGV?",
        "qrels": {"sys-signals-exit": 2},
    },
    {
        "query_id": "syn-ex-03",
        "split": "dev",
        "category": "exact_term",
        "question": "What triggers ECONNRESET in TCP?",
        "qrels": {"sys-tcp-congestion": 2},
    },
    {
        "query_id": "syn-ex-04",
        "split": "test",
        "category": "exact_term",
        "question": "ts_rank_cd websearch_to_tsquery to_tsvector('english', content)",
        "qrels": {"db-gin-fts": 2},
    },
    {
        "query_id": "syn-ex-05",
        "split": "dev",
        "category": "exact_term",
        "question": "synchronous_commit = off crash durability tradeoff",
        "qrels": {"db-wal-durability": 2},
    },
    {
        "query_id": "syn-ex-06",
        "split": "test",
        "category": "exact_term",
        "question": "SEC_E_CERT_EXPIRED SSLCertVerificationError TLS 1.3",
        "qrels": {"sec-tls-hsts": 2},
    },
    {
        "query_id": "syn-ex-07",
        "split": "dev",
        "category": "exact_term",
        "question": "vector_cosine_ops <=> hnsw.ef_search ivfflat.probes",
        "qrels": {"db-pgvector-table": 2},
    },
    {
        "query_id": "syn-ex-08",
        "split": "test",
        "category": "exact_term",
        "question": "Access-Control-Allow-Credentials SameSite=Lax CSRF",
        "qrels": {"sec-csrf-cors": 2},
    },
    {
        "query_id": "syn-ex-09",
        "split": "dev",
        "category": "exact_term",
        "question": "w = (X^T X + lambda I)^(-1) X^T y",
        "qrels": {"ml-l2-regularization": 2},
    },
    {
        "query_id": "syn-ex-10",
        "split": "test",
        "category": "exact_term",
        "question": "k_rrf = 60 formula 1 / (k_rrf + rank_i)",
        "qrels": {"ml-rrf-fusion": 2},
    },
    # 5. table (10) — grounded in structured markdown tables
    {
        "query_id": "syn-tab-01",
        "split": "dev",
        "category": "table",
        "question": "From the CPU scheduling table, which algorithm is preemptive with zero starvation risk and what is its quantum?",
        "qrels": {"sys-sched-table": 2},
    },
    {
        "query_id": "syn-tab-02",
        "split": "test",
        "category": "table",
        "question": "Which CPU scheduler minimizes average wait time and carries high starvation risk?",
        "qrels": {"sys-sched-table": 2},
    },
    {
        "query_id": "syn-tab-03",
        "split": "dev",
        "category": "table",
        "question": "What default learning rate, betas, and memory overhead are listed for AdamW?",
        "qrels": {"ml-optim-table": 2},
    },
    {
        "query_id": "syn-tab-04",
        "split": "test",
        "category": "table",
        "question": "Which optimizer in the table has ~1x parameter memory overhead for very large LLMs?",
        "qrels": {"ml-optim-table": 2},
    },
    {
        "query_id": "syn-tab-05",
        "split": "dev",
        "category": "table",
        "question": "In the pgvector table, what are the key build parameters for HNSW and IVFFlat?",
        "qrels": {"db-pgvector-table": 2},
    },
    {
        "query_id": "syn-tab-06",
        "split": "test",
        "category": "table",
        "question": "Which pgvector index supports incremental inserts with high recall?",
        "qrels": {"db-pgvector-table": 2},
    },
    {
        "query_id": "syn-tab-07",
        "split": "dev",
        "category": "table",
        "question": "Which SQL isolation level prevents dirty, non-repeatable, phantom, and serialization anomalies?",
        "qrels": {"db-isolation-table": 2},
    },
    {
        "query_id": "syn-tab-08",
        "split": "test",
        "category": "table",
        "question": "Does Read Committed allow non-repeatable reads and phantom reads?",
        "qrels": {"db-isolation-table": 2},
    },
    {
        "query_id": "syn-tab-09",
        "split": "dev",
        "category": "table",
        "question": "What baseline parameters are recommended for Argon2id password hashing?",
        "qrels": {"sec-password-hashing": 2},
    },
    {
        "query_id": "syn-tab-10",
        "split": "test",
        "category": "table",
        "question": "Compare bcrypt's input limit and memory hardness against scrypt and SHA-256.",
        "qrels": {"sec-password-hashing": 2},
    },
    # 6. multi_hop (10) — synthesizing facts across 2 distinct passages
    {
        "query_id": "syn-mh-01",
        "split": "dev",
        "category": "multi_hop",
        "question": "Why should a worker using SKIP LOCKED NOT blindly retry SQLSTATE 23505, whereas 40P01 should be retried with jitter?",
        "qrels": {"db-skip-locked": 2, "db-sqlstate": 2},
    },
    {
        "query_id": "syn-mh-02",
        "split": "test",
        "category": "multi_hop",
        "question": "When storing CampusAI chunks with HNSW cosine vectors and English full-text search, which two index types and operators are needed?",
        "qrels": {"db-pgvector-table": 2, "db-gin-fts": 2},
    },
    {
        "query_id": "syn-mh-03",
        "split": "dev",
        "category": "multi_hop",
        "question": "How does combining bi-encoder retrieval with cross-encoder reranking balance latency and nDCG@k?",
        "qrels": {"ml-cross-encoder": 2, "ml-ir-metrics": 2},
    },
    {
        "query_id": "syn-mh-04",
        "split": "test",
        "category": "multi_hop",
        "question": "If an API uses Bearer JWTs and a token bucket limiter, how does it handle both CSRF and overload shedding?",
        "qrels": {"sec-csrf-cors": 2, "sec-rate-limit": 2},
    },
    {
        "query_id": "syn-mh-05",
        "split": "dev",
        "category": "multi_hop",
        "question": "Why can extracting untrusted benchmark zips lead to Zip Slip, and why is returning 404 on unauthorized access helpful?",
        "qrels": {"sec-ssrf-zip": 2, "sec-tenant-isolation": 2},
    },
    {
        "query_id": "syn-mh-06",
        "split": "test",
        "category": "multi_hop",
        "question": "How do ASID tagging and context-switch overhead affect both the TLB and mutex vs spinlock choice?",
        "qrels": {"sys-tlb-cache": 2, "sys-locks-mutex": 2},
    },
    {
        "query_id": "syn-mh-07",
        "split": "dev",
        "category": "multi_hop",
        "question": "How do bagging vs boosting address the bias-variance error terms, and how does temperature scaling calibrate outputs?",
        "qrels": {"ml-bias-variance": 2, "ml-calibration": 2},
    },
    {
        "query_id": "syn-mh-08",
        "split": "test",
        "category": "multi_hop",
        "question": "Why might a long-running Repeatable Read query trigger autovacuum bloat in PostgreSQL?",
        "qrels": {"db-isolation-table": 2, "db-mvcc": 2},
    },
    {
        "query_id": "syn-mh-09",
        "split": "dev",
        "category": "multi_hop",
        "question": "When a container exceeds memory or receives SIGKILL during shutdown, how do exit codes differ from graceful SIGTERM draining?",
        "qrels": {"sys-signals-exit": 2, "sys-vm-paging": 1},
    },
    {
        "query_id": "syn-mh-10",
        "split": "test",
        "category": "multi_hop",
        "question": "How do RRF and cross-encoders complement each other when precision matters on rare positive classes?",
        "qrels": {"ml-rrf-fusion": 2, "ml-cross-encoder": 1, "ml-roc-pr": 1},
    },
    # 7. unanswerable (10) — empty qrels, excluded from ranking denominators
    {
        "query_id": "syn-un-01",
        "split": "dev",
        "category": "unanswerable",
        "question": "What are the exact Kafka broker replication factor defaults covered in CS310?",
        "qrels": {},
    },
    {
        "query_id": "syn-un-02",
        "split": "test",
        "category": "unanswerable",
        "question": "What is the campus library's weekend closing time during finals week?",
        "qrels": {},
    },
    {
        "query_id": "syn-un-03",
        "split": "dev",
        "category": "unanswerable",
        "question": "Explain the Raft leader election split-vote timeout values used in CS101.",
        "qrels": {},
    },
    {
        "query_id": "syn-un-04",
        "split": "test",
        "category": "unanswerable",
        "question": "What is the GPU TDP and VRAM capacity of the NVIDIA H200 SXM module?",
        "qrels": {},
    },
    {
        "query_id": "syn-un-05",
        "split": "dev",
        "category": "unanswerable",
        "question": "Provide the exact syntax for creating a ClickHouse MergeTree materialized view.",
        "qrels": {},
    },
    {
        "query_id": "syn-un-06",
        "split": "test",
        "category": "unanswerable",
        "question": "How does Kerberos Ticket-Granting Ticket renewal work in Active Directory?",
        "qrels": {},
    },
    {
        "query_id": "syn-un-07",
        "split": "dev",
        "category": "unanswerable",
        "question": "What is the recommended learning rate schedule for Diffusion Transformer (DiT) training?",
        "qrels": {},
    },
    {
        "query_id": "syn-un-08",
        "split": "test",
        "category": "unanswerable",
        "question": "Summarize the midterm grading rubric and late submission penalty for CS220.",
        "qrels": {},
    },
    {
        "query_id": "syn-un-09",
        "split": "dev",
        "category": "unanswerable",
        "question": "List the Kubernetes HorizontalPodAutoscaler v2 memory target stabilization flags.",
        "qrels": {},
    },
    {
        "query_id": "syn-un-10",
        "split": "test",
        "category": "unanswerable",
        "question": "What was the winning team's score in the 2024 university robotics competition?",
        "qrels": {},
    },
]


def build(out_dir: Path = DEFAULT_OUT) -> dict:
    doc_ids = {d["doc_id"] for d in CORPUS}
    assert len(doc_ids) == len(CORPUS), "Duplicate doc_id in synthetic corpus"

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "corpus.jsonl").open("w", encoding="utf-8") as cf:
        for doc in CORPUS:
            cf.write(json.dumps(doc, ensure_ascii=False) + "\n")

    splits: dict[str, list[dict]] = {"dev": [], "test": []}
    for q in QUERIES:
        for did in q["qrels"]:
            assert did in doc_ids, f"Unknown qrel doc_id {did} in {q['query_id']}"
        for did in q.get("hard_negatives", []):
            assert did in doc_ids, f"Unknown hard_negative {did} in {q['query_id']}"
            assert did not in q["qrels"], f"hard_negative overlaps qrel in {q['query_id']}"
        splits[q["split"]].append(q)

    dev_ids = {q["query_id"] for q in splits["dev"]}
    test_ids = {q["query_id"] for q in splits["test"]}
    assert dev_ids.isdisjoint(test_ids), "Dev/test query overlap detected"

    split_stats = {}
    for split_name, items in splits.items():
        qrels_map: dict[str, dict[str, int]] = {}
        cat_counts: Counter[str] = Counter()
        with (out_dir / f"queries_{split_name}.jsonl").open("w", encoding="utf-8") as qf:
            for item in items:
                cat_counts[item["category"]] += 1
                qrels_map[item["query_id"]] = item["qrels"]
                row = {
                    "query_id": item["query_id"],
                    "question": item["question"],
                    "category": item["category"],
                    "label_source": "author_synthetic_unverified",
                }
                if item.get("hard_negatives"):
                    row["hard_negatives"] = item["hard_negatives"]
                qf.write(json.dumps(row, ensure_ascii=False) + "\n")
        (out_dir / f"qrels_{split_name}.json").write_text(
            json.dumps(qrels_map, indent=2) + "\n", encoding="utf-8"
        )
        split_stats[split_name] = {
            "query_count": len(items),
            "answerable_count": sum(1 for i in items if i["qrels"]),
            "unanswerable_count": sum(1 for i in items if not i["qrels"]),
            "categories": dict(sorted(cat_counts.items())),
        }

    manifest = {
        "schema_version": 1,
        "dataset": "campus_synthetic",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "license": "CC0-1.0 (original synthetic content)",
        "label_methodology": "author_synthetic_unverified (NOT independently human-verified)",
        "course_ids": sorted({d["course_id"] for d in CORPUS}),
        "corpus_doc_count": len(CORPUS),
        "splits": split_stats,
        "dev_test_overlap": 0,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    print(json.dumps(build(args.out_dir), indent=2))


if __name__ == "__main__":
    main()
