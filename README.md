# clinical-trials-agent

Ask a question in plain English about clinical trials ("are there recruiting phase 3 trials for type 2 diabetes in the UK?") and get an answer that cites NCT IDs. Behind it, two small LLM agents work over the public [ClinicalTrials.gov v2 API](https://clinicaltrials.gov/data-api/api). A **searcher** turns the question into one structured API query and saves every matching study to disk. An **analyst** then answers from those saved records only, using a small filter language over the raw study JSON.

It's a personal project exploring one idea: split retrieval from reasoning, so the model that answers can only see what was actually retrieved, and every step leaves a file you can inspect.

```
question ──► searcher agent ──search_clinical_trials──► ClinicalTrials.gov API
                                                         │
                         data/retrieved/run_<ts>/  ◄─────┘  manifest.json + NCT*.json
                                   │
question ──► analyst agent ──filter_studies / get_study──┘
                                   │
                                   ▼
                       answer citing NCT IDs (+ trace.jsonl)
```

## Run it

Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env        # then fill in one provider and export the variables
```

Pick a model provider with environment variables. Agent code never depends on which one is used.

| Provider | Set | Notes |
|---|---|---|
| Anthropic API (default) | `ANTHROPIC_API_KEY` | Model `claude-sonnet-5-5`; override with `ANTHROPIC_MODEL`. |
| Amazon Bedrock | `LLM_PROVIDER=bedrock`, plus your usual AWS credentials (`AWS_PROFILE` / `AWS_REGION`, env keys or SSO) | Uses the Converse API. Model from `BEDROCK_MODEL_ID` (the default is a Claude Sonnet 4.5 inference profile). Needs `pip install -e '.[bedrock]'`. |

```bash
python -m ct_agent.llm --ping                       # one tiny call to check model access

ct-agent "which phase 3 trials for type 2 diabetes are recruiting in the United Kingdom?"

# Ask a follow-up over the same retrieved set (skips the search):
ct-agent --run-dir data/retrieved/run_<ts> "which of these compare against placebo?"
```

More questions to try are in [`examples/questions.txt`](examples/questions.txt).

### Fetching data without a model

Retrieved studies go into `data/retrieved/`, which is git-ignored, so nothing is stored in the repo. To fill a run directory without calling a model, use the same search tool directly:

```bash
ct-fetch --condition obesity --status RECRUITING --max-results 40
ct-agent --run-dir data/retrieved/run_<ts> "which of these list weight change as the primary outcome?"
```

## How it works

**1. Two agents with separate jobs** (`src/ct_agent/agents/`)

- *Searcher*: has one tool, `search_clinical_trials`. Its prompt pushes it towards structured arguments (condition, intervention, sponsor, location, status, and an Essie expression for phases or date ranges) rather than free text, and allows at most three calls. It answers with one sentence about what it retrieved, not with an answer to the question.
- *Analyst*: gets the question, the list of retrieved NCT IDs and the search parameters. It works in a reason-and-act loop with two tools and is told to answer only from those records, cite NCT IDs, and say so when the records don't support an answer.

**2. A filter language over raw study JSON** (`src/ct_agent/filters.py`)

The analyst doesn't receive a hand-picked set of fields. It filters the full CT.gov records by dot-path:

```
protocolSection.statusModule.overallStatus                    equals   RECRUITING
protocolSection.armsInterventionsModule.armGroups[*].type     equals   PLACEBO_COMPARATOR
protocolSection.designModule.phases                           has      PHASE3
protocolSection.conditionsModule.conditions[*]                contains diabetes   (case_insensitive)
```

- `[*]` iterates a list and `[N]` picks one element.
- Operators: `equals`, `not_equals`, `contains`, `starts_with`, `ends_with`, `in`, `has`, `gt`, `lt`, `between`, `exists`.
- When a path resolves to several values, `match` decides whether `any` (the default) or `all` of them must pass.

Any field in the schema can be queried, and the tool description teaches the model the grammar.

**3. Tools**

| Tool | Agent | What it does |
|---|---|---|
| `search_clinical_trials` | searcher | Maps structured args to CT.gov query params, follows `nextPageToken` pagination (repeating every original param), retries on 429 and 5xx, and saves each study as `NCT*.json`. Returns a compact preview, not full records. |
| `filter_studies` | analyst | Runs one filter over all saved studies. Returns the matching NCT IDs and a short preview. |
| `get_study` | analyst | Loads one study, optionally projected to a list of dot-paths to keep the context small. |

**4. One provider module** (`src/ct_agent/llm.py`)

- Tools are defined once in a neutral `{name, description, input_schema}` shape. `llm.run_tool_loop` routes to `anthropic_api.py` (Messages API) or `bedrock.py` (Converse API).
- Both loops append the assistant turn unchanged, run every tool call in that turn, and return all results in one message. A tool that raises comes back to the model as an error result instead of crashing the run.
- The Anthropic path opts into server-side refusal fallbacks (`server-side-fallback-2026-07-01`, `fallbacks="default"`), so a policy decline is retried on a fallback model.

Every model call is appended to `trace.jsonl` in the run directory.

## Tests

```bash
pytest
```

The suite makes no network or model calls:

- the filter language;
- the CT.gov client (parameter cleaning, pagination, max-pages cap, 429 retry);
- the on-disk store;
- both tool-use loops against mocked clients: a single tool call, parallel calls keeping their order, tool errors, the assistant turn kept unchanged, the stop conditions, and for Anthropic the request shape and the refusal path;
- provider selection.

The fixtures in `tests/fixtures/studies.json` are fictional records in the CT.gov shape.

## Known limits

- Retrieval is capped at 200 studies per search, and the analyst only sees what the searcher found. A poorly phrased search gives a narrow answer.
- The filter language has no boolean composition. The analyst narrows step by step with repeated calls.
- There is no evaluation set yet, so answer quality hasn't been measured.
- `filter_studies` reloads every study from disk on each call. That's fine for hundreds of studies, not for tens of thousands.

## Credits

- Study data comes from [ClinicalTrials.gov](https://clinicaltrials.gov/), run by the U.S. National Library of Medicine. See its [terms and conditions](https://clinicaltrials.gov/about-site/terms-conditions).
- `docs/ctg-oas-v2.yaml` is the API's published OpenAPI specification, kept as a reference.
- Code is under the MIT licence (see `LICENSE`).
