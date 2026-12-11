"""Local-only semantic retrieval using a user-installed multilingual ONNX model."""
import math
import re
from pathlib import Path

MAX_MATERIAL = 100_000
MAX_QUERY = 500


def passages(material):
    if not isinstance(material, str) or len(material) > MAX_MATERIAL:
        raise ValueError("Invalid material")
    chunks = []
    for paragraph in re.split(r"\n\s*\n", material):
        paragraph = paragraph.strip()
        for start in range(0, len(paragraph), 240):
            chunk = paragraph[start:start + 280].strip()
            if chunk:
                chunks.append(chunk)
    if len(chunks) > 1000:
        raise ValueError("Material contains too many passages")
    return chunks


def search(query, material, embed, threshold=0.85, limit=5):
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
        raise ValueError("Invalid query")
    chunks = passages(material)
    if not chunks:
        return []
    vectors = embed(["query: " + query.strip()] + ["passage: " + chunk for chunk in chunks])
    if len(vectors) != len(chunks) + 1:
        raise ValueError("Invalid model output")
    def normalized(vector):
        norm = math.sqrt(sum(float(v) ** 2 for v in vector))
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("Invalid embedding")
        return [float(v) / norm for v in vector]
    target = normalized(vectors[0])
    results = []
    for chunk, vector in zip(chunks, vectors[1:]):
        vector = normalized(vector)
        if len(vector) != len(target):
            raise ValueError("Invalid embedding dimensions")
        score = sum(a * b for a, b in zip(target, vector))
        if score >= threshold:
            results.append({"text": chunk, "score": min(1.0, score)})
    results.sort(key=lambda result: result["score"], reverse=True)
    if results:
        best = results[0]["score"]
        results = [result for result in results if best - result["score"] <= 0.015]
    return results[:limit]


class LocalEmbedder:
    def __init__(self, model_directory):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        directory = Path(model_directory)
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(directory / "model.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])

    def __call__(self, texts):
        import numpy as np
        result = []
        names = {entry.name for entry in self.session.get_inputs()}
        for start in range(0, len(texts), 16):
            encoded = self.tokenizer.encode_batch(texts[start:start + 16])
            inputs = {"input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
                      "attention_mask": np.asarray([item.attention_mask for item in encoded], dtype=np.int64),
                      "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64)}
            hidden = self.session.run(["last_hidden_state"], {name: inputs[name] for name in names})[0]
            mask = inputs["attention_mask"][..., None]
            result.extend((hidden * mask).sum(axis=1) / mask.sum(axis=1))
        return result
