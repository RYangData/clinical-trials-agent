[![CI](https://github.com/RYangData/clinical-trials-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/RYangData/clinical-trials-agent/actions/workflows/ci.yml)

# clinical-trials-agent

Ask a question in plain English about clinical trials ("which phase 3 trials for type 2 diabetes are recruiting in the UK?") and get an answer that cites NCT IDs. Two small LLM agents work over the public [ClinicalTrials.gov v2 API](https://clinicaltrials.gov/data-api/api): a **searcher** turns the question into one structured API query and saves every matching study to disk, and an **analyst** answers from those saved records only, using a dot-path filter language over the raw study JSON. The point is to keep retrieval and reasoning apart, so the model that answers can only see what was retrieved, and every step leaves a file you can inspect.

## Quickstart

Python 3.10+. No API key is needed for the tests or for the retrieval and filter steps.

```bash
git clone https://github.com/RYangData/clinical-trials-agent && cd clinical-trials-agent
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
pytest -q                     # 37 tests, no network or model calls
```

Retrieval and filtering without a model, against the live public API:

```bash
ct-fetch --condition "type 2 diabetes" --location "United Kingdom" \
         --status RECRUITING --advanced 'AREA[Phase]"PHASE3"' --max-results 50
# saved 17 studies -> .../data/retrieved/run_2026-12-12T11-41-24

python - data/retrieved/run_* <<'EOF'
import sys
from pathlib import Path
from ct_agent.tools.handlers import make_filter_handler

run = make_filter_handler(Path(sys.argv[1]))
r = run({"path": "protocolSection.armsInterventionsModule.armGroups[*].type",
         "op": "equals", "value": "PLACEBO_COMPARATOR"})
print(r["matched_count"], "of", r["total_studies"], "have a placebo arm")
EOF
# 11 of 17 have a placebo arm
```

Those counts are from a run on 2026-12-12; the registry changes daily, so yours will differ. `filter_studies` is the same tool the analyst calls.

Full question answering needs a model (not run here, see [Status](#status)):

```bash
cp .env.example .env          # fill in ANTHROPIC_API_KEY, then export the variables
python -m ct_agent.llm --ping # one tiny call to check model access
ct-agent "which phase 3 trials for type 2 diabetes are recruiting in the United Kingdom?"
ct-agent --run-dir data/retrieved/run_<ts> "which of these compare against placebo?"   # follow-up, skips the search
```

More questions are in [`examples/questions.txt`](examples/questions.txt).

| Provider | Set | Notes |
|---|---|---|
| Anthropic API (default) | `ANTHROPIC_API_KEY` | Model `claude-sonnet-5-5`; override with `ANTHROPIC_MODEL`. |
| Amazon Bedrock | `LLM_PROVIDER=bedrock` plus the standard AWS credential chain (`AWS_PROFILE` / `AWS_REGION`) | Converse API. Model from `BEDROCK_MODEL_ID` (default: a Claude Sonnet 4.5 inference profile). Needs `pip install -e '.[bedrock]'`. |

## Architecture

```mermaid
flowchart LR
    U["question"]:::human --> CLI["ct-agent<br/>main.py"]:::code
    FETCH["ct-fetch<br/>fetch.py, no model"]:::code
    CLI --> S["searcher agent<br/>agents/searcher.py"]:::agent
    CLI --> A["analyst agent<br/>agents/analyst.py"]:::agent
    S -- "search_clinical_trials" --> H["make_search_handler<br/>tools/handlers.py"]:::code
    FETCH --> H
    H --> C["CTGClient<br/>clinicaltrials.py"]:::code
    C <-- "GET /studies, paged" --> API[("ClinicalTrials.gov v2 API")]:::store
    H -- "store.save_study" --> RD[("data/retrieved/run_ts/<br/>manifest.json + NCT*.json")]:::store
    RD -- "filter_studies via filters.py<br/>get_study" --> A
    S & A --> L{"llm.run_tool_loop<br/>LLM_PROVIDER"}:::code
    L -- "anthropic (default)" --> AN["Anthropic Messages API<br/>anthropic_api.py"]:::agent
    L -- "bedrock" --> BR["Bedrock Converse API<br/>bedrock.py"]:::agent
    L --> T[("run_ts/trace.jsonl")]:::store
    A --> R["answer citing NCT IDs"]:::human
    classDef code fill:#e6f4f1,stroke:#0f766e,color:#15171c;
    classDef agent fill:#fdf1e3,stroke:#b45309,color:#15171c;
    classDef store fill:#eef1f5,stroke:#475569,color:#15171c;
    classDef human fill:#e8eefc,stroke:#1d4ed8,color:#15171c;
```

The two agents never share a context: the only thing passed from search to analysis is the run directory on disk, which `ct-fetch` can also fill without any model. Both agents go through the same `llm.run_tool_loop`, so switching `LLM_PROVIDER` changes the backend and nothing else, and every model response lands in the run's `trace.jsonl`.

## Agent workflow

```mermaid
flowchart TD
    Q["ct-agent question"]:::human --> D1{"--run-dir given?"}:::code
    D1 -- yes --> D2{"manifest.json<br/>in that dir?"}:::code
    D2 -- no --> X["exit 2"]:::code
    subgraph S1["stage 1: searcher.run"]
    NR["store.new_run<br/>empty manifest"]:::code --> ST["searcher model turn<br/>max_iters=6"]:::agent
    ST --> SR{"stop reason?"}:::code
    SR -- "tool_use" --> SC["search_clinical_trials<br/>CTGClient.search"]:::code
    SC --> RT{"HTTP or<br/>network error?"}:::code
    RT -- "yes, under 3 tries:<br/>back off 0.5 / 1 / 2 s" --> SC
    RT -- "3 tries failed" --> SE["error result<br/>back to model"]:::code
    RT -- "no" --> SV[("save NCT*.json,<br/>merge api_params")]:::store
    SV --> ST
    SE --> ST
    end
    subgraph S2["stage 2: analyst.run"]
    AT["analyst model turn<br/>max_iters=12"]:::agent --> AR{"stop reason?"}:::code
    AR -- "tool_use" --> TL{"which tool?"}:::code
    TL -- "filter_studies" --> FS["filter all saved studies<br/>return up to 50 IDs"]:::code
    TL -- "get_study" --> GP["one study, full or projected;<br/>error if NCT ID not in run"]:::code
    TL -- "unknown tool or raises" --> TE["is_error result"]:::code
    FS & GP & TE --> AT
    AR -- "pause_turn" --> AT
    end
    D1 -- no --> NR
    D2 -- yes --> AT
    SR -- "end_turn or 6 turns" --> AT
    AR -- "refusal" --> RF["decline text"]:::human
    AR -- "end_turn or 12 turns" --> OUT["answer citing NCT IDs"]:::human
    classDef code fill:#e6f4f1,stroke:#0f766e,color:#15171c;
    classDef agent fill:#fdf1e3,stroke:#b45309,color:#15171c;
    classDef store fill:#eef1f5,stroke:#475569,color:#15171c;
    classDef human fill:#e8eefc,stroke:#1d4ed8,color:#15171c;
```

Each loop stops on the model's own stop reason or on a hard turn cap (6 for the searcher, 12 for the analyst); the "at most three searches" rule is in the searcher's prompt, not enforced in code. Failed CT.gov requests are retried in code, and tool failures go back to the model as error results instead of ending the run. "Say so when the records don't support an answer" is a prompt instruction; the only refusal path in code is the Anthropic `refusal` stop reason, which returns the model's decline text.

## How it works

**Two agents with separate jobs** (`src/ct_agent/agents/`)

- *Searcher*: one tool, `search_clinical_trials`. The prompt pushes it towards structured arguments (condition, intervention, sponsor, location, status, and an Essie expression for phases or dates) rather than free text, with at most three calls. It reports what it retrieved, not an answer.
- *Analyst*: gets the question, the retrieved NCT IDs and the search parameters, and runs a tool loop with `filter_studies` and `get_study`. It is told to answer only from those records, cite NCT IDs, and say so when the records don't support an answer.

| Tool | Agent | What it does |
|---|---|---|
| `search_clinical_trials` | searcher | Maps structured args to CT.gov query params, follows `nextPageToken` pagination, makes up to three attempts with backoff on any HTTP or network error, saves each study as `NCT*.json`. Returns a compact preview, not full records. |
| `filter_studies` | analyst | Runs one dot-path filter over all saved studies; returns matching NCT IDs and titles. |
| `get_study` | analyst | Loads one study, optionally projected to a list of dot-paths to keep the context small. |

**Provider module** (`src/ct_agent/llm.py`). Tools are defined once in a neutral `{name, description, input_schema}` shape; `run_tool_loop` routes to `anthropic_api.py` (Messages API) or `bedrock.py` (Converse API). Both loops append the assistant turn unchanged, run every tool call in the turn, and return all results in one message. A tool that raises goes back to the model as an error result rather than ending the run. Every model call is appended to `trace.jsonl` in the run directory.

## Key decisions

1. **Retrieval and answering are separate agents with separate tools.** The analyst cannot search, so its answer is bounded by the saved run directory, which can be re-read, re-filtered or reused for a follow-up with `--run-dir`. The cost: a poorly phrased search narrows every later answer.
2. **A filter language over the raw JSON instead of a fixed set of extracted fields.** Any field in the CT.gov schema is reachable by path, so the analyst is not limited to fields chosen up front:

   ```
   protocolSection.statusModule.overallStatus                 equals   RECRUITING
   protocolSection.armsInterventionsModule.armGroups[*].type  equals   PLACEBO_COMPARATOR
   protocolSection.designModule.phases                        has      PHASE3
   protocolSection.conditionsModule.conditions[*]             contains diabetes  (case_insensitive)
   ```

   `[*]` iterates a list and `[N]` picks one element. Operators: `equals`, `not_equals`, `contains`, `starts_with`, `ends_with`, `in`, `has`, `gt`, `lt`, `between`, `exists`. `match` chooses `any` (default) or `all` when a path yields several values. The tool description teaches the model the grammar.
3. **The model provider is a thin adapter.** Agent code calls one function and never imports an SDK, so the Anthropic and Bedrock paths share prompts, tools and tests.

## Testing

`pytest -q` runs 37 tests in a few seconds with no network or model calls; CI runs them plus `ruff check` on Python 3.10 and 3.12. They cover the filter language; the CT.gov client (parameter cleaning, pagination, page cap, 429 retry); the on-disk store; both tool loops against mocked clients (single and parallel tool calls, tool errors, the assistant turn kept unchanged, stop conditions, and for Anthropic the request shape and refusal path); and provider selection. Fixtures in `tests/fixtures/studies.json` are fictional records in the CT.gov shape.

There is no evaluation set yet, so answer quality has not been measured.

## Status

Verified: the test suite, lint, and `ct-fetch` plus `filter_studies` against the live public API. Not verified against a live model: `python -m ct_agent.llm --ping`, an end-to-end `ct-agent` question on either provider, and the Anthropic request options (the `server-side-fallback-2026-07-01` beta with `fallbacks="default"`), which are covered only by mocked tests.

## Limits and next steps

- The tool schema caps one model search at 200 studies (`ct-fetch --max-results` is not capped), and the analyst only sees what the searcher found.
- The filter language has no boolean composition; the analyst narrows step by step with repeated calls.
- `filter_studies` reloads every study from disk on each call: fine for hundreds of studies, not tens of thousands.
- Next: a small labelled question set with expected NCT IDs, to measure citation precision and recall.

## Credits

- Study data: [ClinicalTrials.gov](https://clinicaltrials.gov/), U.S. National Library of Medicine; see its [terms and conditions](https://clinicaltrials.gov/about-site/terms-conditions).
- `docs/ctg-oas-v2.yaml` is the API's published OpenAPI specification, kept as a reference.
- Code under the MIT licence (`LICENSE`).
