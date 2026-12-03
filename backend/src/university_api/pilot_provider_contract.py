"""Provider-facing primitives that require no application or retrieval imports."""


_DIAGNOSTICS = frozenset("""
groq_auth groq_rate_limit groq_request_budget groq_output groq_network groq_http groq_timeout
gemini_http_400 gemini_http_401 gemini_http_403 gemini_http_404 gemini_http_408 gemini_http_429
gemini_http_500 gemini_http_502 gemini_http_503 gemini_http_504 gemini_http_other gemini_timeout
gemini_http_404_model_or_method gemini_network gemini_model gemini_output gemini_finish_limit gemini_finish_safety
privacy_text_shape privacy_script privacy_sensitive privacy_arabic_shape privacy_arabic_source
privacy_arabic_vocabulary privacy_arabic_policy_shape privacy_english_policy privacy_multiple_checks
""".split())


class ProviderFailure(Exception):
    def __init__(self, code, *, diagnostic=None):
        super().__init__(code)
        self.code = code
        self.diagnostic = diagnostic if diagnostic in _DIAGNOSTICS else None


def obj(properties):
    """Make provider-compatible strict objects with every field required."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def schema(name, definition):
    """Wrap the strict provider JSON schema."""
    return {"name": name, "strict": True, "schema": definition}
