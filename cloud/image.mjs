// Prepare only a fresh provider sandbox before copying any job or relay data.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { gunzipSync } from "node:zlib";

const digest =
  "ad83b94c093f0cdd8176a6bc8005a461bdf23a759863e157d40f562b8a9d664d";
const pristine =
  'for f in hf-* TASK.md repair.py output errors .codex "$HOME/.codex/auth.json"; do test ! -e "$f" && test ! -L "$f" || exit 1; done';

export async function prepare(box, archive) {
  const bytes = Buffer.from(archive);
  const binary = gunzipSync(bytes, { maxOutputLength: 512 * 1024 * 1024 });
  assert.equal(createHash("sha256").update(binary).digest("hex"), digest);
  await box.run(pristine + "\ntest ! -e codex && test ! -L codex");
  const size = 8 * 1024 * 1024;
  const parts = [];
  for (let offset = 0; offset < bytes.length; offset += size) {
    const part = "hf-part" + String(parts.length).padStart(3, "0");
    await box.upload(part, bytes.subarray(offset, offset + size));
    parts.push(part);
  }
  const files = parts.join(" ");
  await box.run(
    "set -C; umask 077; cat " +
      files +
      " | gzip -dc > codex && chmod 700 codex && rm -- " +
      files,
  );
  return verifyImage(box);
}

export async function verifyImage(box) {
  const actual = await box.run(
    pristine +
      '\ntest ! -L codex && test -x codex && sha256sum codex | cut -d" " -f1',
  );
  assert.ok(actual === digest, "Codex image digest mismatch");
  assert.ok(
    (await box.run("./codex --version")) === "codex-cli 0.172.0",
    "Unexpected Codex version",
  );
  return digest;
}

export async function createSnapshot(box) {
  const { snapshotId } = await box.createSnapshot();
  assert.ok(typeof snapshotId === "string" && snapshotId.length > 0);
  return snapshotId;
}

export async function deleteSnapshot(Sandbox, key, id) {
  try {
    assert.ok(typeof id === "string" && id.length > 0 && id !== "base");
    assert.equal(await Sandbox.deleteSnapshot(id, { apiKey: key }), true);
    assert.equal(await Sandbox.deleteSnapshot(id, { apiKey: key }), false);
  } catch {
    throw Error("E2B snapshot deletion unconfirmed");
  }
}
