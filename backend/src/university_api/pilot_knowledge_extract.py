"""Bounded text-only PDF extraction invoked by the local Knowledge Base API."""

from io import BytesIO
import json
import resource
import sys


def main():
    if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] != "hosted"):
        return 1
    hosted = len(sys.argv) == 4
    resource.setrlimit(resource.RLIMIT_CPU, (8, 9) if hosted else (4, 5))
    memory_limit = 512 * 1024 * 1024
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
    from pypdf import PdfReader, overwrite_configuration

    size_limit, page_limit = map(int, sys.argv[1:3])
    data = sys.stdin.buffer.read(size_limit + 1)
    if len(data) > size_limit or not data.startswith(b"%PDF-"):
        return 1
    # macOS does not enforce the address-space limit used above. Keep the
    # parser's decompression and structure budgets explicit on both platforms.
    stream_limit = 24 * 1024 * 1024
    overwrite_configuration(
        disable_legacy_handling=True, maximum_declared_stream_length=stream_limit,
        array_based_stream_maximum_output_length=stream_limit, zlib_maximum_output_length=stream_limit,
        jbig2_maximum_output_length=stream_limit, lzw_maximum_output_length=stream_limit,
        run_length_maximum_output_length=stream_limit, brotli_maximum_output_length=stream_limit,
        image_maximum_buffer_size=stream_limit, stream_decoding_work_maximum_length=stream_limit * 2,
        stream_parsing_work_maximum_count=200_000, page_tree_maximum_entries=page_limit * 12,
    )
    try:
        document = PdfReader(BytesIO(data), strict=True)
        if document.is_encrypted or not 1 <= len(document.pages) <= page_limit:
            return 1
        remaining = 500_000
        pages = []
        for number, page in enumerate(document.pages, 1):
            words = " ".join((page.extract_text() or "").replace("\x00", "").split())
            remaining -= len(words)
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if remaining < 0 or peak * (1 if sys.platform == "darwin" else 1024) > memory_limit:
                return 1
            pages.append({"page": number, "text": words})
        sys.stdout.buffer.write(json.dumps(pages, ensure_ascii=False).encode("utf-8"))
    except Exception:
        # Neither parser messages nor document content belong in logs.
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
