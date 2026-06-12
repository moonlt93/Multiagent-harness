# Reviewer Notes for Multi-Agent Platform Direction

## Purpose

This document records the review strategy used for the current project and the considerations required to evolve it from a README evaluation application into a reusable multi-agent platform.

The review did not treat the code as a generic FastAPI app. It evaluated whether the system can become a controllable multi-agent runtime where FastAPI owns the operational boundary, LangGraph owns workflow execution, and agents/tools remain replaceable units.

## Review Strategy

The review used the following strategy:

1. Separate application behavior from platform capability.
   The current product behavior is README evaluation. The platform capability is the ability to start, observe, pause, resume, cancel, and audit arbitrary agent graphs.

2. Treat FastAPI as the control plane.
   FastAPI should not be a thin wrapper around a graph call. It should own authentication, run creation, status lookup, event streaming, cancellation, rate limits, request validation, and operational error boundaries.

3. Treat LangGraph as the execution engine.
   LangGraph should own graph state, node routing, conditional edges, checkpointing, interrupts, and deterministic transitions between agents.

4. Keep the supervisor deterministic where possible.
   The supervisor should inspect state and choose the next node. It should not perform open-ended reasoning when a deterministic state transition is enough.

5. Separate messages from execution state.
   Chat or LLM messages are not enough for a multi-agent system. The platform needs explicit fields such as `run_id`, `graph_name`, `status`, `current_node`, `artifacts`, `human_tasks`, `tool_calls`, `errors`, and `final_output`.

6. Review persistence as part of correctness.
   A multi-agent platform is not durable if the active run only exists in process memory. Checkpoints, run metadata, event logs, workspace paths, pending human tasks, and artifacts must survive server restarts.

7. Treat tools as governed capabilities.
   Tools should not be hidden inside agent code. Each tool needs a name, schema, timeout, permission level, audit policy, and optional human approval requirement.

8. Prefer replayable observability over transient streams.
   SSE/WebSocket output should be backed by stored events. A client disconnect must not destroy the run or make prior events unrecoverable.

9. Review security at deterministic boundaries.
   Input validation, output redaction, authentication, permission checks, and audit logging should be implemented by server policy, not delegated to an LLM.

10. Keep the first migration compatible.
    The current `/evaluations` API can remain as a domain-specific adapter while the internal runtime moves toward generic `/runs`.

## Current Strengths

The project already has several platform-aligned decisions:

- FastAPI and CLI are separated from graph construction through an application service.
- The graph uses a supervisor pattern instead of unconstrained peer-to-peer agent chatter.
- The supervisor routing is deterministic and state-based.
- Independent domain agents use LangGraph fan-out with reducer-backed state fields.
- HITL gates use LangGraph interrupt semantics.
- A checkpointer abstraction exists.
- ReAct execution is centralized in a shared runtime.
- External KB content is wrapped as untrusted reference material.
- Output redaction and input validation exist as deterministic guards.
- Security regression tests cover trust-boundary and secret-redaction behavior.

These are good foundations. The main gap is not agent logic quality; it is platform runtime maturity.

## Main Gaps

### 1. Run Lifecycle Is Not Yet a Platform Primitive

The current service is centered on `EvaluationService` and `thread_id`. For a platform, execution should be centered on a generic `Run`.

Required platform concepts:

- `run_id`
- `graph_name`
- `input`
- `status`
- `created_at`
- `started_at`
- `completed_at`
- `cancelled_at`
- `error`
- `workspace`
- `checkpoint_thread_id`

The domain-specific README evaluation flow should become one graph registered under a name such as `readme_eval`.

### 2. Active Execution Depends on Process Memory

The current in-memory pending input and workspace maps make execution fragile across:

- server restart
- multiple API workers
- background worker split
- long HITL wait times
- rolling deploys

Checkpointing alone is not enough. Checkpoints preserve graph state, but the platform also needs durable run metadata, event history, pending human tasks, and artifact locations.

### 3. SSE Is Coupled to Execution

The current streaming endpoint starts or resumes execution directly. A platform should separate:

- run execution
- event persistence
- event subscription

SSE should replay stored events and then tail new events. Client disconnects should not cancel or consume the run.

### 4. Graphs, Agents, and Tools Are Not Registered Runtime Units

The current project has graph nodes and agents in code, but no registry abstraction.

Platform-level registries should expose:

- available graphs
- input/output schemas
- agent metadata
- model policy
- allowed tools
- risk level
- tool permission policy

This is what allows a second graph to be added without changing API routing or service orchestration.

### 5. Tool Governance Is Still Minimal

The current tool surface is small and mostly safe. A platform will eventually add tools such as file write, shell execution, HTTP requests, database queries, deployments, and external notifications.

Before adding those, the platform needs:

- tool permission levels
- audit logging
- timeouts
- input schema validation
- allowlists
- human approval rules
- per-agent tool scopes

### 6. Artifact Redaction Must Be Recursive

Final report redaction is not sufficient. Structured JSON artifacts can still contain copied credentials in fields such as `evidence`, `rationale`, `before`, or `after`.

All outbound artifacts should pass through recursive redaction before being written or served.

### 7. Production Auth Should Fail Closed

Development mode may allow missing API keys, but production mode should not start with authentication disabled.

Recommended rule:

- local/dev: auth may be optional
- staging/prod: missing API key or auth provider config is startup failure

## Platform Target Architecture

The target architecture should look like this:

```text
Client
  |
FastAPI control plane
  |
  |-- Auth / authorization
  |-- Run API
  |-- Event streaming
  |-- Human task API
  |-- Artifact API
  |
Application runtime
  |
  |-- RunService
  |-- GraphRegistry
  |-- AgentRegistry
  |-- ToolRegistry
  |-- EventBus
  |-- PolicyEngine
  |
Execution layer
  |
  |-- LangGraph compiled graphs
  |-- Checkpointer
  |-- Background workers
  |
Storage
  |
  |-- runs
  |-- run_events
  |-- human_tasks
  |-- artifacts
  |-- checkpoints
```

## Refactoring Milestones

### Milestone 1: Introduce Run Model

Goal:
Create a generic execution model without breaking the existing `/evaluations` API.

Work:

- Add `Run`, `RunStatus`, `RunCreate`, and `RunResult` domain models.
- Introduce `RunService`.
- Make README evaluation call `RunService.start(graph="readme_eval", input=...)`.
- Keep `EvaluationService` as a thin compatibility adapter.

Done when:

- A README evaluation has a `run_id`.
- Existing `/evaluations` behavior still works.
- Internal execution no longer assumes README evaluation is the only workflow.

### Milestone 2: Add Durable Run Store

Goal:
Remove platform-critical state from process memory.

Work:

- Add `RunRepository`.
- Store run metadata, workspace path, graph name, status, pending input, and pending resume command.
- Use SQLite first; keep the repository interface compatible with Postgres later.
- Ensure checkpointer thread id and `run_id` are consistently mapped.

Done when:

- Server restart does not make an existing run unqueryable.
- HITL pending state can be recovered.
- `_pending` and `_workspaces` are no longer the source of truth.

### Milestone 3: Add Event Store and Replayable SSE

Goal:
Separate streaming from execution.

Work:

- Add `RunEvent` model.
- Persist events such as `run_started`, `node_started`, `node_completed`, `tool_called`, `hitl_pending`, `run_completed`, `run_failed`.
- Make `/runs/{run_id}/events` replay previous events before following live events.
- Prepare for `Last-Event-ID`.

Done when:

- Refreshing the SSE client does not lose event history.
- Multiple clients can watch the same run.
- A disconnected client does not consume or cancel execution.

### Milestone 4: Introduce Graph Registry

Goal:
Make README evaluation one graph among many.

Work:

- Move graph registration into `GraphRegistry`.
- Register `readme_eval` with build function, input schema, output schema, and description.
- Add `GET /graphs`.
- Add generic `POST /runs`.

Done when:

- A second stub graph can be registered without touching the run API.
- FastAPI routes do not import a specific graph implementation directly.

### Milestone 5: Introduce Agent Registry

Goal:
Make agents inspectable and configurable runtime units.

Work:

- Define agent metadata: name, role, model policy, tools, risk level, input/output contract.
- Register `doctype-agent`, `structure-agent`, `language-agent`, `content-agent`, and `advisor-agent`.
- Add agent metadata to traces and events.

Done when:

- `GET /agents` can list registered agents.
- Agent model/tool policy is not scattered across node code.

### Milestone 6: Introduce Tool Registry and Permission Policy

Goal:
Control tool use before adding more powerful tools.

Work:

- Define tool metadata: name, description, input schema, permission level, timeout, audit requirement, approval requirement.
- Register `kb_search` and `submit_result`.
- Add policy checks before tool execution.
- Add event logging for tool calls and results.

Done when:

- Agents can only call allowed tools.
- Risky tools can require HITL approval.
- Tool execution is auditable by `run_id`.

### Milestone 7: Move Execution to Background Workers

Goal:
Make API requests independent from long-running graph execution.

Work:

- Make `POST /runs` create a run and enqueue work.
- Add a worker that executes LangGraph runs.
- Add cancel and retry mechanisms.
- Add concurrency limits.

Done when:

- A run progresses without an active SSE connection.
- `/runs/{run_id}/cancel` can stop future execution.
- Worker crash behavior is explicit.

### Milestone 8: Add Configurable LLM Provider Layer

Goal:
Remove model and Anthropic request details from business logic.

Work:

- Add `LLMProvider` interface.
- Add `AnthropicProvider`.
- Add model policy config for lead, worker, judge, and fallback roles.
- Allow fake provider injection in tests.

Done when:

- Models can be changed by config.
- Agent code asks for a role policy, not a hardcoded model string.
- SDK request compatibility can be tested in one place.

### Milestone 9: Formalize Artifact Store

Goal:
Make outputs first-class run-owned artifacts.

Work:

- Add `Artifact` model.
- Store artifact name, content type, path or URI, redaction status, and created time.
- Apply recursive redaction before persistence.
- Add `GET /runs/{run_id}/artifacts`.

Done when:

- All artifacts are discoverable by run.
- Secrets are redacted from markdown and structured JSON.
- Artifact access can be authorized.

### Milestone 10: Add Production Operations Guardrails

Goal:
Make the platform safe to run beyond local development.

Work:

- Fail closed auth in production.
- Add request size limits.
- Add rate limiting.
- Add structured JSON logs.
- Add health and readiness endpoints.
- Add token and cost budgets per run.
- Add timeout and cancellation policies.
- Add OpenTelemetry-compatible trace ids.

Done when:

- A production config mistake fails startup instead of exposing the service.
- A run can be debugged from `run_id` alone.
- Cost and latency can be attributed to graph, agent, and tool.

## Recommended Order

The highest-value order is:

```text
1. Run model
2. Durable run store
3. Event store and replayable SSE
4. Graph registry
5. Agent registry
6. Tool registry and permission policy
7. Background worker
8. Configurable LLM provider
9. Artifact store
10. Production guardrails
```

Do not start by adding more agents. The current bottleneck is not the number of agents; it is the lack of a durable, observable, policy-controlled runtime around them.

## Immediate Next Refactor

The first concrete refactor should be:

```text
EvaluationService
  -> RunService
  -> RunRepository
  -> EventStore
```

Keep the existing README evaluation API as an adapter:

```text
POST /evaluations
  -> RunService.start(graph="readme_eval", input={readme_text})
```

Then introduce generic platform APIs:

```text
POST /runs
GET  /runs/{run_id}
GET  /runs/{run_id}/events
POST /runs/{run_id}/cancel
POST /runs/{run_id}/human-tasks/{task_id}
GET  /graphs
GET  /agents
```

This preserves the current product behavior while moving the codebase toward the intended multi-agent platform architecture.

## Architect Review Addendum

This section records the architect-level review view. The focus is not whether the current README evaluation workflow works, but whether the structure can become a reusable multi-agent platform served through FastAPI with clean architecture boundaries.

## Architect Position

The current project is a well-structured domain application with multi-agent execution. It is not yet a full multi-agent platform.

The distinction is important:

- A domain application solves one workflow well.
- A platform provides a stable runtime where many workflows, graphs, agents, tools, permissions, and event streams can be added without changing the core API shape.

From an architect perspective, the next phase should not add more agents first. It should promote execution lifecycle, state, communication contracts, and policy controls into explicit platform primitives.

## Architecture Principles

### FastAPI as Control Plane

FastAPI should own the operational boundary:

- authentication
- authorization
- request validation
- run creation
- run status lookup
- event streaming
- cancellation
- human approval APIs
- artifact APIs
- rate limits
- error mapping

FastAPI should not directly behave as the graph executor. It should coordinate run creation and observation while execution is handled by the application runtime and, eventually, background workers.

### LangGraph as Execution Engine

LangGraph should own graph execution:

- graph state
- conditional routing
- node transitions
- fan-out and fan-in
- checkpointing
- interrupt and resume
- deterministic graph progress

The platform should avoid leaking LangGraph implementation details into HTTP routes. API routes should speak in platform terms: run, event, graph, agent, tool, artifact, human task.

### Supervisor as Deterministic Orchestrator

The current supervisor pattern is directionally correct. The supervisor reads state and chooses the next node without using an LLM.

This is a strong platform choice because it improves:

- debuggability
- repeatability
- cost control
- failure analysis
- auditability

The supervisor should remain a state transition controller. Worker agents should do the open-ended reasoning. The supervisor should decide based on explicit state fields such as completion, errors, approvals, budget, retry count, and cancellation flags.

### Agent Communication Through State Contracts

Agents should not communicate through hidden side effects or direct imports. The current blackboard-style state communication is the right direction.

However, platform-grade communication requires stronger contracts:

- typed input per agent
- typed output per agent
- append-only audit fields where history matters
- upsert semantics where latest state matters
- event emission for externally visible changes

Shared state should be treated as an API between agents.

## State Management Review

### What Is Good

- `domain_evals` and `react_trace` use reducers for parallel writes.
- Supervisor routing is based on explicit state fields.
- HITL gates use separate flags for document type confirmation and conflict resolution.
- Domain agents do not directly import each other.
- The graph returns all worker and gate results to the supervisor before synthesis.

### What Needs Refactoring

#### In-memory Run State

Current risk:

```text
_pending
_workspaces
```

These fields make active execution dependent on one Python process.

Architectural problem:

- restart loses executable run context
- multiple API workers cannot share state
- HITL wait state is not durable enough
- SSE reconnect behavior is fragile

Target:

```text
RunRepository
HumanTaskRepository
ArtifactRepository
EventStore
```

#### Single Human Decision Field

Current risk:

```text
human_decision: Optional[dict]
```

This overwrites earlier decisions. A platform needs audit history.

Target:

```text
human_decisions: list[HumanDecision]
human_tasks: list[HumanTask]
```

or store human tasks outside graph state and reference them by id.

Benefit:

- full approval audit trail
- easier compliance review
- easier UI rendering for past decisions
- safer replay and resume

#### Append-only Domain Evaluation List

Current risk:

```text
domain_evals: Annotated[list, operator.add]
```

This is fine for one successful fan-out, but duplicate execution can append repeated domain results.

Target:

```text
domain_evals_by_domain: dict[str, DomainEval]
```

or a custom reducer that upserts by `domain`.

Benefit:

- idempotent retries
- safer resume behavior
- cleaner final synthesis
- easier per-agent status tracking

#### Missing Degraded State

Current risk:

Fallback outputs are generated, but the supervisor mostly sees completion, not quality state.

Target:

```text
agent_statuses
errors
warnings
degraded_agents
retry_counts
budget_state
```

Benefit:

- distinguish successful completion from degraded completion
- allow supervisor to retry or ask for human approval
- expose quality state through API
- improve observability

## Agent Communication Review

The current communication model is:

```text
doctype-agent -> state
domain agents -> state reducer
advisor-agent -> reads domain_evals, writes improvements/conflicts
HITL gates -> update state
synthesizer -> renders final output
```

This is a good base. The main issue is provenance and contract strength.

Recommended improvements:

- Preserve source domain when advisor consumes weak items.
- Include agent name, node name, model policy, and confidence in every major output.
- Convert important dict payloads into Pydantic contracts at graph boundaries.
- Emit run events for meaningful communication points.
- Make conflict records reference the exact evaluator item they dispute.

Example target conflict shape:

```json
{
  "conflict_id": "conflict_001",
  "source_domain": "language",
  "source_agent": "language-agent",
  "source_item_label": "clarity",
  "evaluator_view": "score=3",
  "advisor_view": "requires major rewrite",
  "evidence": "...",
  "status": "pending_human"
}
```

This makes agent disagreement reviewable instead of just present.

## Refactoring Priority From Architect View

The refactoring order should follow platform risk, not implementation convenience.

| Priority | Refactor | Why First | Platform Benefit |
|---|---|---|---|
| P0 | Introduce `Run` model | Everything in the platform starts from a durable execution unit. | Generic execution API, lifecycle tracking, future graph reuse |
| P0 | Add `RunRepository` | Current state is process-local. | Restart safety, multi-worker readiness, HITL durability |
| P0 | Add `EventStore` | SSE is currently tied to execution. | Replayable events, reconnect safety, better debugging |
| P1 | Split execution from streaming | API connections should not own long-running work. | Background worker readiness, stable UX |
| P1 | Add `GraphRegistry` | README evaluation should become one registered graph. | Multiple workflows without API redesign |
| P1 | Make HITL append-only | Approval history is platform data. | Auditability, compliance, better UI |
| P1 | Upsert domain eval state | Retries should be idempotent. | Safer resume/retry, cleaner synthesis |
| P2 | Add `AgentRegistry` | Agent metadata should be inspectable and configurable. | Model policy control, trace enrichment |
| P2 | Add `ToolRegistry` | Tool use needs permission and audit policy. | Safer expansion to write/shell/network tools |
| P2 | Add configurable LLM provider | Model details should not be scattered in node code. | Vendor/model flexibility, easier testing |
| P3 | Formalize artifact store | Outputs need ownership, redaction, and access control. | Safer artifact APIs |
| P3 | Production guardrails | Operational safety must be explicit. | Secure deployment and cost control |

## Expected Benefits of the Refactor

### Operational Benefits

- Runs survive server restarts.
- Multiple API workers can serve the same platform.
- SSE reconnects do not lose state.
- Long-running graph execution is not tied to HTTP connection lifetime.
- Failed runs can be inspected by `run_id`.

### Product Benefits

- README evaluation becomes one workflow, not the entire architecture.
- New graph types can be added without rewriting FastAPI routes.
- Human approval UI can be built against stable task/event APIs.
- Artifacts can be listed, downloaded, redacted, and authorized.

### Engineering Benefits

- Clear separation between presentation, application runtime, graph execution, and infrastructure.
- Easier unit testing through repositories and provider interfaces.
- Reduced hidden coupling between agents.
- Cleaner failure handling.
- Better migration path from SQLite to Postgres or Redis-backed workers.

### Governance Benefits

- Tool usage becomes auditable.
- Agent decisions become traceable.
- Human decisions become append-only records.
- Authentication can fail closed in production.
- Token and model usage can be attributed to graph, agent, and run.

## Target Package Direction

The package structure should gradually move toward:

```text
src/
  presentation/
    api/
      routes_runs.py
      routes_graphs.py
      routes_agents.py
      routes_tools.py
      routes_artifacts.py
      routes_human_tasks.py
  application/
    run_service.py
    event_service.py
    human_task_service.py
    artifact_service.py
    registries.py
    policies.py
  domain/
    run_models.py
    event_models.py
    graph_models.py
    agent_models.py
    tool_models.py
    artifact_models.py
    human_task_models.py
  graph/
    readme_eval/
      build.py
      state.py
      routing.py
      nodes/
    registry.py
  infrastructure/
    persistence/
      run_repository.py
      event_store.py
      artifact_repository.py
      human_task_repository.py
      checkpointer.py
    llm/
      provider.py
      anthropic_provider.py
      model_policy.py
    tools/
      registry.py
      executor.py
      policy.py
    workers/
      worker.py
```

This structure keeps FastAPI clean, prevents graph details from leaking into routes, and gives the platform explicit extension points.

## Architect Recommendation

Proceed with the platform refactor, but keep the README evaluation API as a compatibility layer.

The first implementation slice should be small:

```text
1. Add Run domain model.
2. Add SQLite-backed RunRepository.
3. Move `_pending` and `_workspaces` source of truth into the repository.
4. Add RunEvent model and EventStore.
5. Make `/evaluations` create a run internally.
```

This gives immediate architectural value without forcing a full rewrite.

The guiding rule is:

```text
Do not add more agent intelligence until execution state, event history, and human decisions are platform-owned data.
```

That rule keeps the project aligned with the multi-agent platform target rather than becoming a larger single-purpose agent app.
