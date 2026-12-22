import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";

export async function paired({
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
}) {
  const arm = process.env.SF_SESSION;
  assert(["stock", "recover"].includes(arm));
  const live = Boolean(archive);
  const path = process.env.SF_IMAGE_PATH;
  const image = live ? await import("./image.mjs") : null;
  const template =
    live && arm === "recover"
      ? (await readFile(path, "utf8")).trim()
      : undefined;
  if (live && arm === "recover") assert(template && template !== "base");
  async function setup(box) {
    if (!live) return;
    if (template) await image.verifyImage(box);
    else {
      await image.prepare(box, archive);
      log({ binaryReady: true });
      const id = await box.createSnapshot();
      try {
        await writeFile(path, id, { flag: "wx", mode: 0o600 });
      } catch (error) {
        await (await import("./provider.mjs")).cleanupImage(id);
        throw error;
      }
    }
    log({ imageReady: true, fromSnapshot: Boolean(template) });
  }
  let original, reply, sid, session;
  async function turn(box, phase) {
    await box.upload(
      "hf-session.py",
      await readFile(new URL("./session.py", import.meta.url)),
    );
    const bin = live ? '"$PWD/codex"' : '"$(command -v codex)"';
    let ended = false;
    const proc = box
      .run(
        "python3 hf-session.py " +
          bin +
          " " +
          phase +
          " >output 2>errors && cp verified hf-id && echo done",
      )
      .catch(() => "failed")
      .finally(() => {
        ended = true;
      });
    try {
      for (let i = 0; i < 50 && !ended; i++) {
        check();
        if (
          (await box.run(
            "if test -f request; then cp request hf-request && echo ok; fi",
          )) === "ok"
        ) {
          const raw = await box.download("hf-request");
          assert(raw.length < 65536);
          const { messages } = JSON.parse(raw);
          if (phase === "a") {
            original = messages[0].content;
            assert.match(original, /^Receipt: [0-9a-f]{16}\n/);
            assert.equal(
              original.slice(26),
              "Return only the complete corrected Python source, without fences or explanation. Do not use tools.\n" +
                spec +
                "\n" +
                source,
            );
            assert.deepEqual(messages, [{ role: "user", content: original }]);
          } else {
            assert.deepEqual(messages, [
              { role: "user", content: original },
              { role: "assistant", content: reply },
              {
                role: "user",
                content:
                  "Return only the original receipt (16 lowercase hex digits). Do not use tools.",
              },
            ]);
          }
          const text = relay(
            messages,
            phase === "a" ? answer : original.slice(9, 25),
          );
          if (phase === "a") reply = text;
          await box.upload("hf-reply", Buffer.from(text));
          await box.run("mv hf-reply reply");
          break;
        }
        await sleep(200);
      }
      assert.equal(await proc, "done");
    } finally {
      await proc;
    }
    const verified = JSON.parse(await box.download("hf-id"));
    assert.equal(verified.phase, phase);
    if (phase === "a") sid = verified.id;
    else assert.equal(verified.id, sid);
    log({ phase, sessionHash: sha(sid), historyVerified: phase === "b" });
  }
  const manifest = await sandbox(
    "e2b",
    async (box) => {
      await box.upload("hf-source", input);
      await box.run("cp hf-source repair.py");
      await turn(box, "a");
      await box.run("cp repair.py hf-edit && cp session.json hf-session.json");
      const data = await verify(box);
      session = await box.download("hf-session.json");
      assert(session.length < 65536 && JSON.parse(session).id === sid);
      const m = core.createArtifactManifest(
        [
          ["repair.py", data],
          ["session.json", session],
        ].map(([name, b]) => ({
          name,
          path: name,
          sizeBytes: b.length,
          sha256: sha(b),
          contentType: "application/octet-stream",
        })),
      );
      assert(core.verifyArtifactManifest(m).valid);
      log({ checkpoint: m.digest.value, edit: sha(data) });
      await publish("a.out", data);
      await wait("inject");
      return m;
    },
    template,
    setup,
  );
  const lost = now();
  await publish("lost", "ok");
  if (arm === "stock") return;
  const restored = await wait("b.in");
  assert(core.verifyArtifactManifest(manifest).valid);
  const result = await sandbox(
    "daytona",
    async (box) => {
      for (const [name, file, b] of [
        ["repair.py", "hf-edit", restored],
        ["session.json", "hf-session.json", session],
      ]) {
        assert.equal(
          manifest.entries.find((e) => e.name === name).sha256,
          sha(b),
        );
        await box.upload(file, b);
        assert.equal(
          await box.run(
            "cp " +
              file +
              " " +
              name +
              " && sha256sum " +
              name +
              " | cut -d' ' -f1",
          ),
          sha(b),
        );
      }
      log({ restoreMs: now() - lost });

      await turn(box, "b");
      const out = await verify(box);
      assert(out.equals(restored));
      log({ syntaxVerified: true, verifiedMs: now() - lost });
      return out;
    },
    undefined,
    async (box) => {
      if (live) await image.prepare(box, archive);
      log({ runtimeReadyMs: now() - lost });
    },
  );
  await publish("b.out", result);
}
