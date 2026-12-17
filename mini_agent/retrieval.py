"""BM25 keyword search over code chunks."""

import math
import re
from collections import Counter

from .indexer import Chunk

STOPWORDS = {
    "the", "and", "to", "of", "in", "is", "for", "it", "on", "be", "this", "that",
    "with", "as", "an", "or", "def", "return", "self", "import", "from", "if", "else",
    "none", "true", "false", "class", "fix", "make", "add", "should", "please",
}


def tokenize(text: str) -> list[str]:
    tokens = []
    for word in re.findall(r"[A-Za-z0-9_]+", text):
        # Split camelCase / snake_case so "getUserName" matches "user name".
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", word)
        tokens.extend(p.lower() for p in parts)
        if len(parts) > 1:
            tokens.append(word.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


class Retriever:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        docs = [tokenize(f"{c.path} {c.name} {c.text}") for c in chunks]
        self.tfs = [Counter(d) for d in docs]
        self.lengths = [len(d) for d in docs]
        self.avgdl = (sum(self.lengths) / len(docs)) if docs else 1.0
        self.df = Counter(term for tf in self.tfs for term in tf)

    def search(self, query: str, k: int = 8) -> list[tuple[float, Chunk]]:
        terms = set(tokenize(query))
        n = len(self.chunks)
        scored = []
        for i, tf in enumerate(self.tfs):
            score = 0.0
            for term in terms:
                f = tf.get(term)
                if not f:
                    continue
                idf = math.log(1 + (n - self.df[term] + 0.5) / (self.df[term] + 0.5))
                norm = f + self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avgdl or 1))
                score += idf * f * (self.k1 + 1) / norm
            if score > 0:
                scored.append((score, self.chunks[i]))
        scored.sort(key=lambda s: s[0], reverse=True)
        return scored[:k]
