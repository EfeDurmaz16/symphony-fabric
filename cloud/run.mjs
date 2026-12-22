// Private file rendezvous with the two local Fabric proxies.
import { gunzipSync } from "node:zlib";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import {
  mkdtemp,
  readFile,
  writeFile,
  rename,
  lstat,
  rm,
} from "node:fs/promises";
import { join, isAbsolute } from "node:path";
import { fileURLToPath } from "node:url";
import { execFile, spawnSync } from "node:child_process";
import { promisify } from "node:util";
import { setTimeout as sleep } from "node:timers/promises";
import { open } from "./provider.mjs";

const env = process.env,
  root = process.argv[2],
  live = env.SYM_LIVE === "yes";
assert(isAbsolute(root));
const stat = await lstat(root);
assert(
  stat.isDirectory() && stat.uid === process.getuid() && !(stat.mode & 0o077),
);
const core = await import(env.CAPSULE_CORE);
const t = performance.now();
const now = () => Math.round(performance.now() - t);
const log = (event) =>
  console.log(JSON.stringify({ ...event, live, ms: now() }));
const sha = (b) => createHash("sha256").update(b).digest("hex");
const check = () => {
  if (existsSync(join(root, "abort")) || now() > 480000) throw Error("Stopped");
};
async function wait(name) {
  while (!existsSync(join(root, name))) {
    check();
    await sleep(100);
  }
  check();
  return readFile(join(root, name));
}
async function publish(name, data) {
  check();
  await writeFile(join(root, name + ".tmp"), data, { flag: "wx", mode: 0o600 });
  await rename(join(root, name + ".tmp"), join(root, name));
}
async function local() {
  const cwd = await mkdtemp("/tmp/sf-box-");
  return {
    upload: (name, data) => writeFile(join(cwd, name), data),
    download: (name) => readFile(join(cwd, name)),
    run: async (script) =>
      (
        await promisify(execFile)("/bin/sh", ["-ec", script], {
          cwd,
          timeout: 65000,
        })
      ).stdout.trim(),
    destroy: () => rm(cwd, { recursive: true }),
  };
}
const idx = (await wait("index"))
  .toString()
  .trim()
  .match(/(?:^|[-_])0*(10|[1-9])$/)?.[1];
assert(idx);
const task = await wait("TASK.md"),
  input = await wait("a.in");
const checker = await readFile(new URL("../bench/tasks.py", import.meta.url));
const fixture = spawnSync("python3", [
  "-I",
  "-c",
  "import sys,json,runpy; c=runpy.run_path(sys.argv[1])['CASES'][int(sys.argv[2])-1]; print(json.dumps([c.task(),c.source(),c.source(True)]))",
  fileURLToPath(new URL("../bench/tasks.py", import.meta.url)),
  idx,
]);
assert.equal(fixture.status, 0);
const [spec, source, answer] = JSON.parse(fixture.stdout);
assert(task.equals(Buffer.from(spec)) && input.equals(Buffer.from(source)));
const archive = live ? await readFile(env.SYM_CODEX_GZ) : null;
if (live) {
  assert.equal(
    sha(gunzipSync(archive, { maxOutputLength: 512 * 1024 * 1024 })),
    "ad83b94c093f0cdd8176a6bc8005a461bdf23a759863e157d40f562b8a9d664d",
  );
  assert(
    isAbsolute(env.PY) &&
      isAbsolute(env.LANE) &&
      existsSync(join(env.LANE, "relay.py")),
  );
}
async function sandbox(name, fn, image, setup) {
  check();
  log({ name, opening: true });
  const box = live ? await open(name, 10, image) : await local();
  try {
    log({ name, opened: true });
    if (setup) await setup(box);
    await box.upload("hf-task", task);
    await box.upload("hf-check.py", checker);
    await box.run("cp hf-task TASK.md && python3 --version");
    return await fn(box);
  } finally {
    await box.destroy();
    log({ name, deleted: true, verified404: live });
  }
}
async function verify(box) {
  assert.equal(
    await box.run("python3 hf-check.py check " + idx + " . && echo passed"),
    "passed",
  );
  const out = await box.download("hf-edit");
  assert(out.length > 0 && out.length <= 8192);
  return out;
}
function relay(messages, fallback) {
  check();
  if (!live) return fallback ?? answer;
  const content =
    "Return only the complete corrected Python source, without fences or explanation. Do not use tools.\n" +
    spec +
    "\n" +
    source;
  const reply = spawnSync(env.PY, [join(env.LANE, "relay.py")], {
    timeout: 30000,
    input: JSON.stringify({
      model: "gpt-6.2-sol",
      messages: messages ?? [{ role: "user", content }],
    }),
  });
  assert.equal(reply.status, 0, "Sol relay failed");
  const { text, input_tokens, output_tokens } = JSON.parse(reply.stdout);
  assert(typeof text === "string" && Buffer.byteLength(text) <= 8192);
  log({ input_tokens, output_tokens });
  return text;
}
if (env.SF_SESSION) {
  const { paired } = await import("./paired.mjs");
  await paired({
    sandbox,
    relay,
    verify,
    publish,
    wait,
    check,
    now,
    log,
    sha,
    core,
    input,
    answer,
    archive,
    spec,
    source,
  });
} else {
  const edit = await sandbox("e2b", async (box) => {
    if (live) {
      const size = 8 * 1024 * 1024;
      for (let i = 0; i < archive.length; i += size) {
        check();
        await box.upload(
          "hf-part" + String(i / size).padStart(3, "0"),
          archive.subarray(i, i + size),
        );
      }
      assert.equal(
        await box.run(
          "cat hf-part* | gzip -dc > codex && chmod 700 codex && sha256sum codex | cut -d' ' -f1",
        ),
        "ad83b94c093f0cdd8176a6bc8005a461bdf23a759863e157d40f562b8a9d664d",
      );
    }
    await box.upload(
      "hf-guest.py",
      await readFile(new URL("./guest.py", import.meta.url)),
    );
    await box.upload("hf-source", input);
    const bin = live ? "./codex" : "$(command -v codex)";
    assert.equal(
      await box.run("cp hf-source repair.py && " + bin + " --version"),
      "codex-cli 0.172.0",
    );
    let ended = false;
    const proc = box
      .run(
        "python3 hf-guest.py " +
          bin +
          " >output 2>errors && cp repair.py hf-edit && echo done",
      )
      .catch(() => "failed")
      .finally(() => {
        ended = true;
      });
    for (let n = 0; n < 35; n++) {
      check();
      if (ended) break;
      if ((await box.run("if test -f request; then echo ok; fi")) === "ok") {
        await box.upload("hf-reply", Buffer.from(relay()));
        await box.run("mv hf-reply reply");
        break;
      }
      await sleep(250);
    }
    assert.equal(await proc, "done");
    const data = await box.download("hf-edit");
    assert(data.length && data.length <= 8192 && !data.equals(input));
    const manifest = core.createArtifactManifest([
      {
        name: "repair.py",
        path: "repair.py",
        sizeBytes: data.length,
        sha256: sha(data),
        contentType: "application/octet-stream",
      },
    ]);
    assert(core.verifyArtifactManifest(manifest).valid);
    log({ checkpoint: manifest.digest.value });
    await publish("a.out", data);
    await wait("inject");
    return manifest;
  });
  const lost = now();
  await publish("lost", "ok");
  const restored = await wait("b.in");
  assert(
    core.verifyArtifactManifest(edit).valid &&
      sha(restored) === edit.entries[0].sha256,
  );
  const result = await sandbox("daytona", async (box) => {
    await box.upload("hf-edit", restored);
    await box.run("cp hf-edit repair.py");
    assert.equal(
      await box.run("sha256sum repair.py | cut -d' ' -f1"),
      sha(restored),
    );
    log({ restoreMs: now() - lost });
    const out = await verify(box);
    assert(out.equals(restored));
    log({ syntaxVerified: true });
    return out;
  });
  await publish("b.out", result);
}
