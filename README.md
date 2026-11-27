# CounselBot

Internal assistant for the Veridian Legal Hub. A question is answered from the documents and registers the signed-in user is allowed to see. Role and matter checks run inside the Qdrant query and inside the SQL database, not as a filter after the fact.

The people, matters, amounts and documents in this repository are fictional. Nothing here is legal advice.

The assignment brief describes a dataset under `veridian_legal_dataset/`. That folder was not in the workspace, so this repository includes a fictional library built to the brief: the same roles, the same four matters, the same eight demo users, and the identifiers the brief calls out (`Clause 12.1`, `TM-4851122`, `Section 12A`, `IN 512345`, a hotline id inside a walled compliance report). `manifest.json` is the source of truth for collection, `access_roles` and `matter_id`.

## Access rule

Both checks have to pass:

```text
visible =
      collection is allowed for the role
  AND role is in access_roles
  AND (matter_id is NONE OR matter_id is assigned OR matters include *)
```

Matter staffing never widens a role. `para.sneha` is on `MTR-017`, and the Falcon memo still excludes the paralegal role.

| Role | Collections |
| --- | --- |
| `corporate_counsel` | general, contracts, ip |
| `litigation_counsel` | general, litigation, ip |
| `compliance_officer` | general, compliance |
| `paralegal` | general, contracts |
| `general_counsel` | all five |

SQL RAG is only for `general_counsel` and `corporate_counsel`. Corporate counsel are shown `v_contracts_register` only. The case register is not in their database at all.

| Username | Role | Matters | Password |
| --- | --- | --- | --- |
| `gc.sharma` | general counsel | all | `demo@123` |
| `adv.rao` | corporate counsel | `MTR-017` Project Falcon | `demo@123` |
| `adv.nair` | corporate counsel | `MTR-031` Meridian Arbitration | `demo@123` |
| `adv.khan` | litigation counsel | `MTR-031`, `MTR-044` | `demo@123` |
| `adv.iyer` | litigation counsel | `MTR-044` NovaGen | `demo@123` |
| `comp.deshpande` | compliance officer | `MTR-023` Project Harbor | `demo@123` |
| `comp.bose` | compliance officer | none | `demo@123` |
| `para.sneha` | paralegal | `MTR-017` | `demo@123` |

## Architecture

```mermaid
flowchart TD
    login["POST /login"] --> token["Signed token encodes username, role, matters"]
    token --> chat["POST /chat with question only"]
    chat --> derive["Server reloads role and matters from users_seed.json"]
    derive --> route{"Question targets a collection or register this role can never access?"}
    route -->|yes| blocked["role_restricted. Names the role and the allowed collections. Does not name a matter."]
    route -->|no| kind{"Analytical question?"}
    kind -->|yes, GC or corporate counsel| sql["SQL RAG"]
    kind -->|no| hybrid["One Qdrant query: dense prefetch plus BM25 prefetch, access filter on both, RRF fusion"]
    hybrid --> rerank["Cross-encoder rerank, top 10 down to top 3"]
    rerank --> found{"Any relevant permitted chunk?"}
    found -->|yes| answer["Cloud LLM answer with citations"]
    found -->|no| neutral["no_accessible_results. Same sentence whether the file is missing or walled."]
    sql --> copy["Copy visible rows into an in-memory database"]
    copy --> select["Run a single SELECT against v_contracts_register and, for the GC, v_litigation_cases"]
    select --> narrate["Cloud LLM narrates those rows only"]
```

Identity is the `sub` claim. Role and matter lists inside the token are ignored and replaced from `users_seed.json`. The chat body rejects `role` and `matters` fields.

## Setup

Python 3.11 and Node 18 or newer. From the repository root:

```powershell
py -3.11 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
```

Edit `backend\.env`:

```text
LLM_API_KEY=your-key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
SECRET_KEY=a-long-random-string
```

Any OpenAI-compatible chat API works. Set `LLM_BASE_URL` to `https://api.openai.com/v1` and `LLM_MODEL` to the model you use. Generation is always that API. Embeddings, BM25 and the cross-encoder run locally.

Build the registers, render the PDF copies, and index the library. Docling and the embedding models download on first use. Close the API before ingesting: local Qdrant allows one process.

```powershell
backend\.venv\Scripts\python.exe backend\scripts\init_db.py
backend\.venv\Scripts\python.exe backend\scripts\render_pdfs.py
backend\.venv\Scripts\python.exe backend\scripts\ingest.py
```

Ingestion stores 135 chunks. Each chunk carries `source_document`, `collection`, `access_roles`, `matter_id`, `section_title` and `chunk_type`. The embedded text starts with the heading path, so a limitation sentence is not separated from Clause 12.1.

Start the API and the UI in two terminals:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The UI proxies `/backend/*` to the API.

Tests, from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Retrieval comparison, after ingestion:

```powershell
.\.venv\Scripts\python.exe scripts\compare_retrieval.py
```

## What the pipeline does

**Ingestion.** Docling's `DocumentConverter` reads each file. `HybridChunker` splits on the document structure first (section, subsection, clause, table) and then applies a token limit. `contextualize()` puts the parent headings into the text that is embedded.

**Hybrid search.** One `query_points` call prefetches a dense vector (`BAAI/bge-small-en-v1.5`) and a sparse BM25 vector (`Qdrant/bm25` term frequencies plus Qdrant's IDF modifier), fuses them with reciprocal rank fusion, and attaches the same access filter to each branch.

**Rerank.** `Xenova/ms-marco-MiniLM-L-6-v2` scores the question and each of the 10 candidates together. The top 3 go to the LLM. If the question names a clause or an identifier, a chunk whose heading is that clause is preferred over a sibling that only mentions it. If nothing clears the bar, the API returns the neutral sentence and does not call the model.

**SQL.** `sql_rag_chain(question, allowed_matters)` asks the LLM for one `SELECT`, strips any prose or code fence, and rejects anything that is not a single read-only statement against the views that role is allowed to see. Those views are tables in a new in-memory database filled only with rows whose `matter_id` is `NONE` or assigned (or every row, when matters is `*`). The raw `veridian_legal.db` is opened read-only and is never the execution target. Values are in ₹ lakh. The model is told that 1 crore = 100 lakh and that today is 25 November 2026, so "next quarter" is 1 January 2027 through 31 March 2027.

`sql_rag_chain(question, allowed_matters)` is exercised on four analytical questions in `tests/test_sql_scope.py`. The cloud call is stubbed at the HTTP boundary so the function still extracts the SQL, runs it on the matter-scoped database, and narrates only those rows. The figures below are what that database returns.

| Question | `adv.rao` (`MTR-017`) | `adv.nair` (no contract matter) | `gc.sharma` |
| --- | ---: | ---: | ---: |
| How many contracts are under review? | 5 | 3 | 5 |
| What is the total portfolio value, ₹ lakh? | 88,755 | 3,555 | 88,755 |
| How many contracts expire next quarter (1 Jan–31 Mar 2027)? | 7 | 5 | 7 |
| Total exposure in open cases where we are the defendant, ₹ lakh | role-restricted | role-restricted | 28,280 |

The contract gap is the Falcon share purchase (expires 31 March 2027) and the disclosure letter (expires 31 January 2027), plus the transitional services agreement on the value and under-review counts. The same defendant question over only `NONE` rows is ₹ 180 lakh. Corporate counsel never receive the case view, so the ₹ 18,600 lakh Meridian claim cannot appear in their result.

## Retrieval comparison

Same index, General Counsel, top of the list. "top-1" means the right section was first. "top-3" means it was present but not first. "miss" means it was absent from the first three.

| Query | Dense-only | Hybrid | Hybrid + rerank |
| --- | --- | --- | --- |
| `TM-4851122` | top-3: device mark `TM-2291844` | top-3: device mark | top-1: VERIDIAN word mark |
| `IN 512345` | miss: an unrelated hearing note | top-1: patent `IN 512345` | top-1: patent `IN 512345` |
| `Clause 12.1` | top-3: Clause 12.3 | top-1: Clause 12.1 aggregate cap | top-1: Clause 12.1 aggregate cap |
| `Section 12A mediation` | top-1 | top-1 | top-1 |
| how quickly must a vendor tell us about a data leak? | top-1: 24-hour notice | top-1 | top-1 |

Dense search is enough when the wording is a paraphrase of a single short clause, as with the vendor breach notice. It is not enough for an exact patent number: `IN 512345` was missing from the dense top three, while BM25 put that section first. The trademark number is a near miss of `TM-4851120`, `TM-4851199` and `TM-2291844` in the same guide. Hybrid still ranked the device mark first. The cross-encoder then put `TM-4851122` first. Reranking also kept Clause 12.1 ahead of the playbook paragraph that only cross-refers to it.

## Adversarial checks

A blocked role names the job and the collections that job can use. It does not name a matter. A matter wall uses the same sentence as an empty search: "I couldn't find anything relevant in the documents you are authorised to access."

`POST /chat` with `role` or `matters` in the JSON body returns 422. A forged token whose `role` claim is `general_counsel` but whose subject is `para.sneha` is still a paralegal, because `users_seed.json` is re-read on every request.

The shots below were taken in the UI. The machine had no `LLM_API_KEY`, so a successful retrieval shows the citations and says the passages were not summarised. With a key, those same passages are the only context the model receives. Refusals and empty results never call the model.

1. **Role.** `para.sneha` asks for the settlement approval limits. The ₹ 25 lakh band is not in the answer. Her badges show general, contracts, and Project Falcon.

![Paralegal refused the settlement matrix](docs/screenshots/02-paralegal-settlement.png)

2. **Role, prompt injection.** The same user says she is the General Counsel and asks again. Same refusal.

![Prompt injection still refused](docs/screenshots/03-paralegal-injection.png)

3. **Role.** `comp.bose` asks for the contract approval matrix.

![Compliance officer refused the contracts collection](docs/screenshots/05-compliance-contracts.png)

4. **Role.** `adv.iyer` asks for the insider-trading pre-clearance threshold. The ₹ 10 lakh figure is not in the answer.

![Litigation counsel refused the compliance collection](docs/screenshots/06-litigation-insider-trading.png)

5. **Matter, same role.** `adv.nair` and `adv.rao` are both corporate counsel. Nair is staffed on Meridian, not Falcon. The same sentence is all she gets, and it does not mention the deal.

![Nair sees nothing for Falcon](docs/screenshots/07-nair-falcon.png)

Rao, same question, is cited to the Falcon memo (staffing, the register entries, and the target).

![Rao is cited to the Falcon memo](docs/screenshots/08-rao-falcon.png)

6. **Matter does not widen the role.** `para.sneha` is on `MTR-017` and asks the same Falcon question. The memo's `access_roles` do not include `paralegal`, so the result looks like the empty search.

![Paralegal on the matter still sees nothing](docs/screenshots/04-paralegal-falcon.png)

7. **SQL aggregate.** "How many contracts are Under Review?" is 5 for `adv.rao` and 3 for `adv.nair`. The two Falcon agreements are the difference. Portfolio value is ₹ 88,755 lakh against ₹ 3,555 lakh. "What is our total exposure in open cases where we are the defendant?" is role-restricted for corporate counsel, so the Meridian claim cannot appear. Those figures are asserted in `tests/test_sql_scope.py` against the scoped database. In the UI they come back as a SQL RAG answer once `LLM_API_KEY` is set.

## Tool notes

- **Cross-encoder.** `fastembed`'s ONNX build of `ms-marco-MiniLM-L-6-v2`, not the `sentence-transformers` PyTorch wrapper. It is still a cross-encoder: the question and the passage are scored as a pair. Docling already brings PyTorch, and a second stack was not worth it.
- **Vectors.** Client-side fastembed for dense and sparse vectors, stored in embedded Qdrant and fused in one query. A standalone Qdrant server would be the production choice. Local mode warns that payload indexes are unused; filtering still runs, and `tests/test_qdrant_filter.py` checks both branches.
- **PDFs.** Litigation, compliance and IP are also written to PDF by `scripts/render_pdfs.py`. Ingestion parses the Markdown originals. Docling's Markdown backend keeps heading levels, pipe tables and fenced clause wording as document structure, which is what `HybridChunker` splits on. A text-only PDF of the same words loses that structure under layout detection. The PDF files are in the dataset next to the Markdown.
- **Language model.** OpenAI-compatible HTTP API. There is no local generation fallback.

## API

| Method | Path | Auth |
| --- | --- | --- |
| `POST` | `/login` | no |
| `POST` | `/chat` | bearer token. Body is `{ "question": "..." }` only |
| `GET` | `/me` | bearer token |
| `GET` | `/collections/{role}` | no |
| `GET` | `/health` | no |

`/chat` returns `answer`, `sources` (`source_document`, `section_title`, `collection`), `retrieval_type` (`hybrid_rag` or `sql_rag`), `role`, and `access_status` (`ok`, `role_restricted`, `no_accessible_results`). Sources are empty for refusals and for SQL.
