"""Check the first HBA rule for local administration without a password."""

import re


def _matches(selector, name, username=None):
    """Return None if matching depends on files, regexes or role membership."""
    names = {item.strip() for item in selector.split(",")}
    if name in names or "all" in names or (username == name and "sameuser" in names):
        return True
    if username is not None and names.intersection({"samegroup", "samerole"}):
        return None
    if any(not re.fullmatch(r"[\w$.-]+", item) for item in names):
        return None
    return False


def allows_local_peer(rules, username, ident):
    """Check OS user postgres connecting to database postgres as username."""
    for rule in rules:
        rule_type = rule["type"].strip()
        if rule_type in ("host", "hostssl", "hostnossl", "hostgssenc", "hostnogssenc"):
            continue
        if rule_type != "local":
            return False
        database = _matches(rule["database"], "postgres", username)
        user = _matches(rule["user"], username)
        if database is False or user is False:
            continue
        # A later peer rule cannot guarantee access if an earlier rule might match.
        if not (database and user) or rule["method"] != "peer" or rule.get("address"):
            return False
        options = rule.get("options", "").strip()
        if not options:
            return username == "postgres"
        return any(
            options == "map=" + entry["mapname"]
            and entry["system_username"] == "postgres"
            and entry["pg_username"] == username
            for entry in ident
        )
    return False


class FilterModule:
    """Expose the local peer check to Ansible."""

    def filters(self):
        return {"allows_local_peer": allows_local_peer}
