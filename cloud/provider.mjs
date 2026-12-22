// Adapted from Fabric 71076b3 examples/hermes/cloud.mjs (MIT).
// Opt in separately. Only this host module can read sandbox credentials.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { constants, existsSync } from "node:fs";
import { open as openFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";

import { createSnapshot, deleteSnapshot, verifyImage } from "./image.mjs";

import { captureDay, dayTemplate, removeDay } from "./day.mjs";
const images = new Set();

export async function authorizeImage(id) {
  assert.ok(
    typeof id === "string" &&
      /^[a-zA-Z0-9_.:/-]{1,256}$/.test(id) &&
      id !== "base",
  );
  if (images.has(id)) return;
  const fd = await openFile(
    process.env.SF_IMAGE_PATH,
    constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
  );
  try {
    const stat = await fd.stat();
    assert.ok(
      stat.isFile() &&
        stat.uid === process.getuid() &&
        stat.nlink === 1 &&
        (stat.mode & 0o777) === 0o600 &&
        stat.size <= 256,
    );
    assert.ok((await fd.readFile("utf8")) === id);
  } finally {
    await fd.close();
  }
}

export async function cleanupImage(id) {
  await authorizeImage(id);
  const [key] = await keys();
  const sdk = createRequire(join(process.env.CAPSULE_PI_DIR, "package.json"));
  const { Sandbox } = await import(pathToFileURL(sdk.resolve("e2b")));
  await deleteSnapshot(Sandbox, key, id);
  images.delete(id);
}

async function keys() {
  assert.equal(
    process.env.PI_FREE_CONFIRMED,
    "yes",
    "Check both accounts and confirm the budget first",
  );
  assert.ok(!existsSync(".env") && !existsSync(".env.local"));
  assert.ok(
    !Object.keys(process.env).some((k) =>
      /^(E2B_|DAYTONA_|NODE_DEBUG|OTEL_)/.test(k),
    ),
  );
  const fd = await openFile(
    process.env.PI_PROVIDER_FILE,
    constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
  );
  try {
    const stat = await fd.stat();
    assert.ok(
      stat.isFile() &&
        stat.uid === process.getuid() &&
        stat.nlink === 1 &&
        (stat.mode & 0o777) === 0o600 &&
        stat.size <= 16384,
    );
    const lines = (await fd.readFile("utf8")).split(/\r?\n/);
    return ["E2B_API_KEY", "DAYTONA_API_KEY"].map((name) => {
      const entries = lines.filter((line) => line.startsWith(name + "="));
      assert.equal(entries.length, 1);
      const key = entries[0].slice(name.length + 1).trim();
      assert.ok(/^[a-zA-Z0-9_.=+\/-]{1,1024}$/.test(key));
      return key;
    });
  } finally {
    await fd.close();
  }
}

// Both positive identification and independent absence checks use fixed origins.
async function verify(e2b, id, key, deleted) {
  assert.match(id, /^[a-z0-9-]{1,128}$/);
  const url =
    (e2b
      ? "https://api.e2b.app/sandboxes/"
      : "https://app.daytona.io/api/sandbox/") + id;
  for (let n = 0; n < 10; n++) {
    const response = await fetch(url, {
      redirect: "error",
      signal: AbortSignal.timeout(8000),
      headers: e2b ? { "X-API-Key": key } : { Authorization: "Bearer " + key },
    });
    if (deleted && response.status === 404) return;
    assert.equal(response.status, 200);
    const data = await response.json();
    assert.equal(e2b ? data.sandboxID : data.id, id);
    if (!deleted) return;
    await delay(500);
  }
  throw Error("Sandbox absence unconfirmed");
}

export async function open(phase, minutes = 5, template = "base") {
  if (template !== "base") {
    assert.equal(phase, "e2b");
    await authorizeImage(template);
  }
  assert.ok(["e2b", "daytona"].includes(phase) && [5, 10].includes(minutes));
  const [source, target] = await keys();
  const e2b = phase === "e2b",
    name = e2b ? "E2B" : "Daytona";
  const key = e2b ? source : target;
  const owner = randomUUID();
  const sdk = createRequire(join(process.env.CAPSULE_PI_DIR, "package.json"));
  let box, id, api, day;
  try {
    if (e2b) {
      const { Sandbox } = await import(pathToFileURL(sdk.resolve("e2b")));
      box = await Sandbox.create(template, {
        apiKey: key,
        timeoutMs: minutes * 60000,
        secure: true,
        allowInternetAccess: false,
        network: { allowPublicTraffic: false },
        lifecycle: { onTimeout: "kill" },
        metadata: { owner },
      });
      id = box.sandboxId;
    } else {
      const { Daytona, Image } = await import(
        pathToFileURL(sdk.resolve("@daytona/sdk"))
      );
      api = client(Daytona, key);
      if (["C", "D", "E"].includes(process.env.SF_STAGE)) {
        day = await dayTemplate(api.snapshot, process.env.SF_DAY_IMAGE);
      }
      const image = Image.base(
        "node@sha256:d3f9b422a9bdb6b3fd243ea1965f668f136163d2df6c37ae2821302825c94e41",
      ).dockerfileCommands(["USER node", "WORKDIR /tmp"]);
      box = await api.create(
        {
          name: "symphony-" + owner,
          labels: { owner },
          ...(day
            ? { snapshot: day }
            : { image, resources: { cpu: 1, memory: 1, disk: 3 } }),
          user: "node",
          networkBlockAll: true,
          public: false,
          autoStopInterval: 3,
          ttlMinutes: minutes,
          ephemeral: true,
        },
        { timeout: 90 },
      );
      id = box.id;
    }
  } catch {
    console.error(name, "unconfirmed owner", owner);
    throw Error(
      name +
        " create outcome unknown. Inspect owner " +
        owner +
        " before retrying.",
    );
  }
  async function destroy() {
    try {
      if (e2b) await box.kill();
      else await box.delete(30, true);
      await verify(e2b, id, key, true);
    } catch {
      console.error(name, "cleanup unconfirmed for owner", owner);
      throw Error(name + " cleanup unconfirmed. Check owner " + owner);
    }
  }
  try {
    await verify(e2b, id, key, false);
    if (e2b) {
      const info = await box.getInfo();
      assert.ok(
        info.sandboxId === id &&
          info.metadata.owner === owner &&
          info.allowInternetAccess === false &&
          info.network?.allowPublicTraffic === false &&
          !info.volumeMounts?.length &&
          info.cpuCount <= 2 &&
          info.memoryMB <= 2048,
      );
    } else {
      assert.ok(
        box.labels.owner === owner &&
          box.networkBlockAll === true &&
          box.public === false &&
          !box.volumes?.length &&
          !box.networkAllowList &&
          !box.domainAllowList &&
          !box.linkedSandboxId &&
          box.user === "node" &&
          box.cpu === 1 &&
          box.memory === 1 &&
          box.disk === 3 &&
          box.autoDeleteInterval === 0 &&
          Date.parse(box.autoDestroyAt) - Date.parse(box.createdAt) <=
            minutes * 60000 + 1000,
      );
    }
  } catch {
    await destroy();
    throw Error(name + " identity or isolation unconfirmed");
  }
  async function safe(action, fn) {
    try {
      return await fn();
    } catch (e) {
      const status = e?.status ?? e?.response?.status ?? e?.exitCode;
      throw Error(
        name +
          " " +
          action +
          " failed" +
          (Number.isInteger(status) ? " (" + status + ")" : ""),
      );
    }
  }
  let snapshotAllowed = e2b && template === "base";
  let dayAllowed = !e2b && !day && process.env.SF_STAGE === "B";
  const worker = {
    async createDaySnapshot() {
      assert(dayAllowed);
      dayAllowed = false;
      await verifyImage(worker);
      await worker.run(
        "test ! -e /home/node/.sf-codex && (ln codex /home/node/.sf-codex || cp codex /home/node/.sf-codex)",
      );
      await safe("private snapshot", () =>
        captureDay(box, api.snapshot, process.env.SF_DAY_IMAGE),
      );
    },
    destroy,
    async createSnapshot() {
      assert.ok(snapshotAllowed);
      snapshotAllowed = false;
      await verifyImage(worker);
      const image = await safe("snapshot", () => createSnapshot(box));
      images.add(image);
      return image;
    },
    upload: (name, data) =>
      safe("upload", async () => {
        assert.match(name, /^hf-[a-z0-9.]+$/);
        if (!/^hf-part[0-9]{3}$/.test(name)) {
          snapshotAllowed = false;
          dayAllowed = false;
        }
        if (e2b) return box.files.write("/tmp/" + name, data);
        await box.fs.uploadFile(data, "/tmp/" + name, 90);
      }),
    download: (name) =>
      safe("download", async () => {
        assert.match(name, /^hf-[a-z0-9.]+$/);
        return Buffer.from(
          e2b
            ? await box.files.read("/tmp/" + name, { format: "bytes" })
            : await box.fs.downloadFile("/tmp/" + name),
        );
      }),
    run: (task) =>
      safe("execute", async () => {
        const script = "cd /tmp || exit 1\n" + task + "\n";
        const command =
          "printf %s " +
          Buffer.from(script).toString("base64") +
          " | base64 -d | /bin/sh";
        if (e2b) {
          const result = await box.commands.run(command, { timeoutMs: 45000 });
          assert.equal(result.exitCode, 0);
          return result.stdout.trim();
        }
        const result = await box.process.executeCommand(
          command,
          "/tmp",
          {},
          45,
        );
        assert.equal(result.exitCode, 0);
        return result.result.trim();
      }),
  };
  return worker;
}

function client(Daytona, key) {
  return new Daytona({
    apiKey: key,
    apiUrl: "https://app.daytona.io/api",
    target: "eu",
    requestTimeoutMs: 30000,
    useDeprecatedPolling: true,
    otelEnabled: false,
  });
}
export async function cleanupDay() {
  const [, key] = await keys();
  const sdk = createRequire(join(process.env.CAPSULE_PI_DIR, "package.json"));
  const { Daytona, DaytonaNotFoundError } = await import(
    pathToFileURL(sdk.resolve("@daytona/sdk"))
  );
  await removeDay(
    client(Daytona, key).snapshot,
    process.env.SF_DAY_IMAGE,
    DaytonaNotFoundError,
  );
}
