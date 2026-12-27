# Ansible Role: selinux

Configures SELinux on RHEL-based hosts (RHEL, Rocky Linux, AlmaLinux, Oracle Linux, CentOS Stream).

## Description

- Sets the SELinux mode (`enforcing` or `permissive`) when `selinux_state` is set.
- Labels the PostgreSQL data, WAL and log directories (`postgresql_db_t`, `postgresql_log_t`), including
  custom locations such as `/pgdata` and their parent directories that have no file context of their own.
- With `selinux_confine_services: true`, builds and loads an `autobase_<service>` policy module for each
  service on the host (see below). Without it, the services run as `unconfined_service_t` (or `initrc_t`),
  which SELinux does not restrict even in enforcing mode, and the haproxy and keepalived roles set
  `haproxy_t` and `keepalived_t` to permissive.
- Does nothing on hosts where SELinux is disabled or not available (Debian, Ubuntu).
- Never reboots. Enabling SELinux on a host where it is disabled requires a reboot and a relabel, which is left to the operator.

## Role Variables

| Variable | Default | Type | Description |
|----------|---------|------|-------------|
| selinux_state | "" | string | `enforcing`, `permissive`, or empty to leave the current mode unchanged. |
| selinux_policy | targeted | string | SELinux policy name. |
| selinux_confine_services | false | bool | Run the cluster services in their own SELinux domains (`autobase_*` policy modules). |
| selinux_policy_module_dir | /usr/share/selinux/autobase | path | Where the policy module sources are copied and built. |

## Domains

| Service | Domain | Module | Installed when |
|---------|--------|--------|----------------|
| Patroni | `patroni_t` | `autobase_patroni` | host in `postgres_cluster` |
| PostgreSQL | `postgresql_t` (base policy) | `autobase_patroni` | host in `postgres_cluster` |
| pgBackRest | `pgbackrest_t` | `autobase_pgbackrest` | `pgbackrest_install` |
| WAL-G | `walg_t` | `autobase_walg` | `wal_g_install` |
| PgBouncer | `pgbouncer_t` | `autobase_pgbouncer` | `pgbouncer_install` |
| PgDog | `pgdog_t` | `autobase_pgdog` | `pgdog_install` |
| etcd | `etcd_t` | `autobase_etcd` | host in `etcd_cluster`, `dcs_type: etcd` |
| Consul | `consul_t` | `autobase_consul` | host in `consul_instances`, `dcs_type: consul` |
| HAProxy | `haproxy_t` (base policy, enforcing) | `autobase_haproxy` | `with_haproxy_load_balancing` |
| confd | `confd_t` | `autobase_confd` | `with_haproxy_load_balancing`, `confd_install` |
| keepalived | `keepalived_t` (base policy, enforcing) | `autobase_keepalived` | HAProxy with `cluster_vip` |
| vip-manager | `vip_manager_t` | `autobase_vip_manager` | `cluster_vip` without HAProxy and PgDog |

pgBackRest and WAL-G change into their domain when PostgreSQL runs them as `archive_command`/`restore_command`,
when Patroni runs them to create a replica, and when systemd or cron start them. The role also assigns port types
for etcd (2379-2380 and `etcd_metrics_port`), PgBouncer (`pgbouncer_listen_port`) and the enabled `consul_ports` (TCP, plus DNS and
Serf LAN/WAN over UDP). Disabled Consul ports are ignored. Consul's binary, configuration, data, log and runtime
paths are labelled using their configured values, including custom locations.
On every PostgreSQL host with confinement enabled, it labels the `postgresql_port` of all cluster nodes as `postgresql_port_t` and
`patroni_restapi_port` as `http_port_t`, including non-default ports, independently of the selected pooler.
For PgDog it labels `pgdog_listen_port`, and the optional `pgdog_healthcheck_port` and `pgdog_openmetrics_port`,
as `pgdog_port_t`.
The Consul policy allows TCP health checks against PgDog when its module is installed.

When `tls_cert_generate` is enabled, `tls_dir`, `pgbouncer_tls_dir` and `pgdog_tls_dir` are labelled `cert_t`,
including custom locations, so that PostgreSQL, Patroni and the connection pooler can read the certificates.

PgDog's executable is labelled `pgdog_exec_t`, its configuration directory (including a custom `pgdog_conf_dir`)
is labelled `pgdog_etc_t`, and `two_phase_commit_wal_dir` from `pgdog_general_parameters` is labelled
`pgdog_var_lib_t`. PgDog reads its configuration and certificates, writes the two-phase commit WAL, connects to
PostgreSQL over TCP and logs to the journal; it has no access to PostgreSQL data files. The binary is relabelled
during installation and version updates, and the configuration, TLS and WAL files are relabelled before the
service starts or reloads. PgDog requires a RHEL 10 compatible host because its release binaries require
glibc 2.39 or newer.

## Enabling confinement on an existing cluster

Set `selinux_confine_services: true` in the cluster configuration. Run the following from the
`automation` directory with the full inventory and the same variables used for deployment.

```sh
ansible-playbook -i inventory.yml playbooks/config_pgcluster.yml --tags selinux
```

This includes managed etcd, Consul and load balancer hosts, even when they are separate from the
database nodes. A single-shard run skips dedicated infrastructure. The role applies labels to existing
files, including the executable in a custom `etcd_bin_dir`, and removes permissive exceptions for
managed HAProxy and keepalived domains. An error removing an exception fails the run.

Restart services one node at a time to enter their new domains. Preserve DCS quorum and restart
Patroni on replicas first. Check the process domains with `ps -eZ` and the exceptions with
`semanage permissive -l`.

## Notes

- The role does not restart services. Running processes keep their domain until they restart.
- PostgreSQL parents receive exact, non-recursive labels. Patroni reapplies the data and WAL labels
  after recreating directories. Both upgrade playbooks also relabel a recreated WAL directory before copying files.
- Only a local POSIX pgBackRest repository is labelled on the database host. Object storage prefixes
  and paths on remote repository hosts are excluded. Normal runs skip the recursive scan of an unchanged,
  correctly labelled repository root. An explicit `--tags selinux` run checks the whole repository.
- Policy modules are compiled on the host (`selinux-policy-devel`). Checksums of successfully installed sources
  are stored beside the modules; failed builds or loads are retried on the next run. Existing installations
  without a checksum record are rebuilt once. Unchanged, loaded modules are skipped.
- Service roles call `tasks_from: relabel` with the paths they install or create, so files that existed before
  the modules were loaded get their labels before the service starts.
- Service parent directories whose expected type is `default_t` receive an exact directory rule with `etc_t`,
  so the services can traverse custom roots such as `/pool`. Other existing rules are preserved. Relabelling
  a shared parent does not recurse through neighbouring directories.
- The pgBackRest lock directory (`/tmp/pgbackrest` or `lock-path`) is relabelled as well, because a directory
  created before the modules were loaded would block WAL archiving. `/tmp/pgbackrest` gets the right label even
  if an unconfined `pgbackrest` command creates it.
- `update_pgcluster.yml` relabels Patroni after a `pip` update, which replaces the labelled script.
- `pg_upgrade.yml` and `pg_logical_upgrade.yml` label the binaries and directories of the new PostgreSQL version
  before the upgrade, while the old version is still running.
- PgBouncer, PgDog, etcd, Consul and vip-manager may pass through `postgresql_db_t` directories, so their files can
  be on the PostgreSQL disk, for example in `/pgdata/pgdog/wal`. They cannot read the PostgreSQL data.
- Setting `selinux_confine_services` back to `false` does not unload the modules, so the services stay confined;
  only `haproxy_t` and `keepalived_t` become permissive again when their roles run. To stop enforcing the policy
  for a service, make its domain permissive, for example `semanage permissive -a pgbouncer_t`. `semodule -r` fails
  while local rules (`semanage port -l -C`, `semanage fcontext -l -C`) or other modules use the types of the module,
  so delete those first.
- PgBouncer relabels both binary locations and its configuration, log and TLS directories during deployment and
  `config_pgcluster.yml`, including runs tagged `pgbouncer_conf`. On an existing cluster, restart PgBouncer
  one node at a time after enabling confinement; a reload does not change the running process's domain.
- Not confined: Netdata and the Prometheus exporters have no policy module and keep running as
  `unconfined_service_t`.
- Not supported with confinement: pg_probackup and the Consul DNS forwarding (dnsmasq/systemd-resolved).
  The policy has no rules for them.
- Not tested: a dedicated pgBackRest repository host. The policy allows pgBackRest on the database servers to
  connect to it over SSH.
- The `SELinux (KVM)` workflow deploys clusters on virtual machines with SELinux enabled (etcd with HAProxy,
  keepalived and pgBackRest; Consul with vip-manager and WAL-G; PgDog with TLS, etcd and pgBackRest on Rocky Linux 10)
  and fails if a service runs outside its domain,
  if a file is mislabelled, if a service does not work, or if any denial was logged for the service domains.
  The PgDog variant checks reads and writes before and after switchover, reload/restart, TLS requirements,
  and the HTTP healthcheck and metrics endpoints, using custom paths and ports.
  It also uses a non-default Patroni REST API port; the Consul/WAL-G variant uses a non-default PostgreSQL port.
  Automatic PR and main-branch runs select one of the four supported scenarios at random. A manual run can
  select `all` (the default), `random`, or a specific scenario to reproduce a failure. The selected scenario
  is recorded in the workflow summary; a single automatic run does not cover all configurations.

## Tags

- `selinux`
- `selinux_contexts` (file contexts only)
- `selinux_policy` (policy module only)
