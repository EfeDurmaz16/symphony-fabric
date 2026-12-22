# Opt in to live validation

This path is experimental and can consume subscription quota and cloud credit. Run only with a private test profile, explicit account limits and no unrelated secrets. Never share runs/ or credentials. Use the offline commands first. The stock and mixed runs launch up to ten issue attempts each. Model requests inside a coding turn can vary. Only the mixed run may open a sandbox pair, one per provider, configured for ten minutes each. Inspect both providers independently if creation or cleanup is ambiguous.

After the [local setup](README.md), use Codex CLI 0.172.0 with a ChatGPT login and access to gpt-6.2-sol. Keep the provider variables unset for the control.

```sh
codex login status
export SF_ALLOW_SOL=yes
python3.14 run.py stock runs/stock-live --live
```

The guest uses an isolated Codex exec with a text only transport. The host uses the pinned Fabric example's subscription relay. No login file is sent to the guest. The comparison does not hold transport or tool access constant. It cannot support a speedup claim.

```sh
git clone https://github.com/EfeDurmaz16/fabric "$deps/fabric"
git -C "$deps/fabric" checkout --detach 71076b377d7abc25160b9263ec5ae5f3854fd110
git clone https://github.com/NousResearch/hermes-agent "$deps/hermes"
git -C "$deps/hermes" checkout --detach db230aed6d41b1bd3e48133980a7b491474c0bee
(cd "$deps/hermes" && UV_PROJECT_ENVIRONMENT=.venv314 uv sync --frozen --python 3.14 --no-dev)
export PY="$deps/hermes/.venv314/bin/python"
export LANE="$deps/fabric/examples/hermes"
export CAPSULE_PI_DIR="$CAPSULE/node_modules/.pnpm"
export SYM_CODEX_GZ="$deps/codex.gz"
(cd "$deps" && archive=$(npm pack --silent --ignore-scripts @openai/codex@0.172.0-linux-x64) && tar -xOf "$archive" package/vendor/x86_64-unknown-linux-musl/bin/codex | gzip -n > "$SYM_CODEX_GZ")
```

Create an owner only 0600 file outside any repo with E2B_API_KEY and DAYTONA_API_KEY on separate lines as unquoted KEY=value entries. Set PI_PROVIDER_FILE to its absolute path. Check the provider credit balance before setting these switches.

```sh
export SYM_LIVE=yes PI_FREE_CONFIRMED=yes
python3.14 run.py loss runs/loss-live --live
```

The host validates the decompressed Linux binary SHA256 before opening E2B. E2B receives the two fixture files. A Capsule manifest covers the edit. The source sandbox is deleted after Fabric acknowledges the checkpoint. Only after the absence check does the bridge retire its proxy. Fabric resumes from the acknowledged checkpoint on a second proxy. Daytona checks the file digest and expected Python syntax. A missing checkpoint, different attempt ancestry, invalid patch or missing deletion proof fails the run. This test simulates loss by deliberate deletion. It does not establish detection of an unannounced partition.

## Paired executor loss on issue 2

Run both commands from the repository after local setup. Use new output directories. These commands require the pinned CLI, but make no external model or provider calls.

```sh
python3.14 paired.py stock runs/control-pair
python3.14 paired.py recover runs/recovery-pair
```

For live execution, first set the variables above, including CODEX_HOME pointing to a private ChatGPT login. This pair uses two E2B guests, one temporary E2B snapshot and one Daytona guest. Allow up to ten minutes per guest. The control makes one Sol request and the recovery arm makes two. Keep the host alive through cleanup.

```sh
export SF_IMAGE_PATH="$(mktemp -d)/snapshot"
(
  set -e
  trap 'if test -f "$SF_IMAGE_PATH"; then node cloud/cleanup.mjs; fi' EXIT
  python3.14 paired.py stock runs/control-cloud --live
  python3.14 paired.py recover runs/recovery-cloud --live
)
```

Inspect provider.log in each directory and control.json or treatment.json. Confirm deletion events and snapshot removal. If interrupted, retain the private ledger and run node cloud/cleanup.mjs with the same environment. Check the provider console if any cleanup is uncertain.

Both arms use the pinned Symphony orchestrator with an in-memory tracker and a controlled app server bridge. The source CLI returns a text edit, which the guest writes and checks without executing it. The control discards the disposable checkout after deletion and observes what Symphony supplies on retry. It stops before another model call. A persistent workspace could preserve the edit.

The recovery arm forces the cloud route for this fixture. Fabric restores repair.py. The host holds a sanitized, manifest-verified Codex transcript in memory. The replacement CLI resumes the same UUID. Its request must contain the previous user and assistant messages, and its answer must recover a random receipt absent from the second prompt. The command checks the restored edit independently. This does not cover arbitrary tools, host loss, or resuming an interrupted model response. Timing includes different runtime preparation across arms. Do not use this pair as a speed comparison.
