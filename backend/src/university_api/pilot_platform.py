"""Authenticated local Pilot platform management backed by commercial SQL RPCs."""

from unicodedata import category
from urllib.parse import parse_qs

from university_api.pilot_access import PilotAccess, PilotError, uuid_value

PREFIX = "/api/pilot/platform/"
VIEWS = frozenset({"overview", "applications", "universities", "subscriptions", "credits", "audit", "settings"})
FILTERS = frozenset({"search", "status", "offset", "university_id", "period_id"})
COMMANDS = frozenset({
    "contract_save", "credit_adjust", "suspend", "reactivate", "application_note",
    "review", "approve", "reject", "provision", "invite_owner", "resend_owner", "revoke_owner", "activate",
})


def route_matches(path):
    return path.startswith(PREFIX) and path.removeprefix(PREFIX) in VIEWS | {"actions"}


def invalid():
    return PilotError(400, "invalid_input", "Provide a valid platform request.")


def filters_from(query):
    try:
        values = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=len(FILTERS))
    except ValueError:
        raise invalid() from None
    if not values.keys() <= FILTERS or any(len(items) != 1 or len(items[0]) > 120 for items in values.values()):
        raise invalid()
    fields = {key: items[0] for key, items in values.items() if items[0]}
    for key in fields.keys() & {"university_id", "period_id"}:
        fields[key] = uuid_value(fields[key])
    if "offset" in fields:
        if not fields["offset"].isascii() or not fields["offset"].isdecimal() or len(fields["offset"]) > 6:
            raise invalid()
        fields["offset"] = int(fields["offset"])
    return fields


def handle_platform(handler, path, query, read_body):
    access = PilotAccess(handler.headers.get("Authorization"))
    route = path.removeprefix(PREFIX)
    if route in VIEWS and handler.command in {"GET", "HEAD"}:
        result = access.rpc("pilot_platform_read", None, p_view=route, p_filter=filters_from(query))
    elif route == "actions" and handler.command == "POST" and not query:
        fields = read_body(handler)
        if (fields.keys() != {"action", "target", "request_id", "fields"}
                or not isinstance(fields["action"], str) or fields["action"] not in COMMANDS
                or not isinstance(fields["fields"], dict)):
            raise invalid()
        command = fields["fields"]
        if fields["action"] == "contract_save" and command.get("plan_name") is not None:
            plan = command["plan_name"]
            if (not isinstance(plan, str) or not 1 <= len(plan.strip(" ")) <= 120
                    or any(category(character) == "Cc" for character in plan)):
                raise invalid()
        services = getattr(handler.server, "pilot_onboarding_local", None)
        result = access.rpc("pilot_platform_write", None, p_action=fields["action"],
                            p_target=uuid_value(fields["target"]), p_data=command,
                            p_key=uuid_value(fields["request_id"]), p_worker=getattr(services, "worker", None))
    else:
        raise PilotError(404, "platform_unavailable", "This platform resource is unavailable.")
    return handler.send_json(200, result)
