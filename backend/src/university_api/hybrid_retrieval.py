"""Local BM25 + semantic retrieval, cross-encoder reranking and evidence packing."""

import hashlib
import json
import math
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

from university_api.evidence_v2 import EvidenceIndex, stem_words
from university_api.semantic_v3 import encode, encoder
from university_api.stage_timing import stage

ROOT = Path(__file__).resolve().parents[3]
RERANK_CANDIDATES = 16
DIRECTORY = ROOT / "data/knowledge/rag-v3"


def normalize_query(text):
    """Correct observed spelling errors for search only; retain original user facts."""
    corrections = {"monay": "money", "moany": "money", "paied": "paid"}
    return re.sub(
        r"\b(?:monay|moany|paied)\b",
        lambda match: corrections[match[0].lower()],
        text, flags=re.IGNORECASE,
    )


def terms(text):
    """Normalize generic inflections/abbreviations equally in queries and documents."""
    text = re.sub(r"\bexams?\b", "examination", text, flags=re.IGNORECASE)
    text = re.sub(r"\bfinals?\b", "final examination", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(pay|paid|payment|payments|fees|tuition)\b", "fee", text, flags=re.IGNORECASE)
    return stem_words(text)


def search_views(unit):
    """Encode overlapping short views; the displayed evidence remains the complete unit."""
    text = unit.get("table", unit["quote"])
    words = text.split()
    title = unit["title"] if unit["title"] != "Page context / continuation" else unit["chapter"]
    return [title + ": " + " ".join(words[i : i + 85]) for i in range(0, len(words), 65)]


@lru_cache(maxsize=1)
def reranker():
    """Load only pinned local safetensors weights, never remote Python or runtime downloads."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from sentence_transformers import CrossEncoder

    manifest = json.loads((ROOT / "configs/reranker-v1.json").read_text())
    for path, digest in manifest["files"].items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError("Reranker checksum mismatch.")
    torch.set_num_threads(2)
    return CrossEncoder(
        str(ROOT / manifest["local_path"]),
        device="cpu",
        max_length=512,
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )


class HybridRetriever:
    """Fuse candidate ranks before testing question–passage relevance jointly."""

    def __init__(self, directory=DIRECTORY):
        self.source = EvidenceIndex()
        manifest = json.loads((directory / "manifest.json").read_text())
        if (
            hashlib.sha256((ROOT / "data/knowledge/rag-v2/units.json").read_bytes()).hexdigest()
            != manifest["units_sha256"]
        ):
            raise ValueError("Hybrid source index changed.")
        for name, digest in manifest["files"].items():
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
                raise ValueError("Hybrid index checksum mismatch.")
        self.views = json.loads((directory / "views.json").read_text())
        self.vectors = np.load(directory / "vectors.npz", allow_pickle=False)["vectors"]
        if self.vectors.shape != (len(self.views), 384) or not np.isfinite(self.vectors).all():
            raise ValueError("Invalid source embeddings.")
        # Reviewed table rows participate in the same lexical, semantic and reranking paths.
        tables = ROOT / "data/knowledge/reviewed-tables"
        checks = json.loads((tables / "manifest.json").read_text())
        for name, digest in checks.items():
            path = (ROOT / "references" if name.endswith(".pdf") else tables) / name
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Reviewed table source or index changed.")
        rows = json.loads((tables / "rows.json").read_text())
        extra = np.load(tables / "vectors.npz", allow_pickle=False)["vectors"]
        if extra.shape != (len(rows), 384) or not np.isfinite(extra).all():
            raise ValueError("Invalid reviewed table vectors.")
        # Use row-scoped evidence instead of the flattened disciplinary table pages.
        keep = [
            i
            for i, v in enumerate(self.views)
            if self.source.by_id[v["unit"]]["pdf_page"] not in range(47, 51)
        ]
        self.vectors = np.concatenate((self.vectors[keep], extra))
        self.views = [self.views[i] for i in keep] + [
            {"unit": row["id"], "text": row["title"] + ": " + row["table"]} for row in rows
        ]
        self.by_id = {**self.source.by_id, **{row["id"]: row for row in rows}}
        self._prepare_views()

    @classmethod
    def from_units(cls, units, *, owner_tenant=None, published=False, published_cache=None):
        """Build the same ranker from an already verified, nonempty corpus."""
        index = cls.__new__(cls)
        index.by_id = {unit["id"]: unit for unit in units}
        if not units or len(index.by_id) != len(units):
            raise ValueError("Invalid retrieval units.")
        index.views = [{"unit": unit["id"], "text": text} for unit in units for text in search_views(unit)]
        texts = [view["text"] for view in index.views]
        if os.environ.get("HANDBOOK_RUNTIME", "torch") == "onnx":
            from university_api.onnx_retrieval import MODELS, owner_source_vectors, query_vectors

            if owner_tenant:
                rows = [(v["unit"], v["text"]) for v in index.views]
                if published and published_cache is not None:
                    model_digest = MODELS["encoder"][2]
                    manifest = json.loads((ROOT / "configs/minilm-v3.json").read_text())
                    tokenizer_digest = manifest["files"][str(Path(manifest["local_path"]) / "tokenizer.json")]
                    index.vectors = published_cache.vectors(
                        owner_tenant, rows, model_digest + ":" + tokenizer_digest,
                        lambda items: owner_source_vectors(owner_tenant, items, published=True),
                    )
                else:
                    index.vectors = owner_source_vectors(owner_tenant, rows, published=published)
            else:
                index.vectors = np.concatenate([query_vectors(texts[i:i + 8]) for i in range(0, len(texts), 8)])
        else:
            index.vectors = encode(texts)
        if index.vectors.shape != (len(texts), 384) or not np.isfinite(index.vectors).all():
            raise ValueError("Invalid source embeddings.")
        index._prepare_views()
        return index

    def _prepare_views(self):
        self.terms = [Counter(terms(v["text"])) for v in self.views]
        self.views_by_unit = {}
        for v in self.views:
            self.views_by_unit.setdefault(v["unit"], []).append(v["text"])
        self.lengths = np.array([sum(c.values()) for c in self.terms])
        self.average = max(float(self.lengths.mean()), 1)
        df = Counter(t for row in self.terms for t in row)
        self.idf = {t: math.log(1 + (len(self.terms) - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        self.last_ranking = []

    def bm25(self, query):
        """Exact stemmed terms preserve programme names, numbers and rare wording."""
        scores = np.zeros(len(self.views))
        for term in set(terms(query)):
            tf = np.array([c[term] for c in self.terms])
            scores += (
                self.idf.get(term, 0)
                * tf
                * 2.2
                / (tf + 1.2 * (0.25 + 0.75 * self.lengths / self.average))
            )
        return scores

    def rank(self, question, previous="", limit=16, *, policy_candidates=(), exclude_candidates=()):
        """Keep current wording primary; add a bounded conversational query for follow-ups."""
        if not question.strip() or len(question) > 1500:
            raise ValueError("Question must contain 1–1,500 characters.")
        if len(policy_candidates) > 6 or any(key not in self.by_id for key in policy_candidates):
            raise ValueError("Policy candidates must be bounded and present in this verified index.")
        excluded = frozenset(exclude_candidates)
        if excluded - self.by_id.keys() or excluded.intersection(policy_candidates):
            raise ValueError("Exclusions must come from this index and cannot remove pinned policy evidence.")
        searchable = np.array([i for i, view in enumerate(self.views) if view["unit"] not in excluded],
                              dtype=np.intp) if excluded else None
        if searchable is not None and not len(searchable):
            return []
        queries = [normalize_query(question)]
        if previous:
            queries.append(normalize_query(previous[-500:] + " " + question))
        fused = {}
        # Tokenize before shortening: characters are not a safe wordpiece bound.
        with stage("search"):
            use_onnx = os.environ.get("HANDBOOK_RUNTIME", "torch") == "onnx"
            if use_onnx:
                from university_api.onnx_retrieval import pair_scores, query_vectors

                vectors = query_vectors(queries)
            else:
                tok = encoder().tokenizer
                bounded = [
                    tok.decode(tok.encode(q, add_special_tokens=False)[:250], skip_special_tokens=True)
                    for q in queries
                ]
                vectors = encode(bounded)
            for q, vector in zip(queries, vectors):
                for scores in (self.bm25(q), self.vectors @ vector):
                    channel = {}
                    ordered_views = (np.argsort(-scores)[:60] if searchable is None else
                                     searchable[np.argsort(-scores[searchable])[:60]])
                    for rank, i in enumerate(ordered_views):
                        if scores[i] <= 0:
                            continue
                        uid = self.views[i]["unit"]
                        channel[uid] = max(channel.get(uid, 0), 1 / (30 + rank))
                    for uid, value in channel.items():
                        fused[uid] = fused.get(uid, 0) + value
            ordinary = sorted(fused, key=lambda uid: -fused[uid])[:RERANK_CANDIDATES]
            candidates = list(dict.fromkeys((*ordinary, *policy_candidates)))
        if not candidates:
            return []
        # Rerank short views rather than truncating the end of a long governing rule.
        pairs, owners = [], []
        for uid in candidates:
            for text in self.views_by_unit[uid]:
                pairs.append((queries[-1], text))
                owners.append(uid)
        with stage("rerank"):
            if use_onnx:
                values = pair_scores(pairs)
            else:
                values = reranker().predict(pairs, batch_size=16, show_progress_bar=False)
        best = {uid: -float("inf") for uid in candidates}
        for uid, score in zip(owners, values):
            best[uid] = max(best[uid], float(score))
        ordered = sorted(candidates, key=lambda uid: -best[uid])
        self.last_ranking = [
            {"id": uid, "reranker_score": best[uid], "pdf_page": self.by_id[uid]["pdf_page"]}
            for uid in ordered
        ]
        return [self.by_id[uid] for uid in ordered[:limit]]

    def select(self, question, previous="", budget=11000):
        """Pack exact complete rules, with conflicts and no duplicate parent excerpts.

        Budget is UTF-8 bytes for evidence only. Provider token budgeting is separate.
        Scores are relevance signals, not calibrated probabilities of correctness.
        """
        ranked = self.rank(question, previous)
        ordered = []
        for unit in ranked:
            # A small parent section is more useful than a fragment with duplicated prefix.
            parent = self.by_id.get(unit.get("parent"))
            if parent and len(parent["quote"].encode()) < 4500:
                unit = parent
            ordered.append(unit)
            if unit["id"] in {"u07-01", "u34-01"}:
                ordered.append(self.by_id["u07-01" if unit["id"] == "u34-01" else "u34-01"])
            if unit["id"].startswith("refund-"):
                for uid in ("refund-general", "refund-current", "refund-new"):
                    ordered.append(self.by_id[uid])
            if unit["kind"] == "reviewed_table" and unit["pdf_page"] == 9:
                ordered.append(self.by_id["u10-00"])
            if unit["id"] in {"u11-00", "u12-03"}:
                ordered.append(self.by_id["u08-01"])
            if unit["id"] == "u07-02":
                ordered.append(self.by_id["u11-00"])
        selected, seen, used = [], set(), 0
        for unit in ordered:
            uid = unit["id"]
            if uid in seen or unit.get("parent") in seen:
                continue
            item = EvidenceIndex.payload(unit)
            # Never let page-wide flattened tables compete with reviewed table columns.
            if unit["pdf_page"] == 9 and unit["kind"] != "reviewed_table":
                continue
            size = len(json.dumps(item, ensure_ascii=False).encode())
            if used + size > budget:
                continue
            selected.append(item)
            seen.add(uid)
            used += size
            if len(selected) == 6:
                break
        return selected
