## PostgreSQL major upgrade

Autobase supports in-place and blue-green upgrades for single-node and multi-node Patroni clusters.
The examples upgrade PostgreSQL 18 to 19.

| Method | Playbook | Purpose |
| --- | --- | --- |
| In-place | `pg_upgrade` | Upgrade PostgreSQL on the existing cluster. |
| In-place | `pg_upgrade_rollback` | Recover a failed upgrade before PostgreSQL has started with the linked data files. |
| Blue-green | `pg_logical_upgrade` | Upgrade the standby cluster and switch it to logical replication. |
| Blue-green | `pg_logical_switchover` | Move client traffic to the target cluster. |
| Blue-green | `pg_logical_switchover_rollback` | Move client traffic back to the source cluster. |
| Blue-green | `pg_logical_replication_stop` | Clean up publications, subscriptions, and replication slots. |

### How it works

An **in-place upgrade** runs `pg_upgrade --link` on the existing primary and synchronizes replicas with rsync.
PostgreSQL is unavailable during the upgrade. PgDog can hold client queries during that window. Legacy
PgBouncer deployments can pause their pools. The duration depends on the upgrade and replica synchronization.

```mermaid
flowchart TD
    A[Current cluster v18] -->|pg_upgrade using hard links| B[Current cluster v19]
```

A **blue-green upgrade** starts with a physical standby on separate hosts. Autobase upgrades the standby and
sets up logical replication from blue to green while blue serves production traffic. At switchover, Autobase
stops writes on the publisher, waits for logical replication to catch up, and switches traffic. PgDog pauses
all queries during that step, including reads. Reverse replication can keep blue current during the rollback window.

```mermaid
flowchart LR
    blue["Source cluster (blue)"] -->|"1. Physical replication"| green["Target cluster (green)"]
    blue -->|"2. pg_upgrade on target"| green
    blue -->|"3. Logical replication"| green
    blue -->|"4. Switchover"| green
```

## Requirements

Set `pg_old_version` and `pg_new_version` in the inventory or pass them as extra variables. Both must be
PostgreSQL 12 or later for in-place and blue-green upgrades. Check that the paths for the two versions resolve
to different directories. With `pg_upgrade --link`, the old and new data directories must be on the same file
system. Take a backup before starting.

Before upgrading to [PostgreSQL 19](https://www.postgresql.org/docs/19/release-19.html), remove
`escape_string_warning` and `io_workers` from the inventory. The upgrade removes both from `patroni.yml`.
Review the new [I/O worker settings](https://www.postgresql.org/docs/19/runtime-config-resource.html#RUNTIME-CONFIG-RESOURCE-IO)
if you tuned `io_workers`. PostgreSQL 19 requires `standard_conforming_strings` to be on and no longer supports
the MULE_INTERNAL encoding or RADIUS authentication. Replace any RADIUS rules before the upgrade, as it copies `pg_hba.conf` to the target.

For blue-green, prepare the target as a physical standby on the old PostgreSQL version with a distinct Patroni
scope. Use matching PostgreSQL credentials in each pair, set `wal_level` to `logical` on both clusters, and allow
replication and database connections between them. Keep the schemas compatible throughout forward and reverse
replication. Plan separately for DDL and large-object changes. [PostgreSQL logical replication restrictions](https://www.postgresql.org/docs/current/logical-replication-restrictions.html)

## Recommendations

Update PostgreSQL and installed extensions on the old version before the major upgrade using
[`update_pgcluster`](../update/README.md). Run the pre-checks and compatibility checks before the upgrade window.

```bash
ansible-playbook -i inventory.yml vitabaks.autobase.pg_upgrade \
  -e "pg_old_version=18 pg_new_version=19" --tags pre-checks,upgrade-check
```

Use the same tags with `pg_logical_upgrade` and the blue-green inventory to check the standby. These stages can
install packages, initialize the new data directory, and temporarily change access rules and WAL retention.
Check the schema check and `pg_upgrade --check` results before running the full playbook.

## Upgrade

### In-place upgrade method

```bash
ansible-playbook -i inventory.yml vitabaks.autobase.pg_upgrade -e "pg_old_version=18 pg_new_version=19"
```

With PgDog, use the complete inventory and `target_shard=all` for automatic maintenance. The drain timers
`pg_pool_pause_terminate_after` and `pg_pool_pause_stop_after` start after all routers enter maintenance.
They govern draining active transactions. The routers stay paused until the leader of every shard is running
the upgraded version; they resume before the replicas start.
On a failed drain, the maintenance module attempts to resume traffic and reports errors by router.

For an in-place upgrade or rollback of a selected shard, drain traffic to that shard separately and pass
`-e target_shard=N -e pgdog_pool_pause=false`.

**Rollback**

The upgrade can roll back automatically after some failures. For manual rollback, keep the per-node
`patroni.yml.bkp` and `patroni.yml.bkp.primary` files. The primary record identifies the leader at the start of
the upgrade. Use the rollback playbook before the upgraded PostgreSQL instance starts with the linked data files.

```bash
ansible-playbook -i inventory.yml vitabaks.autobase.pg_upgrade_rollback \
  -e "pg_old_version=18 pg_new_version=19"
```

Once the new instance has started with the linked data files, restore from backup if you need to return to
the previous major version.

### Blue-green upgrade method

Deploy green first, then create a separate upgrade inventory with `source_cluster` and `target_cluster`.

Keep applications running on the existing blue PgDog endpoint. The switchover playbook pauses client queries,
updates the routes, and resumes traffic automatically. If any clients write directly to blue PostgreSQL through
connections that bypass PgDog, stop those writes before running switchover.

When PgDog routes switch to green, backends using `verify_ca` or `verify_full` switch to `prefer`.
PgDog attempts TLS without verifying the PostgreSQL server certificate for those routes.

#### Sharded clusters with PgDog

Deploy each green shard as a standby of the matching blue shard. Set `patroni_standby_cluster.host` for each
pair. Autobase adds replication access on the listed blue hosts for that green shard. To manage `pg_hba.conf`
yourself, set `patroni_standby_cluster_auto_hba: false` on green.

Give both sides the same shard IDs and use each deployment's `cluster_name`. List every node in `source_cluster`
and `target_cluster` in the upgrade inventory. Autobase checks the running Patroni scope against these values
on each selected node. The same procedure works for a deployment with a single explicit `shard_id: 0`.

```yaml
all:
  vars:
    pgdog_install: true
    pg_old_version: 18
    pg_new_version: 19
  children:
    source_cluster:
      vars:
        cluster_name: orders-db
      hosts:
        orders-db-shard0-pg01: {ansible_host: 10.128.64.140, shard_id: 0}
        orders-db-shard0-pg02: {ansible_host: 10.128.64.141, shard_id: 0}
        orders-db-shard1-pg01: {ansible_host: 10.128.64.142, shard_id: 1}
        orders-db-shard1-pg02: {ansible_host: 10.128.64.143, shard_id: 1}
        orders-db-shard2-pg01: {ansible_host: 10.128.64.144, shard_id: 2}
        orders-db-shard2-pg02: {ansible_host: 10.128.64.145, shard_id: 2}
        orders-db-shard3-pg01: {ansible_host: 10.128.64.146, shard_id: 3}
        orders-db-shard3-pg02: {ansible_host: 10.128.64.147, shard_id: 3}
    target_cluster:
      vars:
        cluster_name: orders-db-19
      hosts:
        orders-db-19-shard0-pg01: {ansible_host: 10.128.64.150, shard_id: 0}
        orders-db-19-shard0-pg02: {ansible_host: 10.128.64.151, shard_id: 0}
        orders-db-19-shard1-pg01: {ansible_host: 10.128.64.152, shard_id: 1}
        orders-db-19-shard1-pg02: {ansible_host: 10.128.64.153, shard_id: 1}
        orders-db-19-shard2-pg01: {ansible_host: 10.128.64.154, shard_id: 2}
        orders-db-19-shard2-pg02: {ansible_host: 10.128.64.155, shard_id: 2}
        orders-db-19-shard3-pg01: {ansible_host: 10.128.64.156, shard_id: 3}
        orders-db-19-shard3-pg02: {ansible_host: 10.128.64.157, shard_id: 3}
```

**One pass.** Run `pg_logical_upgrade` with the complete inventory to prepare all pairs while blue serves traffic.
Then run `pg_logical_switchover` with the same inventory. PgDog pauses once, the playbook waits for each selected
green shard to catch up, and all routers load the new routes before traffic resumes.

```bash
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_upgrade
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_switchover
```

**One shard at a time.** Prepare or switch a specific pair with `-e target_shard=N`. Each switchover pauses
**traffic to all shards** on all PgDog instances, even when only one shard changes routes. Switching N shards
individually therefore requires N pauses. You can prepare shards one at a time and run a single switchover for all
of them when they are ready. Keep the complete inventory for every run and use `target_shard` for selection.

```bash
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_upgrade -e target_shard=1
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_switchover -e target_shard=1
```

#### Unsharded clusters

Deploy green in standby mode using `source_cluster_host` or `patroni_standby_cluster.host`, then create
`upgrade.yml` with the source and target nodes.

```yaml
all:
  vars:
    pg_old_version: 18
    pg_new_version: 19
    pg_replication_database: all
    ansible_user: root
    ansible_ssh_private_key_file: /home/ubuntu/.ssh/id_rsa
  children:
    source_cluster:
      vars:
        cluster_name: orders-db
      hosts:
        10.142.0.21:
        10.142.0.22:
        10.142.0.23:
    target_cluster:
      vars:
        cluster_name: orders-db-19
      hosts:
        10.142.0.24:
        10.142.0.26:
        10.142.0.43:
```

```bash
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_upgrade
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_switchover
```

- **PgDog.** Switchover replaces all backends and resumes traffic on the existing PgDog endpoint.
- **Legacy PgBouncer deployments.** Switchover redirects traffic through the source PgBouncer instances.
- **Direct connections.** Stop the application before running switchover, then restart it with the green address.

For switchover without PgDog, `pg_switchover_force_mode: true` allows up to
`pg_switchover_force_mode_lag_bytes` of lag. Changes still waiting to replicate can be lost.

#### Rollback and cleanup

To switch back while reverse replication is active, run `pg_logical_switchover_rollback` with the same
inventory and, for sharded deployments, the same shard selection. PgDog rollback pauses all blue routers
and waits for blue to catch up before restoring its routes. For direct connections, stop the application before
rollback and restart it with the blue address afterward.

```bash
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_switchover_rollback
```

After the rollback window, update the deployment inventory to reflect the active backend addresses before
regenerating the PgDog configuration. Autobase checks that the inventory matches the active backends when
replacing a configuration written by the switchover. Keep the blue PgDog instances available until clients can use a
replacement endpoint. Clean up logical replication using the upgrade inventory and the same shard selection.

```bash
ansible-playbook -i upgrade.yml vitabaks.autobase.pg_logical_replication_stop
```

## Variables

See the [upgrade role defaults](defaults/main.yml) for the full list.

### General settings

| Variable | Default | Description |
| --- | --- | --- |
| `pg_old_version` | `""` | Current PostgreSQL major version. |
| `pg_new_version` | `""` | Target PostgreSQL major version. |
| `target_shard` | `all` | Operate on all shards or select one by ID. |
| `pg_old_bindir`, `pg_old_datadir`, `pg_old_confdir` | Derived | Binary, data, and configuration directories for the old version. |
| `pg_new_bindir`, `pg_new_datadir`, `pg_new_confdir` | Derived | Binary, data, and configuration directories for the new version. |
| `pg_new_wal_dir` | Derived from `postgresql_wal_dir` | Optional custom WAL directory for the new version. |
| `pg_upper_datadir` | Grandparent of `pg_new_datadir` | Common parent of the versioned data directories. |
| `pg_new_packages` | Derived from `postgresql_packages` | Packages to install for the new major version. |
| `pg_old_packages_remove` | `true` | Remove the old PostgreSQL packages after the upgrade. |
| `pg_start_stop_timeout` | `1800` | Timeout in seconds for PostgreSQL start and stop operations. |
| `patroni_config_file` | `/etc/patroni/patroni.yml` | Path to the Patroni configuration file. |
| `schema_compatibility_check` | `true` | Check schema compatibility before upgrading. |
| `schema_compatibility_check_port` | `postgresql_port + 1` | Port for the temporary PostgreSQL instance. |
| `schema_compatibility_check_timeout` | `3600` | Time limit in seconds for the schema check. |
| `vacuumdb_parallel_jobs` | Half the vCPUs, rounded down, minimum 1 | Parallel jobs for statistics collection. |
| `vacuumdb_analyze_timeout` | `3600` | Soft time limit in seconds for statistics collection. |
| `vacuumdb_analyze_terminate_treshold` | `0` | Terminate queries older than this many seconds during statistics collection. Zero disables termination. |
| `update_extensions` | `true` | Attempt to update PostgreSQL extensions after the upgrade. |
| `max_replication_lag_bytes` | `104857600` | Replication lag limit for the upgrade pre-checks. Also used for the initial logical switchover check. |
| `max_transaction_sec` | `15` | Maximum transaction duration in seconds during the pre-checks. |
| `upgrade_copy_files_to_all_server` | `[]` | Files to copy to nodes being upgraded, such as custom full-text search files. |
| `pgbackrest_stanza_upgrade` | `true` | Run pgBackRest `stanza-upgrade` after PostgreSQL starts. |
| `pg_install_user_password` | Unset | Optional password for the PostgreSQL install user (OID 10). The CLI passfile falls back to `patroni_superuser_password`. |

### Client traffic settings

The PgBouncer-specific settings apply to legacy deployments.

| Variable | Default | Description |
| --- | --- | --- |
| `pgdog_pool_pause` | `true` | Hold traffic during an in-place upgrade with PgDog. Blue-green PgDog switchover manages its own pause. |
| `pgbouncer_pool_pause` | `true` | Pause PgBouncer pools during the upgrade. |
| `pgbouncer_pool_pause_timeout` | `2` | Timeout in seconds for each PgBouncer pause attempt. |
| `pg_pool_pause_terminate_after` | `30` | When to start terminating PostgreSQL sessions while draining traffic, in seconds. |
| `pg_pool_pause_stop_after` | `60` | Drain timeout in seconds. Blue-green PgDog switchover also uses this timeout and lets active transactions finish. |
| `pg_slow_active_query_treshold` | `1000` | PgBouncer only. Query age in milliseconds used to decide when to pause. |
| `pg_slow_active_query_treshold_to_terminate` | `100` | Query age in milliseconds used when terminating PostgreSQL sessions after the grace period. |

### Blue-green settings

| Variable | Default | Description |
| --- | --- | --- |
| `pg_replication_database` | `all` | Databases to replicate. Automatic PgDog switchover requires `all`. |
| `pg_allow_replica_identity_full` | `true` | Allow setting `REPLICA IDENTITY FULL` on tables without a primary key. |
| `pg_publication_count` | `1` | Number of publications, subscriptions, and slots per database. |
| `pg_publication_name` | `pg_upgrade_publication` | Publication base name. |
| `pg_subscription_name` | `pg_upgrade_subscription` | Subscription base name. |
| `pg_subscription_slot_name` | `{{ pg_subscription_name }}_slot` | Slot prefix. Slot names include the database and a numeric suffix when multiple publications are used. |
| `pg_wal_keep_gigabytes` | `100` | WAL to retain on blue during preparation, in GiB. Set to `none` to keep the existing retention settings. |
| `pg_switchover_max_replication_lag_bytes` | `16777216` | Logical replication lag allowed immediately before switchover. |
| `pg_switchover_no_lag_wait_timeout` | `10` | Replication lag check retries, one second apart. |
| `pg_switchover_force_mode` | `false` | Allow switchover with a replication lag when PgDog cutover is disabled. |
| `pg_switchover_force_mode_lag_bytes` | `1048576` | Maximum replication lag in force mode. |
| `pg_reverse_logical_replication` | `true` | Replicate green writes back to blue to support rollback. |
| `pg_reverse_publication_name` | `reverse_{{ pg_publication_name }}` | Reverse publication base name. |
| `pg_reverse_subscription_name` | `reverse_{{ pg_subscription_name }}` | Reverse subscription base name. |
| `pg_reverse_subscription_slot_name` | `reverse_{{ pg_subscription_slot_name }}` | Reverse replication slot prefix. |
| `pg_sequences_increase_value` | `1000000` | Offset added to the publisher’s sequence values on the other cluster at switchover or rollback. |

## Upgrade plan

1. **Pre-checks.** Verify versions, data and configuration paths, replication, transactions, and SSH/rsync access.
   For blue-green, also check logical replication settings and replica identity.
2. **Prepare PostgreSQL.** Install packages, initialize the new data directory, copy optional files, and run the
   schema check and `pg_upgrade --check`.
3. **Prepare logical replication.** For blue-green, create publications and slots on blue and replay WAL on green
   up to the recorded recovery LSN.
4. **Prepare Patroni.** Back up `patroni.yml`, update versioned paths and settings, and copy `pg_hba.conf`.
   The in-place playbook also records the current primary.
5. **Upgrade.** Pause Patroni, stop PostgreSQL, compare checkpoints, run `pg_upgrade --link` on the primary,
   and synchronize replicas and tablespaces. Start and check PostgreSQL before releasing in-place pooler maintenance.
6. **Start logical replication.** For blue-green, create subscriptions on green and check the slots on blue.
7. **Post-upgrade.** Collect statistics, update extensions, check physical replication, remove obsolete files and
   packages, and update backup configuration.

See the [in-place playbook](../../playbooks/pg_upgrade.yml) and the [blue-green preparation playbook](../../playbooks/pg_logical_upgrade.yml) for the full sequence.

## Switchover plan

1. **Pre-checks.** Check that all expected logical slots are active and lag is within the pre-check limit.
2. **Prepare the switch.** With PgDog, validate the new configurations, pause every blue router, and drain client
   transactions. For legacy PgBouncer deployments, prepare the backend changes and temporary connection rules
   before switching traffic.
3. **Wait for replication.** Make the publisher read-only and wait for the subscriber to catch up. PgDog waits for
   each publisher’s recorded WAL position, then adjusts sequences before switching routes.
4. **Switch traffic.** With PgDog, reload all routers while traffic is paused and forward replication is still
   active. Then remove the forward subscriptions, set up reverse replication if enabled, and resume traffic.
   PgBouncer removes the forward subscriptions before restarting its services on blue.
5. **Client connections.** If using direct connections, restart the application against green.

If a PgDog switchover or rollback fails while traffic is held but before route publication starts, the playbook
makes the blue primaries writable again, resumes traffic on the unchanged routes, and stops. Fix the cause and
run it again.

If a PgDog switchover or rollback is interrupted during route publication or traffic resumption, rerun the
same playbook with the same inventory, shard selection, and replication settings. The playbook resumes
from `cutover.json` in the PgDog configuration directory on the first blue router by inventory name.
Keep that file and the router configurations in place until the playbook completes. Run one cutover at
a time, and leave the routers running while the cutover is in progress.

In legacy PgBouncer deployments with Autobase-generated certificates, switchover temporarily disables TLS between
PgBouncer and the target PostgreSQL servers.

## Dependencies

- `vitabaks.autobase.common` provides shared configuration defaults.
