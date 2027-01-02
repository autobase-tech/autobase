## Update the PostgreSQL Cluster

This role is designed to update the PostgreSQL Cluster to a new minor version (for example, 17.1->17.2, and etc).

Both single-node and multi-node Patroni clusters are supported. A single-node cluster remains unavailable while its primary node is being updated or rebooted because no switchover target exists.

By default, only PostgreSQL packages defined in the `postgresql_packages` variable are updated. In addition, you can update Patroni or the entire system.

#### Usage

Update PostgreSQL:

`ansible-playbook update_pgcluster.yml`

Update Patroni:

`ansible-playbook update_pgcluster.yml -e target=patroni`

Update PgDog to `pgdog_version`:

`ansible-playbook update_pgcluster.yml -e target=pgdog`

Update all system packages:

`ansible-playbook update_pgcluster.yml -e target=system`

#### Update to the tested package versions

Update all system packages to the versions tested on another cluster (Debian/Ubuntu).

For example, update production to the package versions that were installed and tested on staging, rather than to the latest ones published since then.

1. Get the versions of the installed packages on a node of the tested cluster:

   ```bash
   dpkg-query --show --showformat='${db:Status-Status} ${binary:Package} ${Version}\n' \
     | awk 'BEGIN {print "update_package_pins:"} $1 == "installed" {printf "  \"%s\": \"%s\"\n", $2, $3}' > pins.yml
   ```

2. Update the cluster with these versions (`update_package_pins`):

   `ansible-playbook update_pgcluster.yml -e target=system -e @pins.yml`

How it works:

- `update_package_pins` is a dictionary `package: version`. Package names can include an architecture suffix, for example `libc6:i386`. The version includes the epoch, if any (`1:9.2p1-2+deb12u9`); `*` matches any characters (`18.7-*`).
- Each database node gets `/etc/apt/preferences.d/autobase-update.pref` at the start of its package update. The same update stage removes the file when it completes, unless `update_package_pins_keep` is `true`. This also applies when running `--tags update-secondary` or `--tags update-primary` on its own. If a node's update stops with an error, the file (and the setting below) can remain until its next package update replaces or removes it. On a dedicated pgBackRest repository host, the pins apply during the pgBackRest package update.
- If a pinned version is unavailable, APT keeps the version already installed on the node. If the package is needed as a new dependency, APT may hold back the dependent update because other versions of the pinned package are blocked. The assigned priorities stay below APT's downgrade threshold. Packages that are not in the list are updated as usual.
- While the pins are in place, APT may not remove packages (`/etc/apt/apt.conf.d/99autobase-update`: `APT::Get::Remove "false"`, written and removed with the pins). A pinned version can break another installed package whose fixed version is no longer available: for example, a new `postgresql-18` declares `Breaks: postgresql-18-timescaledb (<< 2.29.1+dfsg-2)`. The explicit install of the PostgreSQL or Patroni packages would then remove that package, such as an extension in `shared_preload_libraries`, and PostgreSQL would not start. Instead, the install fails, the node keeps its versions, and the update reports the error.

**Dedicated pgBackRest repository host.** Before updating, verify that every database node and the repository host can install the intended pgBackRest version or already run it. If the pinned version is missing on some hosts, they can keep their installed version while the others upgrade. A version mismatch stops WAL archiving and backups. After the update, confirm that `pgbackrest version` matches on all hosts and that WAL archiving is working. [pgBackRest upgrade guide](https://pgbackrest.org/user-guide.html#upgrade)

#### Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `target` | `postgres` | The target for the update: `postgres`, `patroni`, `pgdog` or `system`.<br>`pgdog` only restarts PgDog, one node at a time: PostgreSQL and Patroni keep running, and no switchover is done. |
| `update_package_pins` | `{}` (no pins) | Debian/Ubuntu: the package versions to install instead of the latest ones, as `package: version`. See [Update to the tested package versions](#update-to-the-tested-package-versions). |
| `update_package_pins_keep` | `false` | Keep the pins of `update_package_pins` after the update, for example to keep the same versions on manual package installs. |
| `max_replication_lag_bytes` | `10485760` (10 MiB) | The size of the replication lag above which the update will not be performed.<br>If the lag is high, you will be prompted to try again later. |
| `max_transaction_sec` | `15` (seconds) | The maximum transaction time, in the presence of which the update will not be performed.<br>If long-running transactions are present, you will be prompted to try again later. |
| `max_backup_wait_sec` | `0` (seconds) | How long to wait for a running backup (pgBackRest or WAL-G) to finish before the update, so that a switchover or a restart does not interrupt it. `0` means not to wait.<br>If the backup is still running after this time, you will be prompted to try again later.<br>Applicable when `pgbackrest_install` or `wal_g_install` is `true`. Requires `pgrep` (procps) on the database servers. |
| `update_extensions` | `true` | Attempt to automatically update all PostgreSQL extensions in all databases. Specify `false` to avoid updating extensions. |
| `reboot_host_after_update` | `true` | Restart the server if it is required after the update. |
| `reboot_host_timeout` | `1800` (30 minutes) | Maximum seconds to wait for the machine to reboot and respond to a test command. |
| `reboot_host_post_delay` | `5` (minutes) | The waiting time for the caches to warm up after restarting the server before updating the next server.<br>Applicable when there are multiple replicas. |
| `transfer_etcd_leadership_before_reboot` | `true` | Transfer etcd leadership to a healthy peer before rebooting a colocated etcd node.<br>This prevents a rolling system update from interrupting Patroni's DCS access when the reboot target is the etcd leader. |

---

## Plan:

Note: About the expected downtime of the database during the update:

When using load balancing for read-only traffic (the "Type A" and "Type C" schemes), zero downtime is expected (for read traffic), provided there is more than one replica in the cluster. For write traffic (to the Primary), the expected downtime is ~5-10 seconds.

#### 1. PRE-UPDATE: Perform pre-update tasks

- Make sure that `update_package_pins` are valid (if defined)
- Make sure that no backup is running (if `pgbackrest_install` or `wal_g_install`)
  - Wait up to `max_backup_wait_sec` for a running pgBackRest or WAL-G backup to finish
  - Stop, if the backup is still running
  - Note: this check runs first, so that the checks below see the state after the wait
- Make sure that all etcd endpoints are healthy
  - Stop before stopping services if any endpoint remains unhealthy after retries.
- Test PostgreSQL DB Access
- Make sure that physical replication is active (multi-node clusters only)
  - Stop, if there are no active replicas
- Make sure there is no high replication lag (multi-node clusters only)
  - Note: no more than `max_replication_lag_bytes`
  - Stop, if replication lag is high
- Make sure there are no long-running transactions
  - no more than `max_transaction_sec`
  - Stop, if long-running transactions detected
- Update the pgBackRest package on the backup server (Dedicated Repository Host).
  - Note: This task runs only if the backup host is specified in the 'pgbackrest' group in the inventory file, and the variable `target` is set to '`system`'.
  - Note: With `update_package_pins`, the pins are written on the backup server for this task and removed after it (unless `update_package_pins_keep`).

#### 2. UPDATE: Secondary (one by one)

- Set the APT pins on the replica being updated, or clear existing pins when the package update has no pins.
- Stop read-only traffic
  - Enable `noloadbalance`, `nosync`, `nofailover` parameters in the patroni.yml
  - Reload patroni service
  - Make sure replica endpoint is unavailable
  - Wait for active transactions to complete
- Stop Services
  - Execute CHECKPOINT before stopping PostgreSQL
  - Stop Patroni service on the replica
- Update PostgreSQL
  - if `target` variable is not defined or `target=postgres`
  - Install the latest version of PostgreSQL packages
- Update Patroni
  - if `target=patroni` (or `system`)
  - Install the latest version of Patroni package
- Update PgDog
  - if `target=pgdog` (or `system`), and `pgdog_install: true`
  - Install `pgdog_version` and restart PgDog if the binary has changed
  - Ensure PgDog is running and accepts connections before updating the next node, even if the binary has not changed
- Update all system packages (includes PostgreSQL and Patroni)
  - if `target=system`
  - Update all system packages
  - Transfer etcd leadership to a healthy peer when the reboot target is a colocated etcd leader
- Start Services
  - Start Patroni service
  - Wait for Patroni port to become open on the host
  - Check that the Patroni is healthy
  - Check PostgreSQL is started and accepting connections
- Start read-only traffic
  - Disable `noloadbalance`, `nosync`, `nofailover` parameters in the patroni.yml
  - Reload patroni service
  - Make sure replica endpoint is available
  - Wait N minutes for caches to warm up after reboot
    - Note: variable `reboot_host_post_delay`
- Remove the APT pins unless `update_package_pins_keep` is `true`.
- Perform the same steps for the next replica server.

#### 3. UPDATE: Primary

- Set the APT pins on the primary, or clear existing pins when the package update has no pins.
- Switchover Patroni leader role
  - Note: Skipped for a single-node cluster.
  - Perform switchover of the leader for the Patroni cluster
  - Make sure that the Patroni is healthy and is a replica
    - Notes:
      - At this stage, the leader becomes a replica
      - the database downtime is ~5 seconds (write traffic)
- Stop read-only traffic
  - Enable `noloadbalance`, `nosync`, `nofailover` parameters in the patroni.yml
  - Reload patroni service
  - Make sure replica endpoint is unavailable
  - Wait for active transactions to complete
- Stop Services
  - Execute CHECKPOINT before stopping PostgreSQL
  - Stop Patroni service on the leader
- Update PostgreSQL
  - if `target` variable is not defined or `target=postgres`
  - Install the latest version of PostgreSQL packages
- Update Patroni
  - if `target=patroni` (or `system`)
  - Install the latest version of Patroni package
- Update PgDog
  - if `target=pgdog` (or `system`), and `pgdog_install: true`
  - Install `pgdog_version` and restart PgDog if the binary has changed
  - Ensure PgDog is running and accepts connections before updating the next node, even if the binary has not changed
- Update all system packages (includes PostgreSQL and Patroni)
  - if `target=system`
  - Update all system packages
- Start Services
  - Start Patroni service
  - Wait for Patroni port to become open on the host
  - Check that the Patroni is healthy
  - Check PostgreSQL is started and accepting connections
- Start read-only traffic
  - Disable `noloadbalance`, `nosync`, `nofailover` parameters in the patroni.yml
  - Reload patroni service
  - Make sure replica endpoint is available
- Remove the APT pins unless `update_package_pins_keep` is `true`.

#### 4. POST-UPDATE: Update extensions

For optional release-specific repairs, see [Extension maintenance](../extension_maintenance/README.md).

- Update extensions
  - Get the current Patroni Cluster Leader Node
  - Get a list of databases
  - Update extensions in each database
    - Get a list of old PostgreSQL extensions
    - Update old PostgreSQL extensions (if an update is required)
- Check the Patroni cluster state
- Check the current PostgreSQL version
- List the Patroni cluster members
- Update completed.

## Dependencies

This role depends on:

- `vitabaks.autobase.common` - Provides common variables and configurations
- `vitabaks.autobase.patroni` - Uses the `switchover` task
