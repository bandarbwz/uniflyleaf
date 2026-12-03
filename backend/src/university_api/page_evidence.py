"""Read complete handbook pages and neighbouring context within a bounded prompt."""

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer


class PageEvidence:
    """Index every saved source page; no question-to-answer or category whitelist."""

    def __init__(self, retriever):
        self.pages = retriever.source["pages"]
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.matrix = self.vectorizer.fit_transform(p["text"] for p in self.pages)

    def catalog(self):
        """Expose every page's opening and distinctive terms for model navigation."""
        words = self.vectorizer.get_feature_names_out()
        rows = []
        for i, page in enumerate(self.pages):
            scores = self.matrix[i].toarray().ravel()
            terms = [str(words[j]) for j in np.argsort(-scores)[:5] if scores[j] > 0]
            rows.append({"page": i + 1, "opening": page["text"][:110], "topics": terms})
        return rows

    def read(self, queries, passages, budget=9000, preferred_pages=()):
        """Keep source pages intact; add neighbours only when they fit in full."""
        # Original high-ranking evidence survives full-page search and query rewriting.
        ordered = list(dict.fromkeys([*preferred_pages,
                                      *(p["pdf_page"] for p in passages[:3])]))
        scores = np.zeros(len(self.pages))
        for query in queries:
            similarity = (self.matrix @ self.vectorizer.transform([query]).T).toarray().ravel()
            scores = np.maximum(scores, similarity)
        ordered += [int(i) + 1 for i in np.argsort(-scores)[:5]]
        ordered += [p["pdf_page"] for p in passages]
        direct = list(dict.fromkeys(ordered))
        # Reserve neighbouring pages before adding many low-ranked isolated hits.
        neighbours = [n for page in direct[:3] for n in (page - 1, page + 1)
                      if 1 <= n <= len(self.pages)]
        candidates = list(dict.fromkeys(direct[:4] + neighbours + direct[4:]))
        result, used = [], 0
        for number in candidates:
            text = self.pages[number - 1]["text"]
            if not text.strip() or used + len(text) > budget:
                continue  # Never silently truncate a page or table.
            result.append({"id": f"cityu-page-{number}", "pdf_page": number, "quote": text})
            used += len(text)
        return result
