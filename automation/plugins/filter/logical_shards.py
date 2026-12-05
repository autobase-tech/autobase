"""Pair source and target Patroni shards and switch PgDog routes."""

import json
import re
import tomllib
from collections import defaultdict

from ansible.errors import AnsibleFilterError


def logical_shard_topology(groups, hostvars, target="all"):
    source = groups.get("source_cluster", [])
    destination = groups.get("target_cluster", [])
    hosts = source + destination
    explicit = any("shard_id" in hostvars[host] for host in hosts)
    if not explicit:
        if target != "all":
            raise AnsibleFilterError("target_shard requires shard IDs in the source and target inventory")
        return {"explicit": False, "selected": hosts}
    if not source or not destination or set(source) & set(destination):
        raise AnsibleFilterError("Use disjoint source_cluster and target_cluster groups")

    def partition(nodes):
        shards = defaultdict(list)
        for host in nodes:
            shard = hostvars[host].get("shard_id")
            if not isinstance(shard, int) or isinstance(shard, bool) or shard < 0:
                raise AnsibleFilterError(f"{host}: shard_id must be a non-negative integer")
            shards[shard].append(host)
        return shards

    source_shards = partition(source)
    target_shards = partition(destination)
    ids = sorted(source_shards)
    if ids != list(range(len(ids))) or set(ids) != set(target_shards):
        raise AnsibleFilterError("Source and target must have the same shard IDs, starting at 0")
    if target == "all":
        selected_ids = ids
    elif re.fullmatch(r"0|[1-9][0-9]*", str(target)) and int(target) in source_shards:
        selected_ids = [int(target)]
    else:
        raise AnsibleFilterError(f"Unknown target_shard: {target}")

    return {
        "explicit": True,
        "selected_ids": selected_ids,
        "selected": [host for shard in selected_ids for host in source_shards[shard] + target_shards[shard]],
        "source": dict(source_shards),
        "target": dict(target_shards),
        "members": {shard: source_shards[shard] + target_shards[shard] for shard in ids},
    }


_DATABASE_BLOCK = re.compile(r"^\[\[databases\]\][ \t]*\n.*?(?=^\[|\Z)", re.MULTILINE | re.DOTALL)
_CUTOVER_HEADER = "# PgDog routes updated by Autobase blue-green switchover\n"
_BACKEND_TLS_MODE = re.compile(r"^tls_verify[ \t]*=.*$", re.MULTILINE)


def pgdog_preserves_cutover_routes(current, desired):
    """An ordinary configuration run can adopt the active cutover routes."""
    if not current.startswith(_CUTOVER_HEADER):
        return True

    def backends(config):
        return {(entry.get("shard"), entry["host"], entry["port"])
                for entry in tomllib.loads(config)["databases"]}

    return backends(current) == backends(desired)


def pgdog_switch_shards(config, pairs, rollback=False):
    """Replace the selected shards in an Autobase-generated PgDog config."""
    try:
        settings = tomllib.loads(config)
        routes = defaultdict(list)
        blocks = list(_DATABASE_BLOCK.finditer(config))
        databases = settings["databases"]
        if len(blocks) != len(databases):
            raise ValueError("expected one [[databases]] block per backend")
        for block, entry in zip(blocks, databases):
            shard = str(entry.get("shard", ""))
            if shard in pairs:
                routes[entry["name"], shard].append((block, entry))

        replacements = {}
        tls_verification_relaxed = False
        general_mode = settings["general"].get("tls_verify", "prefer")
        required = {(entry["name"], shard) for entry in databases for shard in pairs}
        if not required or required != routes.keys():
            raise ValueError("each pool must have all selected shards")
        for (pool, shard), entries in routes.items():
            source = {tuple(endpoint) for endpoint in pairs[shard]["source"]}
            target = [tuple(endpoint) for endpoint in pairs[shard]["target"]]
            if not target or len(set(target)) != len(target) or source.intersection(target):
                raise ValueError(f"{pool}, shard {shard}: expected distinct target endpoints")
            current = {(entry["host"], entry["port"]) for _, entry in entries}
            if current != source or len(current) != len(entries):
                raise ValueError(f"{pool}, shard {shard}: current routes must match the source inventory")

            options = {key: value for key, value in entries[0][1].items() if key not in ("host", "port")}
            if any({key: value for key, value in entry.items() if key not in ("host", "port")} != options
                   for _, entry in entries):
                raise ValueError(f"{pool}, shard {shard}: backend options must match within the pool")

            template = entries[0][0].group()
            if not rollback and options.get("tls_verify", general_mode) in ("verify_ca", "verify_full"):
                tls_override = 'tls_verify = "prefer"'
                if "tls_verify" in options:
                    template = _BACKEND_TLS_MODE.sub(tls_override, template, count=1)
                else:
                    template = f"{template.rstrip()}\n{tls_override}\n"
                options["tls_verify"] = "prefer"
                tls_verification_relaxed = True

            new_blocks = []
            for host, port in target:
                new_block = re.sub(r"^host[ \t]*=.*$", lambda _: f"host = {json.dumps(host)}", template, count=1,
                                   flags=re.MULTILINE)
                new_block = re.sub(r"^port[ \t]*=.*$", f"port = {port}", new_block, count=1, flags=re.MULTILINE)
                if tomllib.loads(new_block) != {"databases": [dict(options, host=host, port=port)]}:
                    raise ValueError("expected Autobase-generated host and port settings")
                new_blocks.append(new_block.rstrip() + "\n\n")
            replacements[entries[0][0].start()] = "".join(new_blocks)
            replacements.update((block.start(), "") for block, _ in entries[1:])

        result = _DATABASE_BLOCK.sub(lambda block: replacements.get(block.start(), block.group()), config)
        tomllib.loads(result)
        if not result.startswith(_CUTOVER_HEADER):
            result = _CUTOVER_HEADER + result
        return {
            "config": result,
            "admin": settings["admin"],
            "port": settings["general"].get("port", 6432),
            "tls_verification_relaxed": tls_verification_relaxed,
            "routes": sorted((entry["name"], entry.get("shard", -1), entry["host"], entry["port"])
                             for entry in databases),
        }
    except (KeyError, TypeError, ValueError) as error:
        raise AnsibleFilterError(f"Cannot switch PgDog shard routes: {error}") from error


class FilterModule:
    def filters(self):
        return {
            "logical_shard_topology": logical_shard_topology,
            "pgdog_switch_shards": pgdog_switch_shards,
            "pgdog_preserves_cutover_routes": pgdog_preserves_cutover_routes,
        }
