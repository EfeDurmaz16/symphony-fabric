# Run from the pinned Symphony elixir directory with MIX_ENV=test mix run --no-start.
alias SymphonyElixir.{Orchestrator, Workflow}
alias SymphonyElixir.Tracker.Issue
Logger.configure(level: :error)
root = System.fetch_env!("SF_ROOT") |> Path.expand()
treatment = System.get_env("SF_TREATMENT") == "yes"
"2" = File.read!(Path.join(root, "index")) |> String.trim()
quote_path = fn path -> "'" <> String.replace(path, "'", "'\\''") <> "'" end
command = if treatment, do: System.fetch_env!("SF_CODEX"), else: quote_path.(Path.join(__DIR__, "control.py"))
slots = 2
true = File.dir?(root)
ws = Path.join(root, "work")
script = Path.join(__DIR__, "tasks.py")
task = fn action, id -> System.cmd("python3", ["-I", script, action, id, Path.join(ws, id)], stderr_to_stdout: true) end

issues =
  for n <- [2] do
    id = to_string(n)
    {_, 0} = task.("init", id)
    repo = Path.join(ws, id)

    for args <- [
          ["init", "-q"],
          ["add", "--", "TASK.md", "repair.py"],
          ["-c", "user.email=bench@example.invalid", "-c", "user.name=Benchmark", "-c", "core.hooksPath=/dev/null", "commit", "--no-gpg-sign", "-qm", "fixture"]
        ] do
      {_, 0} = System.cmd("git", args, cd: repo, env: [{"GIT_AUTHOR_DATE", "2024-01-01T00:00:00Z"}, {"GIT_COMMITTER_DATE", "2024-01-01T00:00:00Z"}])
    end

    %Issue{id: id, identifier: id, priority: n, title: "Repair #{id}", state: "Todo", dispatchable: true}
  end

workflow = Path.join(root, "WORKFLOW.md")

true = File.read!(Path.join(root, "TASK.md")) == File.read!(Path.join(ws, "2/TASK.md"))

File.write!(workflow, """
---
tracker:
  kind: memory
polling:
  interval_ms: 200
workspace:
  root: #{JSON.encode!(ws)}
hooks:
  after_create: #{JSON.encode!("python3 -I " <> quote_path.(script) <> " init 2 .")}
agent:
  max_concurrent_agents: #{slots}
  max_turns: 1
codex:
  command: #{JSON.encode!(command)}
  read_timeout_ms: 600000
  turn_timeout_ms: 630000
  thread_sandbox: workspace-write
  approval_policy: never
---
Read TASK.md and fix repair.py exactly as specified. Do not change any other files.
""")

Workflow.set_workflow_file_path(workflow)
set = fn remaining -> Application.put_env(:symphony_elixir, :memory_tracker_issues, remaining) end
set.(issues)
{:ok, _} = Task.Supervisor.start_link(name: SymphonyElixir.TaskSupervisor)
now = fn -> System.monotonic_time(:millisecond) end
start = now.()

emit = fn data ->
  line = JSON.encode!(Map.put(data, :ms, now.() - start))
  File.write!(Path.join(root, "events.jsonl"), line <> "\n", [:append])
  IO.puts(line)
end

{:ok, pid} = Orchestrator.start_link()

loop = fn loop, retry ->
  Process.sleep(50)
  if now.() - start > 660_000, do: raise("Deadline expired")
  state = :sys.get_state(pid)

  cond do
    MapSet.member?(state.completed, "2") ->
      set.([])
      {_, rc} = task.("check", "2")

      if treatment do
        result = %{event: "complete", valid_patch: rc == 0, ms: now.() - start}
        File.write!(Path.join(root, "treatment.json"), JSON.encode!(result))
        true = rc == 0
      else
        true = retry
        true = File.exists?(Path.join(root, "control.json"))
      end

      emit.(%{event: "complete", valid_patch: rc == 0})
      GenServer.stop(pid)

    map_size(state.blocked) > 0 ->
      raise "Blocked issue"

    Map.has_key?(state.retry_attempts, "2") ->
      if treatment or not File.exists?(Path.join(root, "lost")) or state.retry_attempts["2"].attempt > 1 do
        raise "Unexpected executor failure"
      end

      unless retry, do: emit.(%{event: "executor_loss"})
      loop.(loop, true)

    true ->
      loop.(loop, retry)
  end
end

loop.(loop, false)
