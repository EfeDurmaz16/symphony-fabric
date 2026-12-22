# Cross-provider resume, December 22, 2026

[Reproduction](../../LIVE.md#cumulative-recovery-experiment) and [measured offsets in milliseconds](metrics.json). One trial per configuration. A is an earlier run. All five used issue 2 and produced the same initial edit digest. The clock starts at the source provider's confirmed absence. The endpoint is the remote receipt and AST check. Host patch acceptance and guest disposal are later.

| Run | Restore gate | Verified | Checkpoint to verified | Target open to delete |
| --- | ---: | ---: | ---: | ---: |
| [A original](../paired/recover.jsonl) | 22.357 s | 26.268 s | 32.588 s | 13.038 s |
| [B explicit stop](b/recover.jsonl) | 35.032 s | 39.674 s | 45.745 s | 38.993 s |
| [C target snapshot](c/recover.jsonl) | failed | failed | incomplete | 1.856 s |
| [D concurrent provisioning](d/recover.jsonl) | 5.365 s | 9.653 s | 15.076 s | 8.567 s |
| [E standby and prefetch](e/recover.jsonl) | 0.505 s | 4.788 s | 7.195 s | 18.937 s |

B built the reusable target snapshot before loading any task data. Subtracting the measured 24.546 s setup interval gives 15.128 s. That is an adjustment, not a separate observation. Its target request started 506 ms after confirmed loss. D started it after 1 ms.

C stopped after Daytona opened and before runtime readiness. Both guests were deleted. The original bridge discarded the specific guest error. We added separate checks for both binary copies and isolated version stdout. D and E verified both copies and used no cold fallback. The exact C failure is unresolved. No isolated speedup can be attributed to the snapshot or concurrency alone.

E opened Daytona during the first turn. The target was ready 8.589 s before loss and both files staged 1.949 s before loss. The restore gate includes waiting for the new authority grant and comparing the restored file with the preloaded copy. E adds 10.370 s of target lifetime over D. Provider lifetime is a proxy for capacity, not a bill. The E source delete request to verification took 5.369 s.

The four new trials used four E2B guests, four Daytona guests, two temporary snapshots and seven Sol calls. All guest deletions returned independent 404s and both snapshot deletions were confirmed. Local B through E passed with scripted responses. The pinned daemon's two verified_provider_stop tests covered heartbeat fencing and late output after restart. No live stale write was injected. The isolated coordinator restarts under supervisor control. Earlier local attempts to use managed continue failed to reliably create a successor, so they are excluded from the live design.
