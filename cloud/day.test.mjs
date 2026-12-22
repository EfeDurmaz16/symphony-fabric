import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, chmod } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { captureDay, dayTemplate, removeDay } from "./day.mjs";

test("private snapshot, bounded capacity and confirmed cleanup", async (t) => {
  const dir = await mkdtemp(join(tmpdir(), "sf-day-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const path = join(dir, "ledger");
  class Missing extends Error {}
  const item = {
    id: "id",
    organizationId: "org",
    general: false,
    cpu: 1,
    mem: 1,
    disk: 3,
  };
  let removed = false;
  const service = {
    async get(name) {
      assert.equal(name, item.name);
      if (removed) throw new Missing();
      return item;
    },
    async delete(found) {
      assert.equal(found, item);
      removed = true;
    },
  };
  const sandbox = {
    async createSnapshot(name) {
      item.name = name;
    },
  };
  await captureDay(sandbox, service, path);
  await assert.rejects(captureDay(sandbox, service, path), { code: "EEXIST" });
  assert.equal(await dayTemplate(service, path), item.name);
  item.general = true;
  await assert.rejects(removeDay(service, path, Missing));
  assert.equal(removed, false);
  item.general = false;
  item.cpu = 2;
  await assert.rejects(dayTemplate(service, path));
  await chmod(path, 0o644);
  await assert.rejects(removeDay(service, path, Missing));
  await chmod(path, 0o600);
  await removeDay(service, path, Missing);
  await assert.rejects(readFile(path), { code: "ENOENT" });
});
