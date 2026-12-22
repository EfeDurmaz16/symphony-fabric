import assert from "node:assert/strict";
import { constants } from "node:fs";
import { open, unlink, writeFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { setTimeout as wait } from "node:timers/promises";

async function ledger(path) {
  const fd = await open(
    path,
    constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
  );
  try {
    const stat = await fd.stat();
    assert(
      stat.isFile() &&
        stat.uid === process.getuid() &&
        stat.nlink === 1 &&
        (stat.mode & 0o777) === 0o600 &&
        stat.size < 512,
    );
    const name = await fd.readFile("utf8");
    assert.match(name, /^sf-codex-[a-f0-9-]{36}$/);
    return name;
  } finally {
    await fd.close();
  }
}

async function lookup(service, path) {
  const name = await ledger(path);
  const item = await service.get(name);
  assert(
    item.name === name &&
      item.general === false &&
      item.organizationId &&
      item.id,
  );
  return item;
}

export async function dayTemplate(service, path) {
  const item = await lookup(service, path);
  assert(item.cpu === 1 && item.mem === 1 && item.disk === 3);
  return item.name;
}

export async function captureDay(box, service, path) {
  const name = "sf-codex-" + randomUUID();
  await writeFile(path, name, { mode: 0o600, flag: "wx" });
  await box.createSnapshot(name, 120);
  assert.equal(await dayTemplate(service, path), name);
}

export async function removeDay(service, path, NotFound) {
  const item = await lookup(service, path);
  await service.delete(item);
  for (let n = 0; n < 30; n++) {
    try {
      await service.get(item.name);
    } catch (error) {
      if (!(error instanceof NotFound)) throw error;
      await unlink(path);
      return;
    }
    await wait(1000);
  }
  throw Error("Snapshot still visible");
}
