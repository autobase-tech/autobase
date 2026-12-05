"""Allocate stable numeric IDs for the PgDog routers in an inventory."""

import re

from ansible.errors import AnsibleFilterError


def pgdog_node_ids(routers, saved, limit):
    """Keep the saved assignments and fill the available slots for new routers."""
    assignments = {}
    reserved = {}
    for router, content in saved.items():
        match = re.fullmatch(r"NODE_ID=([0-9]{1,4})\n?", content)
        if match is None or int(match[1]) > limit:
            raise AnsibleFilterError(f"{router}: expected NODE_ID between 0 and {limit} in node-id.env")
        node_id = int(match[1])
        if node_id in reserved:
            raise AnsibleFilterError(f"Duplicate PgDog NODE_ID {node_id} on {reserved[node_id]} and {router}")
        assignments[router] = node_id
        reserved[node_id] = router

    free_ids = (node_id for node_id in range(limit + 1) if node_id not in reserved)
    for router in sorted(set(routers) - assignments.keys()):
        node_id = next(free_ids, None)
        if node_id is None:
            raise AnsibleFilterError(f"No free PgDog NODE_ID in the range 0–{limit}")
        assignments[router] = node_id

    return assignments


class FilterModule:
    """Expose the PgDog node ID allocator to Ansible."""

    def filters(self):
        return {"pgdog_node_ids": pgdog_node_ids}
