"""Mem0 OSS retrieval control with local BGE-small and no generative calls."""

import os
from contextlib import contextmanager

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


class Bge:
    def __init__(self, path):
        self.tokens = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokens.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(path / "onnx/model.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def embed(self, text, memory_action=None):
        encoded = self.tokens.encode(text)
        ids = np.asarray([encoded.ids], dtype=np.int64)
        vector = self.session.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": np.ones_like(ids),
                "token_type_ids": np.zeros_like(ids),
            },
        )[0][0, 0]
        return (vector / np.linalg.norm(vector)).tolist()

    def embed_batch(self, texts, memory_action=None):
        return [self.embed(t) for t in texts]


def local_backend(path):
    os.environ["MEM0_TELEMETRY"] = "false"
    os.environ["OPENAI_API_KEY"] = "offline"
    os.environ["OPENAI_BASE_URL"] = "http://127.0.0.1:1/v1"
    from mem0 import Memory

    encoder = Bge(path)

    @contextmanager
    def trial(folder, docs):
        memory = Memory.from_config(
            {
                "vector_store": {
                    "provider": "qdrant",
                    "config": {
                        "path": str(folder / "vectors"),
                        "embedding_model_dims": 384,
                    },
                },
                "history_db_path": str(folder / "history.db"),
            }
        )
        memory.embedding_model = encoder
        mapping = {}
        try:
            for key, text in docs.items():
                result = memory.add(text, user_id="trial", infer=False)
                (item,) = result["results"]
                mapping[item["id"]] = key
            if len(mapping) != len(docs):
                raise ValueError("Incomplete Mem0 ingestion")

            def search(query):
                results = memory.search(query, filters={"user_id": "trial"}, top_k=200)
                return [mapping[r["id"]] for r in results["results"]]

            yield search
        finally:
            memory.db.close()
            memory.vector_store.client.close()

    return trial
