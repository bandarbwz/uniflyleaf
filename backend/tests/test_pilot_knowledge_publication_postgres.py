"""Reviewed publication, validity and historical citation tests on local PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
from threading import Barrier
import time
from zoneinfo import ZoneInfo

from pypdf import PdfWriter

from test_pilot_knowledge_postgres import draft, grant, original, permissions, send_knowledge
from test_pilot_tenant_postgres import CITY, CITY_ADMIN, MERANTI, ROOT_ROUTE, chat, claims, client, db, db_cluster
from university_api import pilot_knowledge_review
from university_api.tenant_corpus import fixture_bundle, fixture_pdf

MYT = ZoneInfo("Asia/Kuala_Lumpur")
QUESTION = "Where is the robotics permit form?"
MAPLE = "The robotics permit form is available at Maple Desk."
CEDAR = "The robotics permit form is available at Cedar Desk."


def transition(send, draft_id, action, rev, account="city-owner", reason=None):
    return send_knowledge(send, "/" + draft_id + "/transition", account=account,
                          body={"action": action, "revision": rev, "reason": reason})


def confirm_scope(send, draft_id, rev, targets=()):
    return send_knowledge(send, "/" + draft_id + "/scope", body={"mode":"specific" if targets else "university",
                          "targets":list(targets),"revision":rev,"confirmed":True})


def reviewed(send, title, *, text="", upload=None, targets=()):
    status, row, _ = draft(send, title, text=text, kind="pdf" if upload else "instruction", upload=upload)
    assert status == 201, row
    draft_id = row["id"]
    assert confirm_scope(send,draft_id,1,targets)[0] == 200
    assert transition(send, draft_id, "submit", 2)[1]["status"] == "in_review"
    assert transition(send, draft_id, "approve", 3)[1]["status"] == "approved"
    return draft_id


def plan(send, id):
    status, result, _ = send_knowledge(send, "/" + id + "/review")
    assert status == 200, result
    assert result.get("fingerprint"), result
    return result


def publish(send, id, rev=4, *, check=None, effective=None, expires=None, note="", account="city-owner"):
    return send_knowledge(send, "/" + id + "/publish", account=account, body={
        "revision": rev, "fingerprint": (check or plan(send, id))["fingerprint"],
        "effective": effective, "expires": expires, "override_reason": note, "confirm": True,
    })


def version_path(document, version):
    return f"/sources/{document}/{version}"


def synthetic_pdf():
    sheets = fixture_bundle(CITY).chunks
    return fixture_pdf("Synthetic permit handbook", [
        replace(sheets[0], translations=("The laboratory opens Monday morning.",)*4),
        replace(sheets[1], translations=(MAPLE,)*4),
    ])


def test_pdf_lifecycle_history_permissions_and_download(client, db):
    send, _ = client
    pdf = synthetic_pdf()
    assert chat(send, question=QUESTION)[1]["status"] == "missing_evidence"
    code, created, _ = draft(send, "Robotics handbook", kind="pdf", upload=original("application/pdf", pdf))
    assert code == 201
    document = created["id"]
    assert chat(send, question=QUESTION)[1]["status"] == "missing_evidence"
    assert confirm_scope(send,document,1)[0] == 200
    assert transition(send, document, "submit", 2, "city-admin")[0] == 403
    grant(db, CITY_ADMIN, CITY, "knowledge_submit")
    assert transition(send, document, "submit", 2, "city-admin")[0] == 200
    assert transition(send, document, "approve", 3, "city-admin")[0] == 403
    grant(db, CITY_ADMIN, CITY, "knowledge_review")
    assert transition(send, document, "return", 3, "city-admin", "Check page two")[0] == 200
    assert transition(send, document, "submit", 4, "city-admin")[0] == 200
    assert transition(send, document, "approve", 5, "city-admin")[0] == 200
    assert publish(send, document, 6, account="city-admin")[0] == 403
    status, published, _ = publish(send, document, 6)
    assert status == 200, published
    assert published == {"id": document, "version": 1, "status": "published"}
    _, answer, _ = chat(send, question=QUESTION)
    assert answer["status"] == "answered" and MAPLE in answer["text"]
    citation = answer["sources"][0]
    assert citation["pdf_page"] == 2 and citation["version"] == 1 and "pdf_url" not in citation
    url = citation["source_url"]
    assert send(url, "city")[1]["quote"].endswith(MAPLE)
    assert send(url, "meranti")[0] == 403
    assert send(url, "city-admin")[0] == 404
    assert send(url+"/pdf", "city")[0] == 404
    assert send(f"{ROOT_ROUTE}{CITY}/documents/{document}/1/pdf", "city")[0] == 404
    path = version_path(document,1)
    assert send_knowledge(send,path+"/file")[1] == pdf
    assert send_knowledge(send,path+"/download",account="city-admin",body={"allow_download":True})[0] == 403
    assert send_knowledge(send,path+"/download",body={"allow_download":True})[0] == 200
    assert send(url+"/pdf", "city")[1] == pdf
    assert send_knowledge(send,path+"/withdraw",body={"confirm":True,"reason":"Synthetic policy retired"})[0] == 200
    assert chat(send, question=QUESTION)[1]["status"] == "missing_evidence"
    historic = send(url, "city")[1]
    assert historic["historical"] and historic["version"] == 1 and historic["pdf_page"] == 2
    history = send(f"{ROOT_ROUTE}{CITY}/conversations/{answer['conversation_id']}", "city")[1]
    assert history["turns"][0]["answer"]["sources"][0]["source_url"] == url
    assert send_knowledge(send,path+"/download",body={"allow_download":False})[0] == 200
    assert send(url+"/pdf", "city")[0] == 404
    audit = send_knowledge(send,path)[1]["audit"]
    assert {"submit","approve","return","publish","download","withdraw"} <= {record["action"] for record in audit}
    protected = db(claims(CITY_ADMIN,"delete from pilot_private.knowledge_audit"),check=False)
    assert protected.returncode and "permission denied" in protected.stderr
    db(f"update public.pilot_memberships set status='revoked',revoked_at=clock_timestamp() "
       f"where university_id='{CITY}' and role='student'")
    assert send(url, "city")[0] == 403


def test_scheduled_replacement_expiry_and_index_failure(client, db, monkeypatch):
    send, _ = client
    document = reviewed(send, "Robotics permit", text=MAPLE)
    assert publish(send, document)[0] == 200
    original_result = chat(send, question=QUESTION)[1]
    assert original_result["status"] == "answered" and MAPLE in original_result["text"]
    live = version_path(document,1)
    new = send_knowledge(send,live+"/clone",body={})[1]["id"]
    assert send_knowledge(send,live+"/clone",body={})[1]["id"] == new
    assert send_knowledge(send,"/"+new+"/save",body={
        "kind":"instruction","title":"Robotics permit","body":CEDAR,"revision":1
    })[0] == 200
    assert confirm_scope(send,new,2)[0] == 200
    assert transition(send,new,"submit",3)[0] == 200
    assert transition(send,new,"approve",4)[0] == 200
    check = plan(send,new)

    def offline(*_):
        raise pilot_knowledge_review.invalid("Synthetic index failure", "knowledge_index_failed", 503)

    with monkeypatch.context() as mock:
        mock.setattr(pilot_knowledge_review,"prepare_index",offline)
        assert publish(send,new,5,check=check)[0] == 503
    assert db(f"select count(*) from pilot_private.knowledge_versions where document_id='{document}'") == "1"
    assert chat(send, question=QUESTION)[1]["text"] == original_result["text"]

    start = (datetime.now(MYT)+timedelta(seconds=8)).replace(microsecond=0)
    end = start + timedelta(seconds=7)
    assert publish(send,new,5,check=check,effective=start.replace(tzinfo=None).isoformat(),
                   expires=end.replace(tzinfo=None).isoformat())[0] == 200
    assert send_knowledge(send,version_path(document,2))[1]["status"] == "scheduled"
    assert MAPLE in chat(send, question=QUESTION)[1]["text"]
    assert CEDAR not in chat(send, question=QUESTION)[1]["text"]
    time.sleep(max(0,(start-datetime.now(MYT)).total_seconds())+.1)
    assert CEDAR in chat(send, question=QUESTION)[1]["text"]
    assert send_knowledge(send,live)[1]["status"] == "superseded"
    old = send(original_result["sources"][0]["source_url"], "city")[1]
    assert old["historical"] and old["version"]==1 and old["quote"]==MAPLE
    time.sleep(max(0,(end-datetime.now(MYT)).total_seconds())+.1)
    assert chat(send, question=QUESTION)[1]["status"] == "missing_evidence"
    assert send_knowledge(send,version_path(document,2))[1]["status"] == "expired"


def test_conflict_override_audit_and_concurrent_commit(client, db, monkeypatch):
    send, _ = client
    first = reviewed(send,"Robotics fees",text="The robotics permit fee is 20 ringgit.")
    assert publish(send,first)[0] == 200
    second = reviewed(send,"Robotics fee exception",text="The robotics permit fee is 30 ringgit.")
    check = plan(send,second)
    flag = check["conflicts"][0]
    assert flag["type"] == "different_amount_or_date" and flag["source_version"] == flag["source_page"] == 1
    assert publish(send,second,check=check)[0] == 409
    grant(db,CITY_ADMIN,CITY,"knowledge_publish")
    assert publish(send,second,check=check,note="Synthetic exception",account="city-admin")[0] == 403
    allowed = publish(send,second,check=check,note="Separate synthetic fee circumstances")
    assert allowed[0] == 200
    audit = send_knowledge(send,version_path(second,1))[1]["audit"]
    assert any(entry["action"]=="conflict_override" and entry["detail"]["reason"]=="Separate synthetic fee circumstances"
               for entry in audit)
    assert send_knowledge(send,version_path(first,1))[1]["active"]
    a = reviewed(send,"Safety lock",text="Collect the microscope safety lock from reception.")
    b = reviewed(send,"Practical badges",text="Collect the engineering practical badge in room 107.")
    candidates = [(id,plan(send,id)) for id in (a,b)]
    ready = Barrier(2)
    monkeypatch.setattr(pilot_knowledge_review, "prepare_index", lambda *_: ready.wait(timeout=10))
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(lambda candidate:publish(send,candidate[0],check=candidate[1])[0],candidates))
    assert sorted(outcomes) == [200,409]
    assert db(f"select count(*) from pilot_private.knowledge_versions where document_id in ('{a}','{b}')") == "1"
    loser = candidates[outcomes.index(409)][0]
    assert send_knowledge(send,"/"+loser)[1]["status"] == "approved"


def test_ocr_gate_and_cancelled_schedule_leave_current_source_intact(client):
    send, _ = client
    blank = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612,height=792)
    writer.write(blank)
    _, pdf, _ = draft(send,"Synthetic blank scan",kind="pdf",upload=original("application/pdf",blank.getvalue()))
    assert confirm_scope(send,pdf["id"],1)[0] == 200
    assert transition(send,pdf["id"],"submit",2)[0] == 200
    rejection = transition(send,pdf["id"],"approve",3)
    assert rejection[0] == 409 and rejection[1]["code"] == "knowledge_ocr_pending"
    assert send_knowledge(send,"/"+pdf["id"]+"/review")[1].get("fingerprint") is None

    now = datetime.now(MYT).replace(tzinfo=None,microsecond=0)
    document = reviewed(send,"Robotics permit",text=MAPLE)
    assert publish(send,document,expires=(now+timedelta(hours=2)).isoformat())[0] == 200
    current = version_path(document,1)
    replacement = send_knowledge(send,current+"/clone",body={})[1]["id"]
    assert confirm_scope(send,replacement,1)[0] == 200
    assert transition(send,replacement,"submit",2)[0] == 200
    assert transition(send,replacement,"approve",3)[0] == 200
    gap = publish(send,replacement,effective=(now+timedelta(hours=3)).isoformat())
    assert gap[0] == 409 and gap[1]["code"] == "knowledge_schedule"
    assert publish(send,replacement,effective=(now+timedelta(hours=1)).isoformat())[0] == 200
    assert send_knowledge(send,version_path(document,2)+"/withdraw",body={"confirm":True,"reason":"Cancel schedule"})[0] == 200
    assert send_knowledge(send,current)[1]["active"]
