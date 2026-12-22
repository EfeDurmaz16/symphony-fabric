# Symphony Fabric

Run a single approved Symphony turn through Fabric. Try ten small Python repairs with the stock Symphony orchestrator, then observe how Fabric handles two occupied slots and a lost worker.

Experimental. The project adapter runs locally. Only the ten isolated fixtures can use the cloud experiment. This is an independent project with no upstream patches.

## Reproduce without provider accounts

Tested on macOS with Python 3.14, Git, Elixir 1.20.2, OTP 29, Node 22, pnpm and Codex CLI 0.172.0. Install [Fabric 0.5.0](https://github.com/EfeDurmaz16/fabric/releases/tag/v0.5.0) and set FABRIC_BIN to the absolute binary path. Use a trusted shell and a clean directory outside any checkout for the dependencies. This example starts at the root of this repository.

```sh
export FABRIC_BIN="$(command -v fabric)"
"$FABRIC_BIN" --version
deps="$(mktemp -d)"
export SYMPHONY="$deps/symphony"
git clone https://github.com/openai/symphony "$SYMPHONY"
git -C "$SYMPHONY" checkout --detach be10a1b79df723d6d7612b5651c8522704dafb2e
(cd "$SYMPHONY/elixir" && mix deps.get && MIX_ENV=test mix compile)
mkdir -p runs
python3.14 run.py stock runs/control
python3.14 run.py fabric runs/local
```

For the loss scenario, install Capsule and ensure the pinned Codex executable is on PATH. The guest CLI uses a scripted loopback service with an empty home. No model account is needed.

```sh
export CAPSULE="$deps/capsule"
git clone https://github.com/EfeDurmaz16/capsule "$CAPSULE"
git -C "$CAPSULE" checkout --detach 8e823ef0c0563224eb2f03cc8b373582d8e3971f
(cd "$CAPSULE" && pnpm --filter @capsule-sdk/core --filter @capsule-sdk/e2b --filter @capsule-sdk/daytona install --frozen-lockfile --ignore-scripts && pnpm --filter @capsule-sdk/core build)
export CAPSULE_CORE="$CAPSULE/packages/core/dist/index.js"
python3.14 run.py loss runs/replacement
python3.14 -m unittest discover
```

Use a fresh output path each time. Read events.jsonl for dispatch samples and validated outcomes. In loss mode inspect provider.log and the trace with the overflow event. A failed check exits nonzero. The driver consumes its private memory tracker after each attempt. It never posts to an issue tracker.

## Recover a Codex session

[Reproduce the paired loss experiment](LIVE.md#paired-executor-loss-on-issue-2) with temporary local directories or real sandboxes. A clean replacement receives a verified edit and two messages. A second Codex process must resume the original session ID and answer a question using only the prior conversation. This feature is limited to the isolated benchmark.

[Live results and tradeoffs](evidence/stages/README.md) cover verified loss, reusable runtimes, parallel setup and a warm standby.

## Results

One local run per arm. Startup, Git fixture creation and provider dependency installation are excluded. Timings include the orchestrator and AST validation. Tasks supply the required expression. There is no coding quality or productivity claim.

| Run | Slots | Verified | Time |
| --- | --- | --- | --- |
| [Stock](evidence/stock.jsonl) | 2 | 10/10 | 1.197 s |
| [Fabric](evidence/fabric.jsonl) | 2 | 10/10 | 2.700 s |
| [Injected loss](evidence/loss.jsonl) | 2 + 1 | 10/10 | 21.415 s |

The same two slots cost an extra 1.503 seconds across ten scripted edits. The third arm changes concurrency and injects failure. [Provider events](evidence/provider.jsonl) show local stand-ins, not live accounts. The [Fabric trace](evidence/recovery.jsonl) records the superseded attempt and verified successor. Loss to verified restore took 11.624 seconds, including about 10.2 seconds between noticing loss and Fabric reporting unknown.

Earlier pilots failed due to a binary path collision, an environment leak into Fabric CLI probes and a removed helper. In the environment pilot system Codex processes started unexpectedly and the run was stopped. No successful model response was established. The CLI and daemon now receive only the isolated home, state and executable search path. Do not use these results as cloud timings.

## Use a trusted issue workspace

In a separate trusted Symphony deployment configure one turn, a disposable Git checkout per issue and no SSH hosts. Set codex.command in WORKFLOW.md to an absolute command such as `/absolute/python3.14 /absolute/symphony-fabric/adapter.py --project`. Set agent.max_turns to 1. Export:

* SF_PROJECT_ROOT pointing to Symphony's workspace root.
* SF_APPROVALS pointing to a private 0700 directory outside that root.
* FABRIC_BIN pointing to Fabric 0.5.0 and SF_HARNESS to an executable Codex wrapper configured for a dedicated account. The daemon supplies an isolated HOME and PATH. Supply the wrapper's own auth securely. Never put credentials in a worktree.

The first invocation rejects execution and writes a private preview JSON. Read the workspace, full tracked tree, prompt and revision. To approve, replace KEY below with the preview filename without .json. Let Symphony retry the same prompt and commit.

```sh
printf '%s\n' KEY > "$SF_APPROVALS/KEY.allow"
```

One claim per approval. Inspect .events and .patch before accepting any change. Existing regular text files only. The working tree must be clean, including ignored files. The adapter checks the patch before applying it to the disposable workspace. It never pushes. If a claim exists, reconcile the workspace and any external effects before issuing another approval. The local project test uses a scripted executable. Real tracker workflows may vary their retry prompts.

## Execution boundaries

Symphony owns issues. The adapter implements only initialize, thread/start and a single text turn. It does not implement interactive tool approvals, tracker updates or persistent Codex conversations. Use only trusted workflows without required dynamic tools. A dedicated Fabric daemon dispatches local work. Two process locks bound the local benchmark slots. A full Fabric capacity observation allows one overflow reservation. This is a snapshot, not a cluster wide reservation.

[Cloud protocol and opt in](LIVE.md). The provider bridge uses Capsule for artifact manifests and the provider SDKs for sandbox lifetime. It stops the source deliberately after checkpoint acknowledgement. It verifies the exact file and runs a separate syntax check on the replacement. It does not recover process memory or replay external writes. Host failure and network partitions are outside this test.

The Fabric client and proxy code adapt [hermes-fabric](https://github.com/EfeDurmaz16/hermes-fabric/tree/c020347) under MIT. See [LICENSE](LICENSE).
