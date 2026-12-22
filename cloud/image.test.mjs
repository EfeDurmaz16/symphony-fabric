import assert from "node:assert/strict";
import { test } from "node:test";
import { gzipSync } from "node:zlib";
import {
  createSnapshot,
  deleteSnapshot,
  prepare,
  verifyImage,
} from "./image.mjs";

test("reject unpinned binary before contacting sandbox", async () => {
  await assert.rejects(prepare({}, gzipSync("wrong")), assert.AssertionError);
});

test("never execute a mismatched binary", async () => {
  let calls = 0;
  await assert.rejects(
    verifyImage({
      run: async () => {
        calls++;
        return "bad";
      },
    }),
    /digest mismatch/,
  );
  assert.equal(calls, 1);
});

test("use provider snapshot ID and confirm deletion", async () => {
  const id = await createSnapshot({
    createSnapshot: async () => ({ snapshotId: "team/codex:latest" }),
  });
  let calls = 0;
  await deleteSnapshot(
    {
      async deleteSnapshot(value, options) {
        assert.equal(value, "team/codex:latest");
        assert.equal(options.apiKey, "fixture");
        return ++calls === 1;
      },
    },
    "fixture",
    id,
  );
  assert.equal(calls, 2);
});

test("redact provider errors and reject uncertain deletion", async () => {
  for (const deleteSnapshot of [
    async () => true,
    async () => false,
    async () => {
      throw Error("sensitive");
    },
  ]) {
    await assert.rejects(remove({ deleteSnapshot }), {
      message: "E2B snapshot deletion unconfirmed",
    });
  }
  function remove(api) {
    return deleteSnapshot(api, "fixture", "image:latest");
  }
});

import { authorizeImage } from "./provider.mjs";
import { mkdtemp, chmod, writeFile, unlink, rmdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("only accept the exact ID in a private image handoff", async () => {
  const dir = await mkdtemp(join(tmpdir(), "sf-image-"));
  const path = join(dir, "image");
  const old = process.env.SF_IMAGE_PATH;
  try {
    await writeFile(path, "team/codex:latest", { mode: 0o600, flag: "wx" });
    process.env.SF_IMAGE_PATH = path;
    await authorizeImage("team/codex:latest");
    await assert.rejects(authorizeImage("other"));
    await chmod(path, 0o644);
    await assert.rejects(authorizeImage("team/codex:latest"));
  } finally {
    if (old === undefined) delete process.env.SF_IMAGE_PATH;
    else process.env.SF_IMAGE_PATH = old;
    await unlink(path);
    await rmdir(dir);
  }
});

import { readyDay } from "./image.mjs";

test("reject a corrupt snapshot without running Codex", async () => {
  let calls = 0;
  const box = {run: async () => {calls++; return "bad\nmissing";}};
  await assert.rejects(readyDay(box, () => {}, Buffer.alloc(0)));
  assert.equal(calls, 1);
});
