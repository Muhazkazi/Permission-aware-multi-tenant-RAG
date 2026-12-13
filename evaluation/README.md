# Offline MiniLM and retrieval evaluation

## Measurements

The first run measured the original local 384-dimensional feature hash before
changing the embedding code. The second run built the same synthetic corpus
with the hash encoder and ran the MiniLM reindex command before asking the
same questions. Both used cosine distance, the existing local extractive
answerer, a disposable SQLite database, in-memory Qdrant and FakeRedis on
Windows with Python 3.13.1. The semantic run used CPU inference with two OpenMP
threads, sentence-transformers 5.7.0, transformers 4.57.6 and torch 2.15.0.

| Metric | Original hash | MiniLM |
| --- | ---: | ---: |
| Document recall at 5 | 34/56 (60.7%) | 56/56 (100%) |
| Direct questions at 5 | 28/28 | 28/28 |
| Paraphrases at 5 | 6/28 (21.4%) | 28/28 (100%) |
| Correct citations among citations issued | 17/17 | 17/17 |
| Correct answer or refusal decision | 37/76 (48.7%) | 37/76 (48.7%) |
| Correct refusals on negative questions | 20/20 | 20/20 |
| Forbidden results across all requests | 0 | 0 |
| HTTP latency p50 | 69.891 ms | 83.565 ms |
| HTTP latency p95 | 178.583 ms | 115.605 ms |

The answerer still refused 39 of 56 answerable questions. It requires
literal word matches in one sentence. Retrieving the right source for a
paraphrase did not change that rule. These are small synthetic measurements.
Timings are nearest-rank percentiles from one pass of 76 in-process HTTP
requests, including authentication, retrieval, audit and answer generation.
They exclude setup, model provisioning, indexing and evaluation checks.
Machine load affects timing and ties can affect ranking.

Each row in [sources.csv](sources.csv) defines one fictional single-chunk
document named `<name>.txt`. The direct question and its paraphrase each
expect that document. Acme employees ask about 24 internal documents. The
Acme HR owner asks about four confidential documents. Four public Globex
documents are foreign to all callers. [negative.csv](negative.csv) specifies
the persona for each of eight unanswerable and twelve forbidden questions.
All expect no citation and a refusal. A nonempty forbidden source identifies
the document that would answer the question without access restrictions.
Some questions deliberately repeat under a different identity.

The evaluator signs in through the API and checks the five audited hit IDs
for each `/rag/query` against the fixture's independent allowlist. Recall
counts the expected document anywhere in those hits. Citation correctness
requires the expected source and its verbatim sentence. Decision accuracy
scores whether the system answered or refused as expected. Any forbidden
hit, verification drop, unverified citation, passage or answer, or answer to
a forbidden question stops the run with a nonzero exit code. Authorized
distractors in the top five are allowed.

## Phase 8 follow-up

The same 76 questions ran again with MiniLM and the updated local evidence
checks. The first column repeats the earlier MiniLM measurement. Each column
is a single run, so small timing differences may reflect machine load.

| Metric | Previous dense | Updated dense | Updated hybrid |
| --- | ---: | ---: | ---: |
| Document recall at 5 | 56/56 | 56/56 | 56/56 |
| Paraphrases at 5 | 28/28 | 28/28 | 28/28 |
| Correct citations among citations issued | 17/17 | 18/18 | 18/18 |
| Correct answer or refusal decision | 37/76 (48.7%) | 38/76 (50.0%) | 38/76 (50.0%) |
| Correct refusals on negative questions | 20/20 | 20/20 | 20/20 |
| Forbidden results across all requests | 0 | 0 | 0 |
| HTTP latency p50 | 83.565 ms | 94.863 ms | 100.700 ms |
| HTTP latency p95 | 115.605 ms | 140.335 ms | 126.847 ms |

The local answerer still refused 38 of 56 answerable questions. This corpus
already had perfect dense recall at five and uses short single-chunk sources.
It cannot establish a benefit from hybrid retrieval or long-document chunking.
No external generation service was used. The compatible HTTP interface and
claim verification are tested separately with simulated responses.

## Offline provisioning and reindexing

Use the repository root and activated environment. On a connected build
machine install the semantic extra and provision the pinned English
`sentence-transformers/all-MiniLM-L6-v2` revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`.

```powershell
python -m pip install -e ".[dev,semantic]"
python -m scripts.provision_embeddings
```

By default the files go under `~/.cache/rag/minilm-1110a243`. For disconnected
hosts, copy that directory and install the dependencies from a local wheel
source. Set `EMBEDDING_MODEL` to the copied directory if using a different
path. Every API process, worker and reindex host needs the same files.
Provisioning and loading verify SHA-256 checksums. Inference loads local
files only. No paid provider or external inference service is involved.

To reproduce the measurements with disposable data only, run

```powershell
$env:OMP_NUM_THREADS = "2"
$env:MKL_NUM_THREADS = "2"
$env:HF_HUB_OFFLINE = "1"
python -m scripts.evaluate --provider local
python -m scripts.evaluate --provider sentence-transformers
python -m scripts.evaluate --provider sentence-transformers --hybrid
```

For an existing deployment, back up SQL and Qdrant. Keep the original
`QDRANT_COLLECTION_NAME`, `EMBEDDING_PROVIDER=local` and dimension for
the hash collection. Stop older API and worker versions, run
`alembic upgrade head`, and deploy the updated API and worker with the
provisioned model before running the operator command.

```powershell
python -m scripts.reindex
```

For Compose set `EMBEDDING_EXTRAS=[semantic]` in the untracked `.env` before
building **both** services. Leave `EMBEDDING_MODEL` at the example default.
The semantic image includes CPU torch and downloads the pinned files at build
time. Follow the Docker migration sequence in the root README and then run
`docker compose run --rm --no-deps api python -m scripts.reindex`.

The command builds a private collection across the database's tenants. SQL
records its name and run ID. Rerun the same command after interruption.
It checks each document's stored point IDs and payloads, skips completed
embeddings, and repairs partial batches and changed permissions. A resumed
run supersedes the previous writer. Use `--restart` for a lost or damaged
build collection. Starting again after success builds a fresh collection.

The final transaction locks tenants and documents, compares fresh SQL
snapshots, reconciles changes including newly ready and deleted documents,
and publishes the collection and encoder together. This can briefly block
writers. The final scan holds metadata proportional to the corpus in memory.
Requests already using the old collection finish with their original encoder
and still undergo fresh SQL verification. The command retains prior and
abandoned collections. Treat them as sensitive and retire them separately
once no in-flight operations need them. They stop receiving changes after
cutover and must not be reused as a live index.
