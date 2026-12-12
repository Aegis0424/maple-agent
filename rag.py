import math
import re
from collections import Counter
from pathlib import Path

DOCS_DIR = Path(__file__).parent / "docs"


def tokenize(text: str) -> list[str]:
    out = []
    for w in re.sub(r"[^0-9A-Za-z가-힣%.]", " ", text.lower()).split():
        w = w.strip(".")
        if not w:
            continue
        out.append(w)
        if re.search("[가-힣]", w) and len(w) > 1:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


def split_sections(doc_name: str, text: str) -> list[dict]:
    chunks = []
    for sec in re.split(r"\n(?=## )", text)[1:]:
        title = sec.split("\n", 1)[0][3:].strip()
        if title.startswith("출처"):
            continue
        number = title.split()[0]
        chunks.append({"doc": doc_name, "section": number, "title": title, "text": sec.strip()})
    return chunks


class BM25Index:
    def __init__(self, chunks: list[dict], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.tokens = [tokenize(c["title"] + " " + c["text"]) for c in chunks]
        self.n = len(chunks)
        self.avg = sum(map(len, self.tokens)) / max(self.n, 1)
        self.df = Counter(w for t in self.tokens for w in set(t))

    def score(self, query: str) -> list[float]:
        q = tokenize(query)
        scores = []
        for toks in self.tokens:
            tf = Counter(toks)
            s = 0.0
            for w in q:
                if w not in tf:
                    continue
                idf = math.log(1 + (self.n - self.df[w] + 0.5) / (self.df[w] + 0.5))
                s += idf * tf[w] * (self.k1 + 1) / (tf[w] + self.k1 * (1 - self.b + self.b * len(toks) / self.avg))
            scores.append(s)
        return scores

    def search(self, query: str, k: int = 3) -> list[dict]:
        scores = self.score(query)
        order = sorted(range(self.n), key=lambda i: -scores[i])[:k]
        return [{**self.chunks[i], "score": round(scores[i], 3)} for i in order if scores[i] > 0]


def load_chunks(extra_files: list[Path] | None = None) -> list[dict]:
    chunks = []
    for f in sorted(DOCS_DIR.glob("*.md")) + list(extra_files or []):
        chunks += split_sections(f.name, f.read_text(encoding="utf-8"))
    return chunks


def build_index(extra_files: list[Path] | None = None) -> BM25Index:
    return BM25Index(load_chunks(extra_files))
