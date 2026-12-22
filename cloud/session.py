"""Single text-only Codex exec. No credentials or tools on this transport."""

import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

model = "gpt-6.2-sol"
task = Path("TASK.md").read_text()
source = Path("repair.py").read_text()
base = (
    "Return only the complete corrected Python source, without fences or "
    "explanation. Do not use tools.\n" + task + "\n" + source
)


phase = sys.argv[2]
if phase not in ("a", "b") or not __debug__:
    raise ValueError("Invalid mode")
home = Path(".codex")
home.mkdir(mode=0o700)


def export_rows(rows):
    meta = rows[0]["payload"]
    assert rows[0]["type"] == "session_meta"
    assert meta["cli_version"] == "0.172.0" and meta["model_provider"] == "localbridge"
    sid = str(uuid.UUID(meta["id"]))
    assert sid == meta["session_id"]
    allowed = (
        "account_scoped",
        "session_id",
        "id",
        "timestamp",
        "originator",
        "cli_version",
        "source",
        "thread_source",
        "model_provider",
    )
    out = [
        {
            "timestamp": rows[0]["timestamp"],
            "type": "session_meta",
            "payload": {k: meta[k] for k in allowed},
        }
    ]
    for row in rows[1:]:
        item = row["payload"]
        if (
            row["type"] != "response_item"
            or item.get("role") not in ("user", "assistant")
            or item.get("type") != "message"
        ):
            continue
        text = item["content"][-1]["text"]
        if item["role"] == "user" and not text.startswith("Receipt: "):
            continue
        out.append(
            {
                "timestamp": row["timestamp"],
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": item["role"],
                    "content": [
                        {
                            "type": "input_text"
                            if item["role"] == "user"
                            else "output_text",
                            "text": text,
                        }
                    ],
                },
            }
        )
    assert [r["payload"]["role"] for r in out[1:]] == ["user", "assistant"]
    return {"id": sid, "rollout": out}


def content(item):
    return item["content"][-1]["text"]


if phase == "a":
    nonce = secrets.token_hex(8)
    prompt = "Receipt: " + nonce + "\n" + base
else:
    saved = json.loads(Path("session.json").read_text())
    rows = saved["rollout"]
    assert saved == export_rows(rows)
    nonce = content(rows[1]["payload"]).splitlines()[0].split()[1]
    assert len(nonce) == 16 and all(c in "0123456789abcdef" for c in nonce)
    stamp = rows[0]["payload"]["timestamp"]
    import datetime

    dt = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    path = (
        home
        / "sessions"
        / dt.strftime("%Y/%m/%d")
        / ("rollout-" + dt.strftime("%Y-%m-%dT%H-%M-%S") + "-" + saved["id"] + ".jsonl")
    )
    path.parent.mkdir(parents=True)
    rows[0]["payload"]["cwd"] = os.getcwd()
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    prompt = (
        "Return only the original receipt (16 lowercase hex digits). Do not use tools."
    )


class Bridge(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        if (
            self.path != "/v1/responses"
            or not 0 < size <= 1048576
            or Path("request").exists()
        ):
            self.send_error(400)
            return
        body = json.loads(self.rfile.read(size))
        if body["model"] != model or prompt not in str(
            body["input"][-1]["content"][-1]["text"]
        ):
            self.send_error(400)
            return
        messages = [
            {"role": item["role"], "content": content(item)}
            for item in body["input"]
            if item.get("type") == "message"
            and item.get("role") in ("user", "assistant")
            and (
                item["role"] == "assistant"
                or content(item).startswith("Receipt: ")
                or content(item) == prompt
            )
        ]
        expected = [{"role": "user", "content": prompt}]
        if phase == "b":
            expected = [
                {"role": r["payload"]["role"], "content": content(r["payload"])}
                for r in rows[1:]
            ] + expected
        if messages != expected:
            self.send_error(400)
            return
        Path("pending").write_text(json.dumps({"messages": messages}))
        Path("pending").rename("request")
        for _ in range(400):
            if Path("reply").exists():
                break
            time.sleep(0.1)
        text = Path("reply").read_text()
        item = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}],
        }
        events = [
            {
                "type": "response.created",
                "response": {"id": "resp_1", "status": "in_progress"},
            },
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "content": [], "status": "in_progress"},
            },
            {
                "type": "response.output_text.delta",
                "output_index": 0,
                "content_index": 0,
                "item_id": "msg_1",
                "delta": text,
            },
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {
                "type": "response.completed",
                "response": {"id": "resp_1", "status": "completed", "output": [item]},
            },
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in events:
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())


with http.server.HTTPServer(("127.0.0.1", 0), Bridge) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    subprocess.run(
        [
            sys.argv[1],
            "exec",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--ignore-rules",
            "-s",
            "read-only",
            "-m",
            model,
            "-c",
            'model_provider="localbridge"',
            "-c",
            'model_providers.localbridge={name="Local",base_url="'
            + url
            + '",wire_api="responses",request_max_retries=0,stream_max_retries=0}',
            "-o",
            "result",
            *(["resume", saved["id"]] if phase == "b" else []),
            prompt,
        ],
        check=True,
        stdin=subprocess.DEVNULL,
        timeout=55,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": os.getcwd(),
            "CODEX_HOME": os.getcwd() + "/.codex",
        },
    )
    server.shutdown()
text = Path("result").read_text().strip()
(log,) = home.glob("sessions/**/*.jsonl")
records = [json.loads(line) for line in log.read_text().splitlines()]
sid = records[0]["payload"]["id"]
assert records[-1]["payload"]["type"] == "task_complete"
if phase == "a":
    saved = export_rows(records)
    assert (
        content(saved["rollout"][1]["payload"]) == prompt
        and content(saved["rollout"][2]["payload"]).strip() == text
    )
    Path("session.json").write_text(json.dumps(saved))
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[1][:-3].strip()
    Path("repair.py").write_text(text + "\n")
else:
    assert text == nonce and sid == saved["id"]
Path("verified").write_text(json.dumps({"phase": phase, "id": sid}))
