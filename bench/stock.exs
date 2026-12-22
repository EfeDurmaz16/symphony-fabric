# Run from the pinned Symphony elixir directory with MIX_ENV=test mix run --no-start.
alias SymphonyElixir.{Orchestrator, Workflow}
alias SymphonyElixir.Tracker.Issue
Logger.configure(level: :error)
root = System.fetch_env!("SF_ROOT") |> Path.expand()
command = System.fetch_env!("SF_CODEX")
slots = String.to_integer(System.get_env("SF_SLOTS", "2"))
true = slots in 1..10
:ok = File.mkdir(root)
File.chmod!(root, 0o700)
ws = Path.join(root, "work")
script = Path.join(__DIR__, "tasks.py")
task = fn action, id -> System.cmd("python3", ["-I", script, action, id, Path.join(ws, id)], stderr_to_stdout: true) end

issues =
  for n <- 1..10 do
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

File.write!(workflow, """
---
tracker:
  kind: memory
polling:
  interval_ms: 200
workspace:
  root: #{JSON.encode!(ws)}
agent:
  max_concurrent_agents: #{slots}
  max_turns: 1
codex:
  command: #{JSON.encode!(command)}
  read_timeout_ms: 60000
  turn_timeout_ms: 180000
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

loop = fn loop, remaining, started, ok ->
  Process.sleep(25)
  if now.() - start > 1_200_000, do: raise("Deadline expired")
  state = :sys.get_state(pid)

  started =
    Enum.reduce(Map.keys(state.running), started, fn id, acc ->
      unless MapSet.member?(acc, id), do: emit.(%{event: "dispatch", id: id})
      MapSet.put(acc, id)
    end)

  {finished, left} =
    Enum.split_with(remaining, fn issue ->
      Map.has_key?(state.retry_attempts, issue.id) or Map.has_key?(state.blocked, issue.id)
    end)

  if finished != [], do: set.(left)

  ok =
    Enum.reduce(finished, ok, fn issue, count ->
      {_, rc} = task.("check", issue.id)
      pass = MapSet.member?(state.completed, issue.id) and rc == 0
      emit.(%{event: "result", id: issue.id, passed: pass, valid_patch: rc == 0})
      if pass, do: count + 1, else: count
    end)

  if left == [] do
    emit.(%{event: "complete", passed: ok, slots: slots})
    GenServer.stop(pid)
    if ok != 10, do: System.halt(1)
  else
    loop.(loop, left, started, ok)
  end
end

loop.(loop, issues, MapSet.new(), 0)
