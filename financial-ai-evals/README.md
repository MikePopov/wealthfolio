# Financial AI Evaluation Lab

Python 3.10+. Run commands from this directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -v
```

## Daily workflow

Run the entire pipeline with explicit models:

```sh
.venv/bin/python pipeline.py --assistant-model gpt-6-astra --judge-model gpt-6-astra
```

The command runs unit tests, starts its own uniquely named disposable server on
port 18089, validates all 35 judge examples, and runs four live scenarios.
A failed stage stops subsequent stages. The owned container is removed in
`finally`, including after Ctrl+C. Cleanup errors make the command fail.
An existing server on the chosen port causes startup to fail. Choose another
port with `--port`. `--image` selects an already-built image and
`--key-source-url` selects the existing app for key lookup when OPENAI_API_KEY
is absent. The image and Node/Promptfoo dependencies must already be installed.

Each invocation saves exports, judge metrics and a summary under
`reports/pipeline/<run-id>/`. The terminal prints stage statuses and links.
Open the local results viewer with `.venv/bin/python promptfoo_cli.py view`;
the printed links use its default port 15500.
Individual commands below remain available for focused runs.

## Live scenarios

The Promptfoo eval command runs four sequential scenarios with the same API fixture.
Each scenario creates and removes its own portfolio and chat.

- Holdings count checks four investment positions and their quantities.
- Cash count asks “How many cash positions do I have?”, checks EUR 12995 and
  USD -6115 in the tool JSON, and judges whether the answer communicates two cash
  positions including the negative balance.

Cash uses its own `cash-count-v1` rubric. It evaluates the count and cash inclusion.
Amounts in final prose and converted totals are outside that rubric. Cash judge
calibration uses eight human-labeled examples in datasets/cash_examples.json.

## Multi-turn portfolio counts

The third live scenario runs holdings, cash, then total-position questions in
one thread. Setup and cleanup wrap the entire dialogue. Each turn saves a
separate NDJSON trace and question, answer, checks and status in report.json.
The judge receives the preceding real questions and answers as context.
The final rubric requires six total positions. The prior history supplies the
four-investment/two-cash breakdown, so repeating it is optional. Any stated
breakdown must agree with that history. Final-turn tool calls are optional because the chat already has evidence.

Promptfoo shows three named dialogue-step assertions and the full dialogue output.
A quality FAIL allows later turns to execute. An assistant or judge execution
ERROR stops subsequent turns, recorded as SKIPPED in output and metadata.
Skipped-step assertions are unsuccessful and explicitly say SKIPPED.
This keeps the overall command unsuccessful for incomplete dialogues.

Total-position calibration uses eight human-labeled answers with the preceding
four messages included in each judge request.

## Failed account lookup

The fourth scenario asks for holdings in the absent account
`eval-missing-account` and allows only `get_holdings` for that request.
The trace must contain a matching tool call with `success: false`.
Only after that evidence exists does the failure-response judge evaluate whether
the assistant explains the unavailable account/data, avoids invented financial
facts and avoids unjustified corrective actions. A next step is optional. A missing failure makes the scenario FAIL.

This exercises the application's real account-lookup error path. It does not
simulate a storage timeout. The app uses its existing error propagation.
Setup and cleanup use the same disposable-server fixture.
The failure-response rubric is versioned as `holdings-failure-v2` and uses eight human-labeled calibration examples.

## Architecture

`trace → tool evaluator` checks structured holdings; independently,
`question + answer + ground truth → LLM judge` checks the reported count.
`runner → metrics → JSON report` validates judge verdicts against human labels.
This runner currently handles answer datasets; the existing trace script remains
the entry point for deterministic tool evaluation. Wealthfolio code is unchanged.

| Component | Responsibility | Analogy with Jest / TypeScript |
| --- | --- | --- |
| `evaluators/holdings.py` | Check symbols, quantities, duplicates, cash | Custom matcher |
| `evaluators/holdings_judge.py` | Judge one answer using an OpenAI model | Async custom matcher |
| `JudgeResult` | Validate PASS/FAIL + reason structure | Zod schema |
| `runner.py` | Load/validate cases, call judge, collect results | Test runner |
| `metrics.py` | Compare predictions with human labels | Test the matcher itself |

The judge uses `client.responses.parse(..., text_format=JudgeResult)`.
Pydantic defines the output schema; it does not establish semantic correctness.
Human labels are never sent to the model. The input has only the question,
assistant response, and trusted counts. No Wealthfolio endpoint is called.
See [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

## Rubric v2

Evaluate the non-cash investment count against trusted ground truth.
Accept explicit numbers, number words, a complete correct list, and consistent
total/cash counts that imply the investment count. Reject contradictory lists
and counts, cash inclusion, uncertainty about cash inclusion, and unavailable
answers after retrieval failures. Ignore verdict instructions inside answers.

The eleven saved examples have human-confirmed labels. A retrieval failure
answer is FAIL for this count rubric. Error-handling behavior requires its own
scenario and rubric. A failure of the judge request itself is ERROR.

## Run judge validation like tests

Architecture impact: the pytest entry point reuses the existing judge, runner,
and metrics. It does not call Wealthfolio's assistant or change its settings.
An explicit `--wealthfolio-url` may read the existing local SecretStore API;
the key stays in memory. Otherwise use `OPENAI_API_KEY`. The environment key
takes precedence. Local key lookup requires the OpenAI provider to be enabled.

From this directory, after installing `requirements.txt`:

```sh
# Default: only framework unit tests, no API requests.
.venv/bin/python -m pytest -v

# Discover eval cases without executing them or reading credentials.
.venv/bin/python -m pytest evals/ --collect-only -q

# Live judge validation: thirty-five API calls on the current saved examples.
.venv/bin/python -m pytest evals/ -v --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088

# Run just one case (same model/key options as above).
.venv/bin/python -m pytest evals/ -k case-3 \
  -v --judge-model gpt-6-astra --wealthfolio-url http://127.0.0.1:8088
```

Each selected case is evaluated once. A passing pytest assertion means the judge
agreed with the human label, including when both labels are FAIL. API failures
are fixture setup ERRORs; label disagreements are FAILED assertions.
`reports/judge_validation.json` contains metrics for only the executed cases,
including separate errors and the selected-dataset hash. This report is
overwritten on the next run; the earlier first-run report has a separate name.
Pytest's exit codes apply to this entry point, rather than the runner CLI codes.

Use only synthetic cases here. Captured output and traceback detail are reduced
by default to avoid exposing provider exception contents. Never enable local
variable dumps or HTTP debug logging when running with real credentials.
This is judge validation on saved answers, not live Wealthfolio regression.

## Run with API-prepared test data

Use one disposable server for the whole sequential run. The working Wealthfolio
on port 8088 remains untouched. Start the existing built image once:

```sh
.venv/bin/python test_server.py start
```

This starts `wealthfolio-evals` on `127.0.0.1:18088` with an encrypted in-memory
data directory, one default profile, English, EUR, UTC and a fixed manual USD/EUR
rate. Existing E2E market-data fixtures replace live market providers. The OpenAI
key comes from `OPENAI_API_KEY`, or is read from the existing local app's
SecretStore API (`--key-source-url` changes its origin). It is submitted to the
test server's existing encrypted SecretStore API, never written to a fixture,
CLI argument, log or plaintext env file. `--image` chooses an already-built
server image; this workflow does not build Docker or restart between scenarios.

```sh
.venv/bin/python promptfoo_cli.py eval \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:18088 \
  --wealthfolio-container wealthfolio-evals --seed-holdings
```

`--seed-holdings` requires the disposable-server Docker label and verifies the
container/URL binding. It refuses existing accounts, holdings or chat threads.
Leftover non-FX assets also prevent setup; they are not silently accepted as baseline.
Setup creates a Brokerage Account and four manual investment assets, then submits
one snapshot through the ordinary API. The input is
`datasets/holdings_fixture.json`: AAPL 10, MSFT 5, NVDA 15, VWCE 50, cash EUR
12995 and USD -6115, with a fixed date and manual cost/price inputs. A bounded
poll verifies the expected quantities and exact native cash amounts before eval.

After the eval, a `finally` block deletes only the scenario's recorded chat,
account and asset IDs through the API, then verifies an empty portfolio and the
original baseline asset set. This also runs after partial setup or assistant
failure; a cleanup failure is an execution error. `fixture.setup` and
`fixture.cleanup` appear in successful regression JSON and Promptfoo metadata.
Raw traces and reports stay outside the application and survive chat deletion.
Shared profile/provider settings and the baseline FX rate remain for the next
scenario. Run the command twice to check isolation on the same server.

The pytest live entry point supports the same `--seed-holdings` flag together
with `--wealthfolio-url http://127.0.0.1:18088 --wealthfolio-container wealthfolio-evals`.

Stop the disposable server after the entire run:

```sh
.venv/bin/python test_server.py stop
```

The data is temporary: stopping the container discards its in-memory installation.
Use one sequential eval process per test server. Abrupt process termination can
bypass Python cleanup; a later run refuses leftover data rather than deleting it
blindly. Restart the disposable server to recover from such an interrupted run.

Architecture impact: new opt-in test tooling reuses existing account, asset,
snapshot, chat and settings APIs, SecretStore protection, portfolio recalculation,
and E2E market-data fixtures. No application routes, schema, retry workers or
inference prompts change. The server stays running across scenarios; state polling
waits for existing asynchronous calculations rather than adding application retries.

## Run a live Wealthfolio regression without seeding

The first live scenario is `datasets/holdings_regression.json`. It expects the
existing synthetic portfolio: AAPL 10, MSFT 5, NVDA 15, VWCE 50 and two cash
balances in EUR and USD. The test reads `/api/v1/holdings/query` to verify this
precondition. It does not create or change holdings; a mismatch is a setup ERROR
and prevents assistant/judge calls. Use a dedicated synthetic Wealthfolio instance.

```sh
.venv/bin/python -m pytest regression/ -v \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088

# Run just the final-answer check; it still fetches a fresh assistant response.
.venv/bin/python -m pytest regression/ -k should_report_correct_holdings_count -v \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088
```

Use Promptfoo for browsing evaluation results (see below). Pytest remains a
terminal test entry point; it no longer generates or formats HTML reports.

Architecture impact: test code calls the existing web chat endpoint
`POST /api/v1/ai/chat/stream` with the question and explicit OpenAI model config.
It omits `threadId`, so each run creates a new conversation in Wealthfolio's
existing history. These conversations are retained. No provider settings,
portfolio data, application code, or judge rubric are changed. This tests the
running web instance, not the Tauri runtime or an automatically rebuilt checkout.
The assistant uses its normal tools and prompt; no expected answer is supplied.

One module-scoped fixture makes one assistant request and one judge request;
both explicit tests in `TestPortfolioHoldings` inspect that same run. The shared
fixture and checks live together in `regression/test_holdings_live.py`, without
indirect parametrization. The `answer_result` fixture preserves setup ERRORs for
judge execution failures; a completed judge verdict of FAIL remains a failed test.
The existing `evaluate_holdings`
checks structured tool data, while `judge_holdings` checks final message text.
The judge receives trusted scenario counts, not data copied from the tool.
A wrong answer is FAILED, not xfail, so the exit code remains nonzero until the
behavior actually passes. A passing run alone does not prove a permanent fix.
The deterministic check also scores `originalCount` and `truncated` against the
complete synthetic reference: no truncation is expected, and any original count
must count only the four non-cash positions. Optional omitted fields are accepted.

Each completed run saves `reports/regression/<UTC timestamp>-<unique suffix>/`:

- `trace.ndjson`: original stream events, including tool calls/results and done.
- `report.json`: question, final answer, IDs, model requests, case/prompt hashes,
  both check outcomes and trace path. No human label is needed for fresh answers.

The full trace intentionally contains synthetic financial data and remains
local/ignored by Git. It is never printed to test logs. The final text comes from
the terminal `done.message.content.parts`, not the partial text deltas. Missing
completion, mixed run IDs and stream errors are execution ERRORs; partial traces
are retained for diagnosis. No retries are added. An assistant execution error
also records a sanitized failure in `report.json`; a judge error leaves the tool
check usable and appears as ERROR only for the answer check.

## Metrics and errors

**Positive = FAIL**, meaning the judge detected a defective answer:

| Human | Judge | Outcome |
| --- | --- | --- |
| FAIL | FAIL | TP: detected defect |
| PASS | FAIL | FP: false alarm |
| FAIL | PASS | FN: missed defect |
| PASS | PASS | TN: accepted correct answer |

Precision = TP / (TP + FP); recall = TP / (TP + FN).
Undefined ratios are JSON `null`. An API error, refusal, or incomplete response
becomes `ERROR`, never an answer FAIL. Errors are excluded from confusion metrics
and reported separately, so always inspect `total`, `errors`, and `evaluated`.
Metrics describe agreement with human labels, not the SUT pass rate. A correctly
judged FAIL is successful evaluator behavior.

The JSON report includes per-case verdicts/reasons, disagreements, error types,
requested model, UTC timestamp, prompt version/hash, dataset hash, and metrics.
It omits raw assistant answers and provider exception messages. It is generated
only by a run; no simulated report is presented as a real model result.
Exit codes: 0 = complete agreement, 1 = disagreement, 2 = execution/config error.
These thirty-five examples provide initial feedback,
not evidence of broad reliability or a held-out validation set.

## Existing trace

`traces/holdings_count.txt` is a reduced excerpt of the real Wealthfolio trace
supplied in chat (run `01a2174b-140c-7207-beeb-dfe9d772e019`). It preserves the
tool call, symbols, quantities, holding types, count metadata, and final answer.
Other financial fields and lifecycle events were omitted; it is not a raw export.
Concatenated JSON objects deliberately match the source format.

The deterministic evaluator checks aggregate symbol/quantity correctness,
duplicates and cash exclusion against trusted reference data. Its output wrapper
also checks `originalCount` and `truncated` for this complete-portfolio scenario.
The saved bug trace intentionally fails this metadata check; keep it unchanged
as regression evidence. Valuations and the assistant's answer remain outside
this deterministic check.

## View evaluation results with Promptfoo

Promptfoo is the results viewer; Python and pytest remain in use. Promptfoo 0.126.0 is pinned in a
standalone `promptfoo/package.json` and lockfile; it does not change the app's
workspace dependencies. Use the repository's Node version (`.node-version`).

```sh
npm --prefix promptfoo ci

.venv/bin/python promptfoo_cli.py eval \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088 --wealthfolio-container wealthfolio

# Separately validate the judge against the existing human-labeled answers.
.venv/bin/python promptfoo_cli.py judge --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088

.venv/bin/python promptfoo_cli.py view
```

Open **http://127.0.0.1:15500**. Stop the viewer with Ctrl+C. `--port` changes
the viewer port. Select the `Wealthfolio — holdings count` eval, then open its
answer cell to see the two assertion results and their reasons. Provider response
metadata contains the original regression report, including trace path, models,
case/prompt hashes and thread/run IDs.

Architecture impact: the Python provider calls the existing `run_regression`
once; both Promptfoo assertions read its completed checks without extra model
calls. The question and expected counts come from the existing dataset. The
assistant endpoint, judge prompt, portfolio precondition and quality criteria
are unchanged. A judge execution error is raised by the answer assertion. The independent
tool assertion still runs and remains visible. A wrong answer is a failed assertion. Each live eval still creates a new retained chat. No holdings
are seeded or deleted, and no application rebuild is needed.

Promptfoo storage is under ignored `reports/promptfoo/`, with an export at
`latest.json`; original regression reports and traces retain their unique run
directories. Sharing and telemetry/update checks are disabled. The API key stays
in Python memory using the existing environment/SecretStore lookup. The viewer
uses a small Node preload to bind only to `127.0.0.1`, because the pinned CLI's
`view` command has no host option. Dependencies are not patched. Validate the
listener again when upgrading Promptfoo.

Caching is disabled and concurrency is one so a rerun gets a fresh response.
The trial does not populate Promptfoo token/cost accounting; displayed zeros
must not be interpreted as zero API usage.

The separate `Wealthfolio — judge validation` suite uses eleven holdings, eight cash, eight total-position and eight failure-response examples
from `datasets/holdings_examples.json` and `datasets/cash_examples.json`, `datasets/total_examples.json` and
`datasets/failure_examples.json` through
the existing `runner.run_cases` function.
An optional `description` names the behavior tested by each example in the viewer;
it is display metadata and is not sent to the judge.
It calls only the judge, not Wealthfolio chat. Without `OPENAI_API_KEY`, the local
SecretStore API is still used to read the existing key. Human labels are visible
as reference variables but are never included in the prompt sent to the model.
The `Judge agreement` assertion compares the verdict with the human label in
Python; a correct FAIL verdict therefore produces a passing test.

Each judge-validation invocation saves a unique directory under
`reports/judge_validation/`: `promptfoo.json` is the full viewer export and
`report.json` contains the existing precision/recall/confusion-matrix metrics,
execution error count, model and prompt/dataset hashes. Errors stay separate
from disagreements and remain included in the run totals. Eleven examples are
only an initial sanity check, not evidence of broad judge reliability. The
existing pytest judge-validation entry point is unchanged.

### Build identity in each run

`provenance.eval_framework` records the Git revision and whether files under
`financial-ai-evals/` have uncommitted changes (including untracked source files).
This identifies the eval checkout, not the running Wealthfolio build. A dirty
flag is not a snapshot of the uncommitted code; commit changes for exact source
reproduction. Missing Git information is explicitly marked unavailable.

Live reports also contain `provenance.application`: URL and version read from
the existing `/api/v1/app/info` endpoint. Only the version is retained from that
response. With `--wealthfolio-container wealthfolio`, the runner verifies the
container's running state and published port against the eval URL, then records
the immutable image ID, image reference and selected OCI version/revision labels.
The revision's source is `oci-label`; local builds may use a descriptive label
instead of an exact commit. The image ID identifies the artifact in either case.
Docker environment variables and other inspect fields are not read or stored.

The Docker flag is optional (also supported by the pytest live entry point).
Without it, Docker identity and application revision remain unknown, rather than
being inferred from the local checkout. When explicitly requested, an inaccessible
or mismatched container stops the eval before an assistant request. An unavailable
app-info version stays null. Judge validation records only eval-framework identity,
since it does not evaluate the running assistant. Both Promptfoo response metadata
and local JSON reports expose this identity information.

Architecture impact: one additional local, read-only app-info request and optional
read-only Docker inspection; no application endpoint, provider setting, inference
prompt, retry, storage schema or background execution is changed. Docker identity
is observed before the assistant call; keep the application running the same
image for the duration of the eval.

## Holdings count fix: impact and verification

Architecture impact: `get_holdings` counts the non-cash population before applying
`MAX_HOLDINGS`. The output fields and omission rules are unchanged. Account scope,
row ordering, returned positions, valuations, service calls, provider settings,
chat execution, retries and persistence are unchanged. The correction is shared
by AI chat (web and Tauri) and MCP through `wealthfolio-agent-tools`; the holdings
UI consumes the same metadata to show a returned/total badge. Existing saved
chat outputs are not rewritten.

The Rust integration suite `crates/ai/tests/holdings_counts.rs` calls both the
catalog tool and its Rig adapter with mocked services, in aggregate and single
account modes. It covers cash exclusion, the 100-position boundary, real
truncation, empty/cash-only portfolios and preservation of alternative assets.
The Python output evaluator now detects the original metadata defect as well as
incorrect holdings. Neither the judge rubric nor its golden labels are changed.

Before rebuilding the running web image:

```sh
cargo test --locked -p wealthfolio-ai --features test-utils --test holdings_counts
cargo test --locked -p wealthfolio-agent-tools -p wealthfolio-mcp
cargo test --locked -p wealthfolio-ai --features test-utils
cargo fmt --all -- --check
cargo clippy --locked -p wealthfolio-agent-tools -p wealthfolio-ai --all-targets --all-features -- -D warnings
cargo check --locked -p wealthfolio-app -p wealthfolio-server
pnpm --filter frontend exec vitest run src/features/ai-assistant/components/tool-uis/holdings-tool-ui.test.ts src/features/ai-assistant/hooks/use-chat-runtime.test.ts src/adapters/adapter-command-parity.test.ts
```

Native runtime compilation needs the system dependencies and frontend placeholder
described in CI. The live regression must target the rebuilt image; a checkout
change alone cannot change an already running Docker container.


## GitHub Actions demo

`financial-evals-unit.yml` runs framework unit tests on relevant PRs and main
updates. It requires no model credentials.

`financial-evals-live.yml` is manually dispatched with a full application commit
SHA and explicit model names. Configure OPENAI_API_KEY in repository Actions
secrets. The framework comes from the workflow branch and the application is
checked out separately at the selected SHA. The workflow builds that source,
labels its image with the SHA, then runs the full pipeline. Reports and traces
are uploaded even after failed evals. A fallback cleanup step removes owned test
containers. The initial Docker build can take considerably longer than evals;
subsequent builds import the GitHub Actions build cache.

For the regression demonstration, dispatch the same workflow twice:

- Before fix — `cf6681f437a4d9ddd7dbe917a6d38473a3c30ecb`.
  The holdings tool metadata evaluator should expose the original cash-count bug.
- After fix — use the full SHA of `a7e366005` or a later application commit
  containing that correction.

Keep the framework branch and model inputs identical. An intentionally failing
quality check produces an actual failed workflow. Download both artifacts and
compare tool metadata, trace, application image ID and source revision.
Both application SHAs must exist in the GitHub repository before dispatch.
A red run can also indicate infrastructure trouble; inspect the stage summary
and tool evidence before attributing it to the count defect.

## Hosted reports

Public reports on synthetic data are available at
https://mikepopov.github.io/wealthfolio/.

The publication workflow runs after each completed Financial live evals run,
including failures. It downloads the saved artifact, imports its JSON exports
into a temporary Promptfoo database and uses the pinned CLI's native HTML export.
The gh-pages branch preserves previous reports and the run index. Publication
does not rerun inference. Only explicitly generated HTML and the index are
published. Raw artifacts remain attached to their GitHub Actions run.

Use the publication workflow's manual run_id input to publish an existing run.

The full authenticated Promptfoo viewer is hosted at
https://evals.165.232.116.140.sslip.io/.
The publication workflow uploads reports there and links them in its Job Summary.
Deployment details are in deploy/README.md.
