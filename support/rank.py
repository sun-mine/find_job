"""Single-threaded loopback cross-encoder. Timeout/overload falls back to RRF."""

import json, time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

opts = ort.SessionOptions()
opts.intra_op_num_threads = 1
opts.inter_op_num_threads = 1
opts.enable_cpu_mem_arena = False
opts.enable_mem_pattern = False
opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
model = ort.InferenceSession("model.onnx", opts, providers=["CPUExecutionProvider"])
tok = Tokenizer.from_file("tokenizer.json")
tok.enable_truncation(max_length=48)
tok.enable_padding()
names = [x.name for x in model.get_inputs()]


@lru_cache(maxsize=128)
def forward(q, docs):
    enc = tok.encode_batch([(q, d) for d in docs])
    features = {
        "input_ids": "ids",
        "token_type_ids": "type_ids",
        "attention_mask": "attention_mask",
    }
    feed = {
        k: np.array([getattr(x, features[k]) for x in enc], dtype=np.int64)
        for k in names
    }
    return model.run(None, feed)[0].flatten().tolist()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 60000 or self.path != "/rerank":
                return self.send_error(400)
            data = json.loads(self.rfile.read(size))
            if time.time() - data.get("time", time.time()) > 3:
                return self.send_error(503)
            q, docs = data["query"], data["documents"]
            if not (
                isinstance(q, str)
                and 0 < len(q) <= 300
                and isinstance(docs, list)
                and 0 < len(docs) <= 10
                and all(isinstance(t, str) and len(t) <= 1100 for t in docs)
            ):
                return self.send_error(400)
            scores = forward(q, tuple(docs))
            body = json.dumps(
                {
                    "results": [
                        {"index": i, "relevance_score": s} for i, s in enumerate(scores)
                    ]
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (KeyError, ValueError, TypeError):
            self.send_error(400)
        except OSError:
            pass


if __name__ == "__main__":
    print(
        "warmup", forward("后训练", ("大模型后训练工程师", "安卓前端开发")), flush=True
    )
    HTTPServer(("127.0.0.1", 18761), Handler).serve_forever()
