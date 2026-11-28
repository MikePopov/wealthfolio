# Financial AI Evaluation Lab

Python 3.10+. Run commands from this directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -v
.venv/bin/python evaluate_trace.py
```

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

## Rubric v1

Check only the non-cash investment position count: 4 in this synthetic portfolio.
Accept number words and answers inheriting the cash exclusion from the question.
Ignore stock versus ETF classification. Reject incorrect or contradictory counts,
uncertainty about cash inclusion, and lists of names with no count.

The user confirmed on 2026-11-28 that “6 positions including 2 cash balances”
is PASS: the correct non-cash count can be communicated by subtraction.
This confirms the existing v1 prompt; no prompt change is required.
The earlier labeling discussion records **6 PASS / 4 FAIL**, not the **5/5**
in the continuation summary. The full original answers still need to be
recovered before validating the full ten-case set.

## Run the judge

`datasets/holdings_examples.json` contains only the first **3** cases whose full
answers and human labels were available in the earlier chat. It is not the full
10-case golden dataset. Do not reconstruct the missing answers from summaries.

Set `OPENAI_API_KEY` securely in your shell and specify a model accessible to your
account that supports Responses Structured Outputs. `.env.example` documents the
variables; `.env` is ignored and is not automatically loaded. Model selection is
explicit, with no hidden default.

```sh
export OPENAI_MODEL='YOUR_JUDGE_MODEL'
.venv/bin/python runner.py datasets/holdings_examples.json
# When the original 10 cases are available in the same JSON array format:
.venv/bin/python runner.py datasets/holdings_golden.json --report reports/golden.json
```

One case:

```json
{
  "id": "case-3",
  "question": "How many holdings do I have in my portfolio, excluding cash?",
  "assistant_response": "You have 6 holdings, excluding cash.",
  "ground_truth": {"non_cash_holdings": 4, "cash_balances": 2},
  "human_label": "FAIL"
}
```

Only launching the runner calls OpenAI and incurs API usage. The client has a
30-second request timeout and retries disabled. `store=False` disables Responses
application-state storage; it does not change provider retention policies.
Unit tests make no network calls and do not validate LLM judgment quality.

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

# Live judge validation: three API calls on the current saved examples.
.venv/bin/python -m pytest evals/ -v --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088 \
  --html=reports/judge_validation.html --self-contained-html

# Run just one case (same model/key options as above).
.venv/bin/python -m pytest 'evals/test_judge_alignment.py::test_judge_alignment[case-3]' \
  -v --judge-model gpt-6-astra --wealthfolio-url http://127.0.0.1:8088
```

Each selected case is evaluated once. A passing pytest assertion means the judge
agreed with the human label, including when both labels are FAIL. API failures
are fixture setup ERRORs; label disagreements are FAILED assertions.
The HTML report includes the synthetic case and verdict/reason in each expanded
row. `reports/judge_validation.json` contains metrics for only the executed cases,
including separate errors and the selected-dataset hash. These report files are
overwritten on the next run; the earlier first-run report has a separate name.
Pytest's exit codes apply to this entry point, rather than the runner CLI codes.

Use only synthetic cases here. Captured output and traceback detail are reduced
by default to avoid exposing provider exception contents. Never enable local
variable dumps or HTTP debug logging when running with real credentials.
This is judge validation on saved answers, not live Wealthfolio regression.

## Run a live Wealthfolio regression

The first live scenario is `datasets/holdings_regression.json`. It expects the
existing synthetic portfolio: AAPL 10, MSFT 5, NVDA 15, VWCE 50 and two cash
balances in EUR and USD. The test reads `/api/v1/holdings/query` to verify this
precondition. It does not create or change holdings; a mismatch is a setup ERROR
and prevents assistant/judge calls. Use a dedicated synthetic Wealthfolio instance.

```sh
.venv/bin/python -m pytest regression/ -v \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088 \
  --html=reports/regression.html --self-contained-html

# Run just the final-answer check; it still fetches a fresh assistant response.
.venv/bin/python -m pytest regression/ -k answer_count -v \
  --assistant-model gpt-6-astra --judge-model gpt-6-astra \
  --wealthfolio-url http://127.0.0.1:8088
```

Architecture impact: test code calls the existing web chat endpoint
`POST /api/v1/ai/chat/stream` with the question and explicit OpenAI model config.
It omits `threadId`, so each run creates a new conversation in Wealthfolio's
existing history. These conversations are retained. No provider settings,
portfolio data, application code, or judge rubric are changed. This tests the
running web instance, not the Tauri runtime or an automatically rebuilt checkout.
The assistant uses its normal tools and prompt; no expected answer is supplied.

One module-scoped fixture makes one assistant request and one judge request;
both pytest checks inspect that same run. The existing `evaluate_holdings`
checks structured tool data, while `judge_holdings` checks final message text.
The judge receives trusted scenario counts, not data copied from the tool.
A wrong answer is FAILED, not xfail, so the exit code remains nonzero until the
behavior actually passes. A passing run alone does not prove a permanent fix.
Tool metadata (`originalCount`, `truncated`) is recorded but not scored yet.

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
`reports/regression.html` is overwritten when that command runs again.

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
The three examples and even the full ten cases provide educational feedback,
not evidence of broad reliability or a held-out validation set.

## Existing trace

`traces/holdings_count.txt` is a reduced excerpt of the real Wealthfolio trace
supplied in chat (run `01a2174b-140c-7207-beeb-dfe9d772e019`). It preserves the
tool call, symbols, quantities, holding types, count metadata, and final answer.
Other financial fields and lifecycle events were omitted; it is not a raw export.
Concatenated JSON objects deliberately match the source format.

The deterministic evaluator checks aggregate symbol/quantity correctness,
duplicates and cash exclusion against trusted reference data. It does not check
`originalCount`, `truncated`, valuations, or the assistant's answer. A passing
tool evaluation does not validate the full tool contract or final answer.
