from dataclasses import replace

from test_pilot_conversational_knowledge import chunk
from university_api.pilot_exact_evidence import exact_policy_packet

NOTICE = chunk("notice", "Students must return camera equipment to the media desk.",
               doc="poster", kind="managed_image", title="Camera Equipment Notice")
RULE = chunk("rule", "Camera equipment requests are processed within 3 working days.",
             doc="policy", kind="managed_instruction", title="Campus Equipment Instructions")
ASK = "Where do I return camera equipment and how many days do camera equipment requests take?"


def test_different_sources_contribute_different_parts():
    assert exact_policy_packet(ASK, (NOTICE, RULE), (NOTICE, RULE), "en") == (NOTICE, RULE)
    assert exact_policy_packet(ASK, (RULE,), (NOTICE, RULE), "en") == (NOTICE, RULE)



def test_old_private_ambiguous_and_missing_sources_do_not_answer():
    for candidate in (replace(RULE, external_restricted=True), replace(RULE, university_id="other")):
        assert not exact_policy_packet(ASK, (NOTICE, candidate), (NOTICE, candidate), "en")
    stale = replace(RULE,version=2)
    assert not exact_policy_packet(ASK, (NOTICE, stale), (NOTICE,), "en")
    alternate = replace(RULE, id="alternate", document_id="alternate",
        translations=("Camera equipment requests are processed within 5 working days.",)*4)
    assert not exact_policy_packet(ASK, (NOTICE, RULE, alternate), (NOTICE, RULE, alternate), "en")
    assert not exact_policy_packet(ASK, (NOTICE,), (NOTICE,), "en")


def test_does_not_infer_schedule_from_an_arrival_policy():
    exam = chunk("exam", "Students may arrive at the examination hall up to 30 minutes after the examination starts.")
    assert not exact_policy_packet("When does the final examination start?", (exam,), (exam,), "en")
