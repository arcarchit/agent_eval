# Interview day: demo + live coding

Format: demo the platform, then they ask you to **build something on top of it**, live. This page covers how to
prepare tonight, how to add a harness in ~10 minutes, and the extensions they are most likely to ask for, with the
exact files to change. Practise 2–3 of them tonight, then `git checkout .` so the work is not pre-committed.

---

## 1. Tonight (about 1.5 hours)

- [ ] `git checkout main && git pull`, then start the app the way you will demo it (`./scripts/run-local.sh` is faster
      to rebuild than Docker during live coding).
- [ ] Check that every model you will use answers: `./scripts/run-local.sh cli --model <name> "Say hi"`. Check your OpenRouter credits.
- [ ] Open your finished experiment (`33037e1d`, Llama 3.3 70B vs Ministral 8B) and the two trajectories you will show:
      `33037e1d-4` (Llama writes the tool call as text) and `33037e1d-5` (Ministral really calls `write_file`).
- [ ] **Practise the planner harness (section 3) from an empty file, with a timer.** Target: under 10 minutes including
      the test and one CLI run.
- [ ] Practise one more item from section 4. Pick #1 (text tool calls) or #2 (pass^k).
- [ ] Offline backup: run `python3 scripts/fake_model_server.py` and the `offline-fake` model once (instructions are in `models.yaml`).
      If the Wi-Fi or OpenRouter fails mid-demo, switch to it and say so.
- [ ] Have these files open in the editor: `worker/harnesses/base.py`, `baseline.py`, `__init__.py`,
      `api/src/catalog.ts`, `worker/failures.py`, `api/src/stats.ts`, `worker/tests/test_worker.py`.

## 2. The demo (5–7 minutes)

Follow the read-aloud script in `docs/SUBMISSION.md`. The short version:
1. **Architecture**, 30 s: Vue → NestJS (state, scheduling, statistics) → one Python process per trial → harness → grader.
2. **Config**: create one, then change a setting and show it becomes `@v2` (immutable and versioned).
3. **Experiment page** for `33037e1d`: pass rates with CIs, "no significant difference", **per-category split**
   (Ministral wins hard/coding, Llama leans ahead on reasoning/skill), cost and latency next to quality.
4. **Drill down**: `code-01` cell → trial `33037e1d-4` → Llama writes `write_file(...)` as *text*, no file is created,
   the hidden test fails. Then `-5`, where Ministral makes a real tool call.
5. **Honest limit**: the failure category says `wrong_answer`, which hides the real cause. (This is the best lead-in
   to live coding: "this is what I would build next", section 4 #1.)

## 3. Adding a harness live

**There are three places to touch.** Say this out loud; it shows you know the design:
1. `worker/harnesses/<name>.py`: the adapter;
2. `worker/harnesses/__init__.py`: register the name;
3. `api/src/catalog.ts` `HARNESSES`: so the API and UI accept it.

(Two lists is a known wart; the fix would be auto-discovery, see FEATURES roadmap.)

### Option A, about 10 minutes (recommended): a new *prompting strategy* as a subclass
The baseline exposes `system_prompt(config, tools)`, so a strategy harness overrides only that:

```python
# worker/harnesses/planner.py
"""Planner harness: the baseline tool loop, but the agent must plan first and check its answer at the end."""
from harnesses.baseline import BaselineHarness


class PlannerHarness(BaselineHarness):
    name = "planner"

    def system_prompt(self, config, tools):
        return super().system_prompt(config, tools) + (
            "\nBefore using any tool, write a short numbered plan."
            "\nBefore your final answer, re-read the task and check every requirement is met.")
```
```python
# worker/harnesses/__init__.py
    if name == "planner":
        from harnesses.planner import PlannerHarness
        return PlannerHarness()
```
```ts
// api/src/catalog.ts
export const HARNESSES = ['hermes', 'baseline', 'planner'];
```
**Test it without a model** (add to `worker/tests/test_worker.py`):
```python
def test_planner_adds_instructions(tmp_path):
    from harnesses.planner import PlannerHarness
    client = FakeClient([reply('{"answer": "done"}')])
    h = PlannerHarness()
    h.make_client = lambda model: client
    trace = h.run({"prompt": "p"}, {"tools": ["file"]}, MODEL, *dirs(tmp_path))
    system = client.requests[0]["messages"][0]["content"]
    assert "numbered plan" in system and "helpful agent" in system
    assert trace.final_answer == '{"answer": "done"}'
```
**Run it:**
1. `uv run --no-project --with-requirements worker/requirements.txt python -m pytest worker/tests -k planner` (one command, no setup; plain `python`/`pytest` are not installed on macOS)
2. `./scripts/run-local.sh cli --harness planner --model <m> --task code-01`
3. Restart the app; it rebuilds the API with the new list.
4. In the UI: create `planner-<m>` and `baseline-<m>` configs that are identical except for the harness, then run
   both on a few tasks with N=3.

**Talking points:**
- This is a single-axis experiment: the comparison panel will say "differs in: harness".
- It tests a real hypothesis from our data: does an explicit plan stop Llama from writing tool calls as text?

### Option B, about 15 minutes: a harness from scratch
The "direct" harness in `docs/GUIDE.md` §5: one model call, no tools. Use it if they want to see the full
`Harness.run` contract: sessions, trace events, tokens, `call_model` for errors.

### Option C, 30+ minutes, talk it through first: wrap a real framework (OpenAI Agents SDK, smolagents, LangGraph)
1. Build the framework's agent from `config`: point its model client at `model.base_url` / `model.api_key`, and pass
   `model.request_params(...)` so routing and temperature stay identical.
2. Give it tools that act on `workspace` only.
3. Run it, then convert its message history into trace events (`assistant`, `tool_call`, `tool_result`).
4. Map its errors to `RetryableError` / `ProviderError`.

The Hermes adapter is the worked example. If time is short, explain these steps and build only the
message-to-trace conversion.

## 4. Likely asks: where the change goes

Approach for every ask:
1. Repeat the request and agree what "done" looks like.
2. Name the files you will touch.
3. Write a test first (the fake client or fake rows mean no network).
4. Implement, then show it in the CLI or UI.

| # | Ask | Files | Time |
|---|-----|-------|------|
| 1 | **Detect "tool call written as text"** (your Llama finding) as its own failure category | `worker/failures.py`: a rule before `wrong_answer`: no real `tool_call` events, and an `assistant` content that looks like `name(` or `{"name":` for a tool in `trace.available_tools`; `ui/src/api.ts` `FAILURE_HELP`; one test | 10 min |
| 2 | **Reliability metric: pass@k / pass^k** (τ-bench style) | `api/src/stats.ts` `summarize`: per task, pass@N = at least one of N passed, pass^N = all N passed, averaged over tasks; columns in `Experiment.vue`; test in `stats.test.ts`. For k < N: pass@k = 1 − C(n−c,k)/C(n,k), pass^k = C(c,k)/C(n,k) | 15 min |
| 3 | **Add a new grader type**, e.g. numeric with tolerance, or "contains all keywords" | `worker/graders.py`: one new `_x(g, answer)` plus one line in `grade()`; a task YAML using it; one test | 10 min |
| 4 | **Add a tool**, e.g. a calculator | GUIDE §6. Recipe A, baseline only: `Tools.__init__` + `Tools.call` + `TOOLSETS` (10 min). Recipe B, both harnesses: a shared `custom_tools.py`, plus registering it in Hermes' registry and turning off Hermes' tool search (25 min). Say the trap out loud: Hermes silently ignores unknown toolsets, so adding a tool to one harness only quietly breaks a harness comparison | 10–25 min |
| 5 | **Cost budget per experiment**: stop when spend > $X | `POST /experiments` accepts `max_cost_usd` (store it in the `experiments` row or a new column); `runner.runTrial` checks the summed `cost_usd` before starting and cancels the remaining trials (reuse the cancel logic and `markDoneIfFinished`); test with the fake worker | 15–20 min |
| 6 | **Early-stop judge voting**: stop once a majority is reached | `graders.judge` loop: `break` when `max(passes, fails) > votes / 2`; one test | 5 min |
| 7 | **Per-task timeout** override | task YAML `timeout_s`; `runner.runTrial`: `task.timeout_s ?? spec.timeout_s` | 5–10 min |
| 8 | **Retry errored trials** after topping up credits | new `POST /experiments/:id/retry-errors`: set `status='pending'` where `status='error'`, re-open the experiment, `runner.enqueue(ids)` | 10 min |
| 9 | **A different statistical test**, e.g. McNemar | `stats.ts`: on per-task majority outcomes (a pass if ≥ half the trials pass) → discordant counts b, c → chi² = (\|b−c\|−1)²/(b+c). Say why bootstrap stays primary (no natural trial pairing) | 15 min |
| 10 | **Compare 3+ configs / rank them** | explain: pairwise bootstrap for every pair, with a Holm correction; or a "baseline config" vs each other config. Build the endpoint if there is time | 20–30 min |
| 11 | **A task that needs memory / skills / long context** | a new `tasks/*.yaml` with `memory_setup` or made-up rules; nothing else changes. Good if they want to see "a new task is a file" | 5 min |
| 12 | **"Where does X happen?"** | trial isolation: `run_trial.run`; retries: `runner.runTrial`; the CI: `stats.compare`; the grader never reaching the agent: `agent_view`; fair requests: `Model.request_params` | – |

### Item 1 worked out (the most likely ask, given your demo)
```python
# worker/failures.py, before the final `return "wrong_answer"`
    if not calls and _tool_call_in_text(trace):
        return "text_tool_call"           # wrote a tool call as plain text instead of calling the tool

def _tool_call_in_text(trace) -> bool:
    texts = [e.get("content") or "" for e in trace.events if e["type"] == "assistant"]
    return any(f"{tool}(" in text or f'"name": "{tool}"' in text
               for tool in trace.available_tools for text in texts)
```
Test: `Trace(available_tools=["write_file"], final_answer="x")` with one assistant event whose content is
`'write_file(path="a.py", content="...")'` → `"text_tool_call"`. Then add the help text to `FAILURE_HELP`.
Show it: open experiment `33037e1d` after a **rerun**. Old trials keep their old category, which is itself a good
point: categories are computed when a trial runs, and recomputing them from stored traces would be the next step.

## 5. If something goes wrong live
- **Network or OpenRouter down:** `python3 scripts/fake_model_server.py` + the `offline-fake` model. The pipeline and UI still work.
- **Build error:** read it aloud. TypeScript errors give the file and line. The tests (`pytest -k`, `npx vitest run`) are faster than the UI.
- **Running out of time:** stop coding and explain the remaining steps and the test you would write. Interviewers grade
  reasoning and design as much as finished code.
- **An ask you don't know how to do:** say the files you would read first, then read them out loud. Every ask in the
  table above lives in one or two files.
