"""Native student visibility, active statement replacement and prior privacy verdicts."""

from hashlib import sha256

from test_pilot_admitted_knowledge_postgres import corpus, prepare
from test_pilot_knowledge_postgres import permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import plan, publish
from test_pilot_tenant_postgres import CITY, CITY_STUDENT, MERANTI_STUDENT, client, db, db_cluster

from university_api import tenant_corpus


def test_native_projection_never_upgrades_disclosure_by_itself(client, db):
    send, _ = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    old = prepare(send, "Public Robotics Guide",
                  "The robotics permit fee is 20 ringgit. The lab opens on Wednesday.", "all")
    assert publish(send, old)[0] == 200
    original = next(row for row in corpus(db, CITY_STUDENT)["versions"] if row["id"] == old)
    original_digest = sha256(original["manifest"].encode()).hexdigest()
    row = {"university_id": CITY, "version": original["version"], "document_id": old,
           "bundle_sha256": original_digest}

    new = prepare(send, "Current Permit Revision", "The robotics permit fee is 30 ringgit.", "all")
    check = plan(send, new)
    flag = next(flag for flag in check["conflicts"] if flag["source_id"] == old and "20 ringgit" in flag["source_text"])
    payload = {"revision": 4, "fingerprint": check["fingerprint"], "effective": None, "expires": None,
               "confirm": True, "override_reason": "Controlled synthetic fixture replacement.",
               "replacements": [{"previous": flag["source_claim"], "replacement": flag["proposed_claim"]}]}
    assert send_knowledge(send, "/" + new + "/publish", body=payload)[0] == 200

    previous = next(item for item in corpus(db, CITY_STUDENT)["versions"] if item["id"] == old)
    assert previous["original_digest"] == original_digest != previous["projected_digest"]
    projection = (previous["original_digest"], previous["manifest"], previous["projected_digest"])
    # Reproduce a restart without touching any shared or persistent state.
    try:
        tenant_corpus._document_classification.clear()
        cold = tenant_corpus.managed_units(CITY, row, projection)
        assert len(cold) == 1 and cold[0].external_restricted
        assert "Wednesday" in cold[0].wording("en") and "20 ringgit" not in cold[0].wording("en")
        assert not tenant_corpus._document_classification
        complete = tenant_corpus.managed_units(CITY, row, original["manifest"])
        assert len(complete) == 2 and all(not item.external_restricted for item in complete)
        warm = tenant_corpus.managed_units(CITY, row, projection)
        assert len(warm) == 1 and not warm[0].external_restricted
        assert cold[0].citation() == warm[0].citation()
        assert corpus(db, MERANTI_STUDENT)["error"] == "forbidden"
    finally:
        tenant_corpus._document_classification.clear()
