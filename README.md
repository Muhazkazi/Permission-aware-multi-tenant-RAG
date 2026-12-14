# Permission-Aware Multi-Tenant RAG

Folio answers questions about a company’s TXT, PDF and DOCX files with citations to passages the reader can access. FastAPI checks the caller’s identity, Qdrant filters by tenant and permissions before ranking, and a fresh SQL check verifies each hit. The API commits the retrieval audit before returning results or calling a model.

```mermaid
flowchart LR
    A["Verify JWT<br/>Check session and roles"] --> B["SQL<br/>Allowed documents"]
    B --> C["Qdrant<br/>Filter, then rank"]
    C --> D["Fresh SQL<br/>Recheck each hit<br/>Load allowed text"]
    D --> E{"Audit<br/>committed?"}
    E -->|Yes| F["Return hits or<br/>a cited answer"]
    E -->|No| G["Stop with 503"]
```

## Results

| Measurement | Observed result | Conditions |
|---|---:|---|
| [Adversarial search and answers](scripts/run_benchmarks.py) | **0 leaks / 594 requests** | SQLite, in-memory Qdrant, local answers |
| [Backend pytest suite](tests) | **612 passed** | SQLite, in-memory Qdrant, FakeRedis |
| [Raw vector query](scripts/scale_benchmark.py) | 7.395 / 30.482 ms | Qdrant server, unfiltered benchmark baseline |
| Document allowlist | 3.833 / 6.109 ms | SQLite file |
| Filtered ranking and ACL drift check | 18.656 / 46.7 ms | Qdrant server over loopback HTTP |
| Recheck access and load passages | 10.81 / 14.802 ms | SQLite file |
| Authenticated search with audit | 90.709 / 123.51 ms | TestClient, SQLite and Qdrant server |
| Revoke direct access → first safe result | 156.299 ms | Same setup and JWT, one observation |
| [Full search under load](docs/phase-11.md#results-on-december-13-2026) | 1,416.144 / 7,013.495 ms | MySQL and Qdrant server, 50 clients |

Paired times show **p50 / p95** (median and 95th percentile). The December 14, 2026 [scale run](docs/operations.md#run-the-scale-benchmark) used 5,000 synthetic chunks, five results per search and 100 sequential samples per stage after warmup. The raw query ran separately. Revocation timing includes the revoke call, SQL commit, vector synchronization and the first response excluding the document.

The December 13 [load test](scripts/load_test.py) measured 500 loopback HTTP searches over 100,000 chunks. Both runs exclude answer generation.

## Quick start

From a clean clone with Python 3.11+ and `uv` installed, run this command at the repository root to exercise the API with fictional companies and documents.

```powershell
uv run --no-project --with ".[dev]" python -m scripts.run_benchmarks --format json
```

The command installs dependencies in an isolated environment, seeds temporary data, signs in as each persona and prints JSON. Check `leaking_responses` and `adversarial_requests`. It needs no Docker services or `.env` and exits after the run. For an interactive session, follow the [seeded Docker demo](docs/operations.md#dedicated-docker-compose-staging) and [browser walkthrough](docs/demo-script.md).

## What counted as a leak

The December 14 local run checked each search response and each answer separately. A forbidden document ID, chunk ID, text marker or unauthorized hit or citation counted as a leak. The [benchmark](scripts/run_benchmarks.py) also required expected hits and grounded answers on positive controls so denying every request would fail.

The [run record](docs/final-review.md#backend-and-storage) breaks down the requests across three companies. There were 324 tenant, role and injection probes, 6 after revocation, 30 ready-document controls, 18 admin requests without read access and 72 each for processing, failed and deleted documents. Setup, pre-revocation checks and timing samples were excluded.

## Screenshots

The browser tests use synthetic data. Open a citation in Ask to compare an answer with the original passage.

![Desktop Ask showing an expense policy answer and citation](docs/screenshots/ask-answer.png)

<a href="docs/screenshots/sign-in.png"><img src="docs/screenshots/sign-in.png" width="30%" alt="Mobile company sign-in"></a>
<a href="docs/screenshots/documents-list.png"><img src="docs/screenshots/documents-list.png" width="30%" alt="Mobile document list in dark mode"></a>
<a href="docs/screenshots/ask-source.png"><img src="docs/screenshots/ask-source.png" width="30%" alt="Mobile citation drawer with the quoted passage"></a>

## Documentation

- [API reference](docs/api.md) covers authentication, document access, uploads, chunking, search, answers and audits.
- [Operations](docs/operations.md) covers local setup, Docker, migrations, benchmarks and monitoring.
- [Architecture](docs/architecture.md) and the [threat model](docs/threat-model.md) explain trust boundaries and failure modes.
- [Frontend setup](frontend/README.md) and the [build guide](docs/build-guide.md) cover development and testing.

## Limitations

- **Local demos only.** Use fictional data. Anyone who can reach the demo can use its sample admin accounts.
- **No independent security review.** The probes cover known markers and scenarios. The [final review](docs/final-review.md) leaves production database grants, backup expiry and replaying company closures after a restore unverified.
- **Revocation has a boundary.** A change committed after the fresh SQL check applies to the next search. It cannot retract passages already delivered.
- **Accessibility testing is automated only.** The [browser review](docs/final-review.md#browser-and-accessibility) includes sampled visual checks. Screen readers, high zoom, assistive input and broader device coverage remain untested.
