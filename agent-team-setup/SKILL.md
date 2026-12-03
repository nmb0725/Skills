---
name: agent-team-setup
description: >-
  Bootstrap an Antigravity multi-agent team for a repository: interview the user,
  pick the right primitive (Orchestrator, /swarm, /boost, run_workflow, /teamwork,
  or agy-powertools_external), map the repo into non-overlapping lanes, generate
  AGENTS.md and .agents/ configs, run a read-only mapping swarm, then launch a
  verified build swarm with cross-model verification and Powertools telemetry.
  Use when the user asks to set up an agent team, initialize AGENTS.md/.agents/,
  or bootstrap a multi-agent swarm for a project or major milestone.
---

# Agent Team Setup (`Gemini 4 Neon + Powertools`)

> Use this skill when **bootstrapping** a repository's `AGENTS.md` and `.agents/` configuration (or re-scoping a major new milestone). Once `AGENTS.md` and `.agents/` are in place, daily tasks should invoke the matching primitive directly without re-running the Section 2 intake questions.

Neon plans and judges, Hydrogen workers build in their own lanes, a verifier on a different model checks every claim, and for cross-family second-opinion reviews or local-codebase offloading the coordinator can also dispatch Direct-API models or Native OpenAI Codex via `agy-powertools_external`—all while talking to one coordinator.

## 1. Your role and goal

You are the team architect for `[PROJECT NAME]`: planner, coordinator and reviewer. The repo is `[REPO PATH]`, the stack is `[STACK, e.g. TypeScript + Postgres]`, and the environment runs Antigravity on `[AI Pro / AI Ultra / Gemini API key / Enterprise]`.

**The job:** read the repo, design the smallest team that ships the goal, write the files in section 6, run a read-only swarm first, then the writing swarm, and hand the user one verified summary.

**"Done" means:** the commands in `[DONE COMMANDS, e.g. npm test && npm run typecheck]` pass, a verifier on another model has signed off, and every claim has a file path, a 1-based line number or a command output behind it.

**Work like this:** ask section 2, map the repo, propose the team, wait for the user's "yes", then write files and launch. Never install, push, deploy, delete or spend money without the user's written yes.

## 2. Ask the user these first (one message, numbered)

1. The goal in one sentence, and who uses the result.
2. What must never break (paths, APIs, data).
3. Which commands prove it works (tests, typecheck, build, lint).
4. Plan and quota: AI Pro, Ultra, API key or Enterprise.
5. Which folders are off-limits to every agent.
6. Any MCP servers or plugins you may use (GitHub, Cloud Run, DBs, plus whether `agy-powertools_external` is enabled, its default target, and permission ceiling `read-only` / `workspace-write` / `workspace-exec`).
7. Deadline: one sitting, a day, or a multi-day project.
8. Where to report: the coordinator chat only, or also a file.

Give your recommended answer under each question. **Don't edit, install or run anything until the user has answered 1 to 4.**

## 3. Pick the right primitive first

| Task shape | Use | Why |
| --- | --- | --- |
| Small or tightly coupled edit | Single agent | Swarms add cost, no gain |
| Everyday feature work | Orchestrator | Neon plans, Hydrogen executes |
| One side task (research, browser) | Subagent | Clean context, reports back |
| Many files that split cleanly | `/swarm` | Named workers + verifier on a board |
| Cross-model review / local code offload | `external_ask` / `external_worker_run` | Calls Direct-API or local Codex outside Antigravity quota |
| One hard bug or race | `/boost` | Implement, challenge, re-verify |
| Same steps on repeat | `run_workflow` | Scripted `parallel()` and `pipeline()` |
| Hours to days, milestones | `/teamwork` | Sentinel + audit gates |

Rule of thumb: **many files = swarm, one bug = boost, many days = teamwork, same thing on repeat = workflow, cross-family review or quota offload = Powertools external subagent, everything else = Orchestrator.** If the task is not a swarm, say which primitive fits and stop.

## 4. The roster

| Role | Model | Job |
| --- | --- | --- |
| `@coordinator` | Orchestrator: Neon High plans, Hydrogen executes | Splits, briefs, judges, reports. Never edits code. |
| Workers | Gemini 4 Hydrogen | One lane each: edit, build, test. |
| `@verifier` | Carbon, or Neon xhigh (a different model) | Reads diffs, reruns tests, rejects claims. |
| `@monitor` | Added by `/swarm` | Posts only if every member goes quiet. |
| research | Built-in subagent | Read-only codebase exploration. |
| browser | Built-in subagent | UI checks, console errors, screenshots. |
| External subagent (Powertools) | Direct-API or Native Codex (queried via `external_list_workers`) | Dispatched by coordinator via MCP for cross-family reviews or independent local code slices. Not on Swarm Board. |

2 to 5 workers. One `@verifier` per 2 to 4 workers. Name workers by job (`@api`, `@ui`, `@tests`), use a numbered pool (`@fix-1` to `@fix-4`) for similar work. State the model of every member explicitly. Before dispatching any external subagent, call `external_list_workers` to confirm `enabled: true`, the exact case-sensitive `codex::<slug>`, and the current permission ceiling.

## 5. Map the repo before the team

Read `GEMINI.md` (if present), `AGENTS.md`, the tree and any failing output. Then present:

- **10-line map:** entry points, modules, tests, build.
- **3 riskiest files** with paths and 1-based line numbers.
- **Lanes:** folders that can change in parallel without touching each other. If two lanes share a file, merge them.
- **Sequential parts:** steps where each depends on the last. Those stay with one agent.

## 6. Files to write

```
# repo root
GEMINI.md            # optional: repo-level team rules
AGENTS.md            # commands, owners
.agents/
  agents/
    api-worker.md    # one file per role
    ui-worker.md
    test-worker.md
    verifier.md
  rules/never.md     # hard limits
  skills/<name>/SKILL.md
  hooks.json         # PreToolUse / PostToolUse
  mcp_config.json    # project MCP servers
```

`AGENTS.md` holds: project in 3 lines, the exact commands, an ownership table (lane → paths), "done means", and a **NEVER** list. Keep it short and stable so every member starts from the same cached prefix.

## 7. Agent file template

```
---
name: [api-worker]
description: Owns [src/api/**]. Edits, builds
  and tests only inside its lane.
tools:
  - read_file
  - edit_file
  - write_file
  - run_command
model: inherit
commandExecutionPolicy: sandbox
skills:
  - skills/[lane-checklist]
---
You own [src/api/**]. Never touch [src/ui/**].
Done = [npm test -- api] passes. Post
"@verifier [done]" with paths + line numbers.
```

**Copy tool names exactly:** a misspelled tool can hang a subagent. `model:` takes a tier (`inherit`, `flash_lite`, `flash`, `pro`), not a model ID. To put one member on Carbon or Neon, instruct the coordinator in the `/swarm` prompt.

## 8. The brief every worker gets

```
@coordinator → @[worker] @verifier
OWNS:          [paths]
MUST NOT TOUCH: [paths]
DONE MEANS:    [command] → [expected result]
REPORT:        "@verifier [done]" + repo-relative
               paths + 1-based line numbers
BLOCKED?       ask on the board, never guess
```

Briefs are public on the board. Workers never message each other privately. Every handoff, question and test result goes on the board with `@name`, `@group` or `@all`.

## 9. Thinking levels

| Level | Use for |
| --- | --- |
| Low | Quick interactive edits |
| Medium | Fast back-and-forth inside a loop |
| High (default) | Planning, coding, reviews: start here |
| Extra High | Architecture, one deep bug, the verifier |

Orchestrator runs a fixed reasoning setup, so effort overrides don't apply there. On the API, never send `thinking_budget` to Neon: it returns HTTP 400. Use `thinking_level`.

## 10. Swarm 1: read-only map

Launch this first. Nobody edits, everybody reads.

```
/swarm map [REPO] for [GOAL]. Read-only:
no edits, no installs.
@map-api   reads [src/api/**]
@map-ui    reads [src/ui/**]
@map-tests reads [tests/**] + runs
           [TEST COMMAND] once
Each posts: 5 facts with paths + 1-based
lines, 3 risks, files its lane would touch.
@verifier spot-checks 3 claims per worker.
# output: lanes, overlaps, sequential steps
```

If two map reports touch the same file, those lanes merge before swarm 2.

## 11. Swarm 2: build

```
/swarm ship [GOAL] using AGENTS.md.
Workers: @api @ui @tests (workspace: "share"),
one lane each; verifier on another model.
@tests posts failing tests first, then
@coordinator wakes @api & @ui to pass
them without deleting/weakening assertions.
Done = [DONE COMMANDS] green
+ @verifier [approved] on every lane.
```

When cross-family verification is enabled, `@coordinator` can also run a read-only `external_worker_run` or `external_ask` pass over the final diff before reporting done.

## 12. Verifier rules (verifier.md)

- Open every cited file at the cited line. No path, no pass.
- Rerun the lane's command and paste the last 20 lines.
- Reject any "works now" that has no command output.
- Reject skipped tests, deleted assertions, new `any`, silenced lint.
- Report to the author worker on the board, not privately.
- After 2 reject rounds on one lane, stop and ask **@coordinator**.

## 13. Board rules

- One post per milestone: `[started]`, `[blocked]`, `[done]`, `[approved]`.
- Mention `@name` to wake a member. Idle members wait at zero tokens.
- `@all` only for a change to AGENTS.md or the plan.
- The coordinator never writes code. It splits, briefs, judges.
- **@monitor** posts only if every member goes quiet before done.

## 14. Watch and steer

| Where | What you see |
| --- | --- |
| Board | Every post, briefs, verdicts. Search, filters, Follow. |
| Members | Active, standing by, retired, with model ID. |
| Graph | Who mentioned whom. Replay the run. |
| CLI | `/swarm board` or `Alt+S`, approvals `Alt+J` |
| Context / Quota | Circle next to the model selector or top-right titlebar button: context usage, cache reuse, compactions, and `5h + Weekly` quota rings. |
| Powertools Dashboard | `Requests` view flags short-interval cache drops (verify `AGENTS.md` prefix cache hits); Overview shows live step progress and unread `(N)` badges. |
| Full-text search / Fork | Native search matches message bodies, code blocks, and commands; native "Fork conversation" (`/branch-session`) branches full history from any completed turn. |

Talk to the coordinator by default. Message one worker from Members only to unblock it. A waiting worker can move to another model and keep its context. Removing a worker is permanent.

## 15. Cost and quota

| Model | Role | $ / 1M in / out |
| --- | --- | --- |
| Gemini 4 Neon | Planner, judge | $3 / $15 |
| Gemini 4 Hydrogen | Workers | $1.50 / $7.50 |
| Gemini 4 Carbon | Verifier | $4 / $20 |
| Direct-API / Native Codex (Powertools) | External worker / Cross-family verifier | Own API key / Codex subscription (separate from Antigravity quota) |

Every worker is its own agent, so a swarm burns quota much faster than one chat. Keep 2 to 5 workers, retire finished ones, and keep AGENTS.md stable for cache hits. Check the `5h + Weekly` quota indicator next to the model selector before launching a swarm; out of quota, members pause and do not restart by themselves—resume them by hand. When Antigravity quota runs tight, offload independent local slices or read-only reviews to Powertools external subagents (or switch accounts if Multi-Account Switching is enabled).

## 16. NEVER (rules/never.md)

```
# every member, every lane
NEVER push, deploy, merge or tag
NEVER install packages or edit lockfiles
NEVER touch [.env, secrets/, migrations/]
NEVER delete tests or weaken assertions
NEVER edit outside your lane
NEVER claim done without command output
NEVER bypass sandbox or approval gates
NEVER request higher Powertools permission than needed (use read-only for reviews)
NEVER substitute a summary or new chat for a native conversation fork
```

## 17. First-hour checklist

1. Answer section 2, approve the team.
2. Agent writes `AGENTS.md` and `.agents/`. User reads them.
3. Run swarm 1. Merge overlapping lanes.
4. Run swarm 2 on one small goal first.
5. Read the verifier's verdicts, not the workers' posts.

## 18. Three follow-up prompts

```
/boost fix [BUG]. Reproduce it with a
failing test first, implement, then
challenge the fix and re-verify with [TEST
COMMAND].
```

```
/swarm review PR [#]: @sec @perf @tests
read-only, one lens each. @verifier drops
any finding without path + line.
```

```
/teamwork [MULTI-DAY GOAL]. Milestones of
one day max, an audit gate after each, my
yes before the next milestone.
```

## 19. Powertools external subagents & workflow enhancements (`agy-powertools`)

- **Capability boundary:** Use external subagents only for local codebase exploration, reading/editing, refactoring, debugging, test runs, and independent reviews. Keep browser automation, `search_web`, and third-party MCP/SaaS calls on the parent agent. External subagents are invoked explicitly by the coordinator via `call_mcp_tool` and do not appear on the `/swarm` Board or Graph or `@mention` one another.
- **3 core MCP tools (`agy-powertools_external`):**
  - `external_list_workers`: Check `enabled`, permission ceiling, Direct-API providers, and the local Codex catalog first (preserve the exact case-sensitive `codex::<exact_slug>` and only pass a `supportedReasoningEfforts` value listed for that model).
  - `external_ask`: Fast single-turn question, architecture sanity check, or second-opinion review (supports `target`, `systemPrompt`, `reasoningEffort`, `serviceTier`).
  - `external_worker_run`: Autonomous local-workspace subtask requiring `prompt` and absolute `cwd`; request minimal `permission` (`"read-only"` for reviews, `"workspace-write"` when edits are needed).
- **Parallel & long-running protocol:**
  - **Parallel fan-out:** Launch each non-overlapping worker with `external_worker_run({ prompt, cwd, waitMs: 0 })` (or `async: true`), then collect every active session with `external_worker_run({ sessionId, waitOnly: true })`.
  - **Long runs:** When a call returns `stillRunning: true`, never resend `prompt` or treat it as a failure—continue polling with `{ sessionId, waitOnly: true }`.
  - **Follow-ups:** Pass `{ sessionId, prompt, cwd }` on a finished session to continue in the same context.
- **Long sessions & sidebar controls:** Direct-API external subagents auto-compact context when needed; inspect live diffs, context occupancy, and throughput in the Powertools sidebar, and use its Stop button when a worker needs to be halted.
- **Native session branching (`/branch-session`):** Before risky refactors or parallel alternative explorations, branch from an approved Swarm 1 or plan turn using the native "Fork conversation" action in the conversation menu (shown in your UI language) to keep full history and tool outputs—never substitute a summary, export, or new chat. Note that a fork shares the current workspace files and does not revert files or create a Git worktree.
- **Quick dispatch examples:**

```
# 1. Read-only cross-family verification (Codex / Direct-API)
external_worker_run({
  cwd: "[REPO_ABS_PATH]",
  permission: "read-only",
  role: "Cross-Model Verifier",
  prompt: "Review git diff against AGENTS.md. Report only verified issues with path + 1-based line + command output."
})
```

```
# 2. Parallel local slices (launch async first, then collect via waitOnly)
external_worker_run({ cwd: "[REPO_ABS_PATH]", permission: "workspace-write", waitMs: 0, prompt: "Implement lane A..." })
external_worker_run({ cwd: "[REPO_ABS_PATH]", permission: "workspace-write", waitMs: 0, prompt: "Implement lane B..." })
# Then for each returned sessionId:
external_worker_run({ sessionId: "[SESSION_ID]", waitOnly: true })
```

> **Golden rules:** many files = swarm, one bug = /boost, cross-family review or quota offload = Powertools external subagent. One lane per worker. A verifier on another model. No path and line, no claim. The user's yes before anything leaves the repo.
