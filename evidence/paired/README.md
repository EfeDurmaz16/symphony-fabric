# One live pair, 22 December 2026

[Reproduce](../../LIVE.md#paired-executor-loss-on-issue-2). Same fixture, same model, same CLI, identical edit SHA256. The disposable workspace is lost after the first completed edit. These are observations from one trial per arm.

* [Control](control.json) observed a fresh thread request after 10.163 s. No prior edit survived the clean checkout. We stopped before a second model request.
* [Recovery](recover.jsonl) preserved the session hash and verified the receipt and edit on Daytona. The [Fabric trace](fabric.jsonl) confirms a superseded source and a successor using its acknowledged checkpoint. The [final patch](treatment.json) passed host validation.
* [Cold E2B](stock.jsonl) reached binary verification at 49.559 s and finished creating the snapshot at 52.595 s. The second E2B reached verification at 11.458 s using that snapshot. Times start at bridge initialization and include the wait for input.
* Two E2B deletions and one Daytona deletion returned independent 404 checks. The snapshot deletion succeeded and the subsequent SDK deletion reported absence. Three subscription relay calls were used.

| From confirmed E2B absence | Elapsed | Increment |
| --- | ---: | ---: |
| Fabric recovery and Daytona provisioning complete | 14.621 s | 14.621 s |
| Cold Daytona CLI ready | 21.874 s | 7.253 s |
| File and transcript verified | 22.357 s | 0.483 s |
| Same session and edit checked | 26.268 s | 3.911 s |

Control stops at retry observation. Recovery includes a second real turn. These endpoints cannot establish a speedup. The host remained alive. Only user and assistant text plus selected session metadata crossed providers.
