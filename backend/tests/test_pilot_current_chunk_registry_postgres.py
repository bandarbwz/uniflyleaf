"""Exact equivalence to authorized source metadata RLS on isolated PostgreSQL."""

from datetime import datetime, timedelta
import json

from test_pilot_academic_postgres import confirm, model, send_accessor
from test_pilot_admitted_knowledge_postgres import prepare
from test_pilot_knowledge_postgres import permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import MYT, plan, publish, reviewed, version_path
from test_pilot_tenant_postgres import (
    CITY, CITY_STUDENT, GUEST, MERANTI_STUDENT, ROOT_ROUTE, claims, client, db, db_cluster, literal,
)


def query_registry(query, identity=CITY_STUDENT):
    return json.loads(query(claims(identity, f"select public.pilot_current_chunk_registry('{CITY}')")))


def reference_registry(query, identity=CITY_STUDENT):
    return json.loads(query(claims(identity, f"""
        select coalesce(json_agg(r order by r.id),'[]') from (
            select c.id,c.university_id,c.document_id,c.version,c.pdf_page
            from public.pilot_source_chunks c
            join public.pilot_source_versions v using(university_id,document_id,version)
            where c.university_id='{CITY}' and v.effective_at is not null
        ) r
    """)))


def parity(query, expected_documents):
    actual = query_registry(query)["chunks"]
    assert actual == reference_registry(query)
    assert {row["document_id"] for row in actual} == set(expected_documents)
    return actual


def test_registry_preserves_scope_audience_dual_profile_and_denials(client, db, model):
    send, _ = client
    faculty, programme, intake, _, other, other_intake = model
    assert query_registry(db) == {"error": "knowledge_unavailable"}  # Explicit legacy compatibility only.
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    assert query_registry(db, MERANTI_STUDENT) == {"error": "forbidden"}
    assert query_registry(db, GUEST) == {"error": "forbidden"}
    for role in ("anon", "service_role"):
        denied = db(f"set role {role}; select public.pilot_current_chunk_registry('{CITY}')", check=False)
        assert denied.returncode and "permission denied" in denied.stderr
    parity(db, [])
    universal = reviewed(send, "General library room", text="The campus library quiet room opens on Thursdays.")
    assert publish(send, universal)[0] == 200
    scoped = reviewed(send, "Engineering equipment", text="The laser test kit is at Orchid Desk.", targets=(faculty,))
    assert publish(send, scoped)[0] == 200
    local = prepare(send, "Local induction", "Local students receive a blue induction card.", "local")
    assert publish(send, local)[0] == 200
    international = prepare(send, "International registration", "International students complete the Zeta form.", "international")
    assert publish(send, international)[0] == 200
    assert confirm(send, programme, intake)[0] == 200
    endpoint = ROOT_ROUTE + CITY + "/admin/students/" + CITY_STUDENT["id"] + "/eligibility"
    assert send(endpoint, "city-owner", {"audience": "local"})[0] == 200
    parity(db, [universal, scoped, local])
    assert confirm(send, programme, intake, [{"programme": other, "intake": other_intake}])[0] == 200
    parity(db, [universal, local])
    assert send(endpoint, "city-owner", {"audience": "international"})[0] == 200
    parity(db, [universal, international])
    db(f"update public.pilot_memberships set status='suspended' where university_id='{CITY}' and user_id='{CITY_STUDENT['id']}'")
    assert query_registry(db) == {"error": "forbidden"}
    assert reference_registry(db) == []


def test_registry_preserves_future_withdrawal_and_exact_claim_supersession(client, db):
    send, _ = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    incoming = reviewed(send, "Future enrollment office", text="The enrollment counter will move to Quartz Hall.")
    tomorrow = (datetime.now(MYT) + timedelta(days=2)).replace(tzinfo=None, microsecond=0).isoformat()
    assert publish(send, incoming, effective=tomorrow)[0] == 200
    parity(db, [])
    old = prepare(send, "Workshop guide", "The robotics permit fee is 20 ringgit. The lab opens on Wednesday.", "all")
    assert publish(send, old)[0] == 200
    original_rows = parity(db, [old])
    assert len(original_rows) >= 2
    new = prepare(send, "Reviewed permit revision", "The robotics permit fee is 30 ringgit.", "all")
    check = plan(send, new)
    flag = next(row for row in check["conflicts"] if "20 ringgit" in row["source_text"])
    assert flag["can_supersede"]
    body = {"revision": 4, "fingerprint": check["fingerprint"], "effective": None, "expires": None,
            "confirm": True, "override_reason": "Isolated same-scope permit update.",
            "replacements": [{"previous": flag["source_claim"], "replacement": flag["proposed_claim"]}]}
    assert send_knowledge(send, "/" + new + "/publish", body=body)[0] == 200
    current = parity(db, [old, new])
    assert flag["source_claim"] not in {row["id"] for row in current}
    assert any(row["document_id"] == old for row in current)
    assert send_knowledge(send, version_path(new, 1)+"/withdraw",
                          body={"confirm": True, "reason": "Isolated withdrawal."})[0] == 200
    current = parity(db, [old])
    assert flag["source_claim"] not in {row["id"] for row in current}


def test_eight_hundred_ninety_five_registry_rows_native_are_batched(client, db):
    send, _ = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    document = reviewed(send, "Synthetic publication registry load fixture",
                        text="The fictional registry performance policy opens on Saturday.")
    assert publish(send, document)[0] == 200
    rows = parity(db, [document])
    # Isolated metadata-only load fixture. It never exercises provider dispatch,
    # manifest embedding, or writes to a canonical database.
    db(f"""insert into public.pilot_source_chunks(university_id,document_id,version,id,pdf_page)
            select '{CITY}', {literal(document)}, 1, md5('isolated registry test '||i::text)::uuid, i%59+1
            from generate_series(1,{895-len(rows)}) v(i)""")
    with_rls = f"""select id,university_id,document_id,version,pdf_page from public.pilot_source_chunks
                   where university_id='{CITY}' order by id"""
    batched = f"""select public.pilot_current_chunk_registry('{CITY}')"""
    observations = {}
    for name, statement in (("RLS", with_rls), ("batched", batched)):
        raw = db(claims(CITY_STUDENT, "explain (analyze, buffers, format json, timing off) "+statement))
        data = json.loads(raw)[0]
        observations[name] = {
            "ms": data["Execution Time"],
            "shared_blocks": data["Plan"]["Shared Hit Blocks"] + data["Plan"]["Shared Read Blocks"],
        }
    assert len(parity(db, [document])) == 895
    print(json.dumps({"isolated_rows": 895, **observations}, sort_keys=True))
