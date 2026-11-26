"""Phase 4 event corpus and publication access against the disposable database."""

from base64 import b64encode
from io import BytesIO

from PIL import Image
import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_STUDENT, MERANTI, ROOT_ROUTE, chat, claims, client, db, db_cluster
)
from university_api.gemini_review import exact_mock

TITLE = "Research Skills Workshop"
QUESTION = "When is the Research Skills Workshop?"
FIELDS = {"title": TITLE, "starts_at": "2026-11-27T14:30:00+08:00", "venue": "Innovation Lab 2",
          "description": "Bring a notebook."}


@pytest.fixture(autouse=True)
def enabled(monkeypatch, db):
    monkeypatch.setenv("PILOT_PUBLICATIONS_ENABLED", "true")
    db("insert into pilot_private.knowledge_permissions(university_id,user_id,permission) "
       f"select '{CITY}','{CITY_ADMIN['id']}',permission from unnest(array['announcement_read',"
       "'announcement_write','announcement_publish','announcement_withdraw']) as grants(permission)")


def path(tenant, suffix):
    return ROOT_ROUTE + tenant + suffix


def poster_bytes():
    stream = BytesIO()
    Image.new("RGB", (32, 32), "#193153").save(stream, format="PNG")
    return stream.getvalue()


def create(send, **fields):
    status, data, _ = send(path(CITY,"/admin/events"), "city-admin", FIELDS | fields)
    assert status == 201
    return data["id"]


def attach(send, event, data=None):
    data = data if data is not None else poster_bytes()
    return send(path(CITY,f"/admin/events/{event}/poster"), "city-admin",
                {"mime": "image/png", "original": b64encode(data).decode()})


def transition(send, event, action):
    return send(path(CITY,f"/admin/events/{event}/{action}"), "city-admin", {})


def published(send):
    event = create(send)
    assert attach(send, event)[0] == 200
    status, result, _ = transition(send, event, "publish")
    assert status == 200
    return event, result["source_id"]


def test_draft_state_and_original_poster_remain_private(client):
    send,_=client
    event=create(send)
    assert transition(send,event,"publish")[1]["code"]=="poster_required"
    assert send(path(CITY,"/events"))[1]["events"]==[]
    assert send(path(CITY,"/admin/events"),"city")[0]==403
    assert attach(send,event)[0]==200
    assert send(path(CITY,f"/events/{event}/poster"),"city")[0]==404
    code,body,headers=send(path(CITY,f"/events/{event}/poster"),"city-admin")
    assert code==200 and body==poster_bytes()
    assert headers["Cache-Control"]=="private, no-store" and headers["X-Content-Type-Options"]=="nosniff"


def test_only_valid_raster_originals_are_accepted(client):
    send,_=client
    event=create(send)
    status,body,_=attach(send,event,b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    assert status==400 and body["code"]=="invalid_poster"
    status,body,_=attach(send,event,b"\x89PNG\r\n\x1a\n"+"broken".encode())
    assert status==400 and body["code"]=="invalid_poster"


def test_publication_feeds_rag_and_keeps_original_source_tenant_scoped(client):
    send,server=client
    event,source_id=published(send)
    calls=[]
    def observe(payload):
        calls.append(payload)
        return exact_mock(payload)
    server.pilot_providers=observe,exact_mock
    status,answer,_=chat(send,question=QUESTION)
    assert status==200 and answer["status"]=="answered"
    assert "27 November 2026, 14:30 MYT" in answer["text"]
    assert "Innovation Lab 2" in answer["text"] and "Bring a notebook." in answer["text"]
    source,=answer["sources"]
    assert source["id"]==source_id and source["kind"]=="event" and "pdf_url" not in source
    assert [item["source_id"] for item in calls[0]["evidence"]]==[source_id]
    assert send(source["source_url"])[1]==source
    assert send(source["poster_url"])[1]==poster_bytes()
    assert send(path(CITY,f"/documents/{event}/1/pdf"))[0]==404
    for target in (path(CITY,"/events"),source["source_url"],source["poster_url"],
                   path(CITY,"/conversations/"+answer["conversation_id"])):
        assert send(target,"meranti")[0]==403
    for target in (source["source_url"],source["poster_url"],path(CITY,"/conversations/"+answer["conversation_id"])):
        assert send(target.replace(CITY,MERANTI),"meranti")[0]==404
    assert chat(send,MERANTI,"meranti",question=QUESTION)[1]["status"]=="missing_evidence"
    assert len(calls)==1


def test_cancellation_withdraws_history_replay_and_original(client,db):
    send,_=client
    event,source_id=published(send)
    key="60000000-0000-4000-8000-000000000005"
    old=chat(send,question=QUESTION,key=key)[1]
    assert old["status"]=="answered"
    assert transition(send,event,"cancel")[0]==200
    assert transition(send,event,"cancel")[0]==409
    assert attach(send,event)[0]==409
    assert chat(send,question=QUESTION,key=key)[1]["code"]=="source_changed"
    fresh=chat(send,question=QUESTION,conversation_id=old["conversation_id"])[1]
    assert fresh["status"]=="missing_evidence" and fresh["sources"]==[] and TITLE not in fresh["text"]
    old_history=send(path(CITY,"/conversations/"+old["conversation_id"]))[1]["turns"][0]["answer"]
    assert old_history["status"]=="missing_evidence" and old_history["sources"]==[]
    assert send(path(CITY,f"/sources/{source_id}"))[0]==404
    assert send(path(CITY,f"/events/{event}/poster"))[0]==404
    audit=send(path(CITY,"/admin/event-audit"),"city-admin")[1]["audit"]
    assert [entry["action"] for entry in audit]==["cancelled","published","poster_uploaded","created"]
    assert send(path(CITY,"/admin/event-audit"),"city")[0]==403
    assert db(f"select withdrawn_at is not null from public.pilot_source_versions where document_id='{event}'")=="t"


def test_event_cancelled_during_draft_cannot_settle(client):
    send,server=client
    event,_=published(send)
    def cancel(payload):
        assert transition(send,event,"cancel")[0]==200
        return exact_mock(payload)
    server.pilot_providers=cancel,exact_mock
    status,answer,_=chat(send,question=QUESTION)
    assert status==409 and answer["code"]=="source_changed" and answer["sources"]==[]


def test_rls_and_raw_poster_grants_in_postgres(client,db):
    send,_=client
    event,_=published(send)
    assert db(claims(CITY_STUDENT,"select count(*) from public.pilot_events"))=="1"
    assert db(claims(CITY_STUDENT,"select count(*) from public.pilot_event_audit"))=="0"
    denied=db(claims(CITY_STUDENT,"select original from pilot_private.event_posters"),check=False)
    assert denied.returncode and "permission denied" in denied.stderr
    denied=db(claims(CITY_STUDENT,f"update public.pilot_events set status='cancelled' where id='{event}'"),check=False)
    assert denied.returncode and "permission denied" in denied.stderr
    assert send(path(CITY,f"/admin/events/{event}/cancel"),"city",{})[0]==403


def test_publication_flag_off_keeps_routes_closed(client,monkeypatch):
    send,_=client
    monkeypatch.delenv("PILOT_PUBLICATIONS_ENABLED")
    assert send(path(CITY,"/admin/events"),"city-admin")[0]==404
    assert send(path(CITY,"/events"))[0]==404
    assert chat(send,question="Where is the study library?")[1]["status"]=="answered"
