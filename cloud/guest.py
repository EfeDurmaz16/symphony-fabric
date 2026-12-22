"""Single text-only Codex exec. No credentials or tools on this transport."""

import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

model = "gpt-6.2-sol"
task = Path("TASK.md").read_text()
source = Path("repair.py").read_text()
prompt = (
    "Return only the complete corrected Python source, without fences or "
    "explanation. Do not use tools.\n" + task + "\n" + source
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
        Path("request").write_text("ready")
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


Path(".codex").mkdir()
with http.server.HTTPServer(("127.0.0.1", 0), Bridge) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    subprocess.run(
        [
            sys.argv[1],
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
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
if text.startswith("```") and text.endswith("```"):
    text = text.split("\n", 1)[1][:-3].strip()
Path("repair.py").write_text(text + "\n")
