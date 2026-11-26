"""Private OCR suggestions, review, and publication regression tests."""
from base64 import b64encode
from io import BytesIO
import json
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image
from pypdf import PdfWriter

from test_pilot_knowledge_postgres import draft, original, permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import confirm_scope, publish, transition
from test_pilot_tenant_postgres import MERANTI, client, db, db_cluster
from university_api import pilot_knowledge, pilot_knowledge_ocr
from university_api.pilot_access import PilotError
from university_api.pilot_knowledge_review import publication_units


@pytest.fixture
def local_engine(monkeypatch):
    monkeypatch.setattr(pilot_knowledge_ocr, "local_ocr_available", lambda: True)


def test_disabled_path_never_runs(monkeypatch):
    monkeypatch.delenv("PILOT_LOCAL_OCR", raising=False)
    monkeypatch.setattr(pilot_knowledge_ocr.subprocess, "run", lambda *a, **k: pytest.fail("unexpected subprocess"))
    with pytest.raises(PilotError) as error:
        pilot_knowledge_ocr.recognize(b"not image data", "image/png", 1)
    assert error.value.status == 503 and error.value.code == "ocr_unavailable"


def test_suggestion_validates_and_bounds_worker_calls(local_engine, monkeypatch):
    def worker(argv, **kwargs):
        assert argv[-2:] == ["image/png", "1"] and "example" not in repr(argv)
        assert kwargs["input"] == b"example-private-image"
        assert kwargs["timeout"] == 30 and kwargs["stderr"] == subprocess.DEVNULL
        assert "PILOT_KNOWLEDGE_UPLOAD_SECRET" not in kwargs["env"]
        return SimpleNamespace(stdout=json.dumps({"text":"  Review me  "}).encode())
    monkeypatch.setattr(pilot_knowledge_ocr.subprocess, "run", worker)
    assert pilot_knowledge_ocr.recognize(b"example-private-image", "image/png", 1) == "Review me"
    with pytest.raises(PilotError) as error:
        pilot_knowledge_ocr.recognize(b"example-private-image", "image/png", 2)
    assert error.value.code == "invalid_input"


@pytest.mark.parametrize("response", [b"?", b'{"text":""}', b'{"text":"A","unexpected":123}', b"0"*98_305, None])
def test_worker_failure_is_sanitized_and_slot_released(local_engine, monkeypatch, response):
    def worker(*args, **kwargs):
        if response is None:
            raise subprocess.TimeoutExpired("temporary worker", 30, output=b"raw private error")
        return SimpleNamespace(stdout=response)
    monkeypatch.setattr(pilot_knowledge_ocr.subprocess, "run", worker)
    for _ in range(2):
        with pytest.raises(PilotError) as error:
            pilot_knowledge_ocr.recognize(b"example-private-image", "image/png", 1)
        assert error.value.code == ("ocr_unavailable" if response is None else "ocr_empty")
        assert "raw private error" not in str(error.value)


def test_ocr_only_suggests_and_rechecks_authorization(monkeypatch):
    raw=b"synthetic bytes"
    powers=[True, False]
    def navigate(name, *_args, **_kwargs):
        if name == "pilot_knowledge_access":
            return {"can_write": powers.pop(0)}
        if name == "pilot_knowledge_record":
            return {"status":"draft","revision":2,"kind":"image","mime":"image/png"}
        if name == "pilot_knowledge_file":
            return {"mime":"image/png","original":b64encode(raw).decode()}
        pytest.fail("suggestion must not write")
    mock = SimpleNamespace(rpc=navigate, university="synthetic")
    monkeypatch.setattr(pilot_knowledge, "local_ocr_available", lambda: True)
    monkeypatch.setattr(pilot_knowledge, "recognize", lambda *args: "review me")
    with pytest.raises(PilotError) as error:
        pilot_knowledge.knowledge_ocr(mock, "synthetic", "ocr-suggestion", {"page":1,"revision":2})
    assert error.value.code == "forbidden"


def test_long_punctuationless_pdf_page_stays_bounded_and_on_original_page():
    lines=["Synthetic page table row "+str(x)+" known policy" for x in range(100)]
    result=publication_units({"id":"b9a69ae9-a0ce-4a82-8f85-3f381a28dfcb","revision":2,"kind":"pdf",
        "file":{"extraction":"extracted","pages":[{"page":49,"text":"\n".join(lines)}]}})
    assert len(result)>1 and all(part["page"]==49 and len(part["text"])<=1350 for part in result)
    assert " ".join(part["text"] for part in result) == " ".join(lines)


def test_review_image_in_disposable_database(client, db, monkeypatch):
    send, _ = client
    buffer=BytesIO(); Image.new("RGB",(64,64),"white").save(buffer,"PNG")
    raw=buffer.getvalue()
    status, saved, _=draft(send,"Synthetic practice poster",kind="image",upload=original("image/png",raw))
    assert status==201, saved
    item, path=saved["id"], "/"+saved["id"]
    assert send_knowledge(send,path)[1]["extraction"]=="ocr_pending"
    monkeypatch.setattr(pilot_knowledge,"local_ocr_available",lambda:True)
    monkeypatch.setattr(pilot_knowledge,"recognize",lambda data,mime,page:"Unverified suggestion")
    query={"page":1,"revision":1}
    assert send_knowledge(send,path+"/ocr-suggestion",body=query)[1]["requires_review"] is True
    assert send_knowledge(send,path)[1]["pages"]==[]
    correction={**query,"text":"Synthetic practice clinic opens at noon.","confirmed":True}
    assert send_knowledge(send,path+"/ocr-correction",account="city-admin",body=correction)[0]==403
    assert send_knowledge(send,path+"/ocr-correction",account="city",body=correction)[0]==403
    assert send_knowledge(send,path+"/ocr-correction",account="meranti-admin",university=MERANTI,body=correction)[0]==404
    assert send_knowledge(send,path+"/ocr-correction",body={**correction,"confirmed":False})[0]==400
    assert send_knowledge(send,path+"/ocr-correction",body={**correction,"page":2})[0]==400
    assert send_knowledge(send,path+"/ocr-correction",body=correction)[1]["extraction"]=="extracted"
    assert send_knowledge(send,path+"/ocr-correction",body=correction)[0]==409
    assert send_knowledge(send,path+"/file")[1]==raw
    state=send_knowledge(send,path)[1]
    assert state["status"]=="draft" and state["pages"]==[{"page":1,"text":correction["text"],"method":"administrator_verified"}]
    assert "Synthetic practice clinic" not in db(f"select detail from pilot_private.knowledge_audit "
                                                 f"where draft_id='{item}' and action='knowledge_text_corrected'")
    assert confirm_scope(send,item,2)[0]==200
    assert transition(send,item,"submit",3)[0]==200
    assert send_knowledge(send,path+"/ocr-correction",body={**correction,"revision":4})[0]==409
    assert transition(send,item,"approve",4)[0]==200
    assert publish(send,item,rev=5)[0]==200
    assert db(f"select distinct pdf_page from public.pilot_source_chunks where document_id='{item}'")=="1"


def test_pdf_requires_all_pages_before_approve(client, db):
    send, _ = client
    buffer=BytesIO(); writer=PdfWriter()
    for _ in range(2): writer.add_blank_page(width=100,height=100)
    writer.write(buffer)
    code, data, _=draft(send,"Synthetic scanned table",kind="pdf",upload=original("application/pdf",buffer.getvalue()))
    assert code==201, data
    item, path=data["id"], "/"+data["id"]
    extract=lambda page, revision: send_knowledge(send,path+"/ocr-correction",body={
        "revision":revision,"page":page,"confirmed":True,"text":f"Synthetic page {page}.",
    })
    assert extract(1,1)[1]["extraction"]=="ocr_pending"
    assert confirm_scope(send,item,2)[0]==200
    assert transition(send,item,"submit",3)[0]==200
    assert transition(send,item,"approve",4)[0]==409
    assert transition(send,item,"return",4,reason="Review the second page.")[0]==200
    assert extract(2,5)[1]["extraction"]=="extracted"
    assert [p["page"] for p in send_knowledge(send,path)[1]["pages"]]==[1,2]
