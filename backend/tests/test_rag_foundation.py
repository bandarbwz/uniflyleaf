"""Check real evidence retrieval and pending-upload boundaries, not LLM quality."""

import base64
import json
import sqlite3
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest
from university_api.rag_retrieval import PassageRetriever
from university_api.serve_preview import PreviewHandler
from university_api.university_requests import CITY_ID, MAX_UPLOAD, RequestStore, universities


@pytest.fixture(scope="module")
def retriever():
    return PassageRetriever()


def test_exam_payment_retrieves_actual_rule(retriever):
    found = retriever.search("how much i need to pay to join the final exam ?")
    assert any(p["pdf_page"] == 37 and "all fees due" in p["quote"] for p in found)
    assert all(p["candidate_only"] for p in found)


def test_all_passages_are_exact_source_slices(retriever):
    for passage in retriever.passages:
        text = retriever.source["pages"][passage["pdf_page"] - 1]["text"]
        assert passage["quote"] == text[passage["start"] : passage["end"]]
        assert passage["university_id"] == CITY_ID


def test_inactive_university_rejected_before_search(retriever):
    with pytest.raises(ValueError, match="not active"):
        retriever.search("What is the passing grade?", "new-university")


@pytest.mark.parametrize("question", [None, "", "x" * 4001])
def test_bad_question_rejected(retriever, question):
    with pytest.raises(ValueError):
        retriever.search(question)


def test_submission_does_not_activate_university(tmp_path):
    store = RequestStore(tmp_path)
    # A test byte fixture only: submitted files are quarantined, not claimed valid PDFs.
    receipt = store.submit(
        "Example University", "https://example.edu", "2026", b"%PDF-1.4\nfixture"
    )
    assert receipt["status"] == "pending_review"
    assert receipt["university_activated"] is False
    assert [u["id"] for u in universities()] == [CITY_ID]
    assert (tmp_path / (receipt["request_id"] + ".pdf")).read_bytes().startswith(b"%PDF-")
    with sqlite3.connect(store.database) as connection:
        assert connection.execute("SELECT status FROM requests").fetchone() == ("pending_review",)


@pytest.mark.parametrize("data", [b"not PDF", b"", b"%PDF-" + b"x" * MAX_UPLOAD])
def test_invalid_upload_not_persisted(tmp_path, data):
    store = RequestStore(tmp_path)
    with pytest.raises(ValueError):
        store.submit("Example", "https://example.edu", "2026", data)
    assert not list(tmp_path.glob("*.pdf"))


@pytest.mark.parametrize(
    "url", ["file:///tmp/file", "http://example.edu", "https://user:pass@example.edu"]
)
def test_invalid_metadata_not_fetched_or_stored(tmp_path, url):
    with pytest.raises(ValueError):
        RequestStore(tmp_path).submit("Example", url, "2026", b"%PDF-1.4")


def test_storage_cap_does_not_leave_orphan_file(tmp_path):
    store = RequestStore(tmp_path)
    with sqlite3.connect(store.database) as connection:
        connection.execute(
            "INSERT INTO requests(id, university_name, website, edition, sha256, byte_count) VALUES ('test', 'E', 'https://example.edu', '2026', 'test', ?)",
            (100 * 1024 * 1024,),
        )
    with pytest.raises(ValueError, match="full"):
        store.submit("Example", "https://example.edu", "2026", b"%PDF-1.4")
    assert not list(tmp_path.glob("*.pdf"))


def test_real_local_http_submission_and_catalogue(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler)
    server.request_store = RequestStore(tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    connection = HTTPConnection(*server.server_address, timeout=5)
    try:
        connection.request("GET", "/api/universities")
        response = connection.getresponse()
        assert response.status == 200
        assert json.loads(response.read())["universities"][0]["id"] == CITY_ID
        body = json.dumps(
            {
                "university_name": "Example",
                "website": "https://example.edu",
                "edition": "2026",
                "handbook_base64": base64.b64encode(b"%PDF-1.4\nfixture").decode(),
            }
        )
        connection.request(
            "POST", "/api/university-requests", body, {"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        assert response.status == 201
        assert json.loads(response.read())["university_activated"] is False
        connection.request("GET", "/api/university-requests")
        response = connection.getresponse()
        assert response.status == 404
        response.read()
    finally:
        connection.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
