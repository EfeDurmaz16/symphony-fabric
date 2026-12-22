// Remove just the temporary snapshot recorded by this experiment.
import { readFile, unlink } from "node:fs/promises";
import { cleanupImage } from "./provider.mjs";

const path = process.env.SF_IMAGE_PATH;
const id = await readFile(path, "utf8");
await cleanupImage(id);
await unlink(path);
console.log("Snapshot deletion confirmed");
