"""Exclusive, request-local wall times. No question or response content is collected."""

from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

PILOT_PUBLIC_TIMING_NAMES = frozenset(("pre_admission", "reserve", "retrieve", "intent", "corpus_index", "model_load", "search", "rerank",
                          "groq", "groq_request", "gemini", "gemini_request", "generation_validation", "grounding_validation", "verified_extractive",
                          "verify_write_refs", "authorization", "source_material", "privacy", "persistence", "references", "total"))

_active = ContextVar("stage_times", default=None)


@contextmanager
def capture():
    totals = {}
    token = _active.set((totals, []))
    try:
        yield totals
    finally:
        _active.reset(token)


@contextmanager
def stage(name):
    state = _active.get()
    if state is None:
        yield
        return
    totals, stack = state
    start = perf_counter()
    stack.append(0.0)
    try:
        yield
    finally:
        elapsed = perf_counter() - start
        totals[name] = totals.get(name, 0.0) + elapsed - stack.pop()
        if stack:
            stack[-1] += elapsed
