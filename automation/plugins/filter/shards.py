"""Resolve a fixed PgDog topology from the complete PostgreSQL inventory."""

import re

from ansible.errors import AnsibleFilterError


def cloud_shard_placement(server_name, shards_count, servers_per_shard):
    """Generate cloud VM names in replica order, then by shard."""
    return {
        f"{server_name}-shard{shard}-pg{node:02d}": {
            "shard_id": shard,
            "role": "master" if node == 1 else "replica",
        }
        for node in range(1, servers_per_shard + 1)
        for shard in range(shards_count)
    }


def cloud_preserves_shards(existing, placements, server_names=()):
    """Verify provider metadata, with a fallback for the original generated VM names."""
    shard_ids = {placement["shard_id"] for placement in placements.values()}
    previous_ids = set()
    has_metadata = False
    for name, identity in existing.items():
        placement = placements.get(name)
        if identity:
            has_metadata = True
            if not placement or identity != f"{placement['shard_id']}-of-{len(shard_ids)}":
                raise AnsibleFilterError(f"{name}: cannot change the deployed cloud shard set or assignment")
            continue

        if not placements and name in server_names:
            continue

        match = re.search(r"-shard([0-9]+)-pg[0-9]+$", name)
        if match:
            shard_id = int(match[1])
            previous_ids.add(shard_id)
            if not placement or placement["shard_id"] != shard_id:
                raise AnsibleFilterError(f"{name}: cannot change the deployed cloud shard assignment")
        elif placements:
            raise AnsibleFilterError(f"{name}: no deployed shard metadata or generated shard name to verify its assignment")

    if previous_ids and not has_metadata and previous_ids != shard_ids:
        raise AnsibleFilterError("Cannot change the deployed cloud shard count")
    return True


def shard_topology(groups, hostvars, target="all"):
    hosts = groups.get("postgres_cluster", [])
    explicit = any("shard_id" in hostvars[host] for host in hosts)
    by_host = {}
    members = {}
    bootstrap = {}
    for host in hosts:
        shard = hostvars[host].get("shard_id") if explicit else 0
        if not isinstance(shard, int) or isinstance(shard, bool) or shard < 0:
            raise AnsibleFilterError(f"{host}: shard_id must be a non-negative integer")
        by_host[host] = shard
        members.setdefault(shard, []).append(host)
    ids = sorted(members)
    if ids != list(range(len(ids))):
        raise AnsibleFilterError("PgDog shard numbers must be contiguous starting at 0")
    selected_ids = ids
    selected = hosts
    if target != "all":
        # Ansible's -e target_shard=0 supplies a string, while YAML supplies an integer.
        if not re.fullmatch(r"0|[1-9][0-9]*", str(target)) or int(target) not in members:
            raise AnsibleFilterError(f"Unknown target_shard: {target}")
        target_id = int(target)
        selected_ids = [target_id]
        selected = members[target_id]
    masters = set(groups.get("master", []))
    replicas = set(groups.get("replica", []))
    if explicit:
        for shard, nodes in members.items():
            first = [host for host in nodes if host in masters]
            if len(first) != 1 or any((host in masters) == (host in replicas) for host in nodes):
                raise AnsibleFilterError(f"shard{shard}: expected one master and all other members in replica")
            bootstrap[shard] = first[0]
    return {
        "explicit": explicit,
        "ids": ids,
        "members": members,
        "by_host": by_host,
        "bootstrap": bootstrap,
        "selected_ids": selected_ids,
        "selected": selected,
    }


class FilterModule:
    def filters(self):
        return {
            "cloud_preserves_shards": cloud_preserves_shards,
            "cloud_shard_placement": cloud_shard_placement,
            "shard_topology": shard_topology,
        }
