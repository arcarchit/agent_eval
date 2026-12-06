"""Offline fake model: an OpenAI-compatible server that answers every request with a canned reply.

Use it to demo or debug the platform with no network, no API key and no cost. It is NOT a model: every answer
is the same, so pass rates are meaningless. It exercises the whole pipeline: runner, harness, trace, grader, UI.

    python3 scripts/fake_model_server.py            # listens on http://127.0.0.1:8765/v1
    # then enable the `offline-fake` entry in models.yaml and pick it in a config

FAKE_DELAY=0.8 adds latency per call, so step timings in the trajectory look realistic.
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

ANSWER = '{"answer": "42"}'


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # /v1/chat/completions
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        time.sleep(float(os.environ.get("FAKE_DELAY", "0")))
        message = {"role": "assistant", "content": ANSWER}
        usage = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}
        meta = {"id": "fake", "created": 0, "model": body.get("model", "fake")}
        if body.get("stream"):  # Hermes streams; send the reply as server-sent events
            self._send(200, "text/event-stream", "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in [
                {**meta, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                {**meta, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                {**meta, "object": "chat.completion.chunk", "choices": [], "usage": usage},
            ]) + "data: [DONE]\n\n")
        else:
            self._send(200, "application/json", json.dumps({
                **meta, "object": "chat.completion", "usage": usage,
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}))

    def do_GET(self):  # /v1/models (Hermes asks for the context length)
        self._send(200, "application/json", '{"data": [{"id": "fake", "context_length": 128000}]}')

    def _send(self, status, content_type, text):
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # keep the terminal quiet
        pass


if __name__ == "__main__":
    print("Fake model on http://127.0.0.1:8765/v1 (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
