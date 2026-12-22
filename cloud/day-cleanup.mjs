import { cleanupDay } from "./provider.mjs";
try {
  await cleanupDay();
  console.log("Daytona snapshot deletion confirmed");
} catch {
  console.error(
    "Daytona snapshot cleanup unconfirmed. Inspect the private ledger.",
  );
  process.exitCode = 1;
}
