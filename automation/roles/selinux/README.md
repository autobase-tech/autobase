# Ansible Role: selinux

## Description

This role configures SELinux on RHEL-based hosts where SELinux is already enabled.

By default, the role leaves the host mode unchanged and labels PostgreSQL data and WAL directories (`postgresql_db_t`) and log directories (`postgresql_log_t`). It labels shared parent directories without recursing into neighbouring directories.

## Role Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `selinux_state` | `""` | Set the host mode to `enforcing` or `permissive`. An empty value preserves the current mode. |
| `selinux_policy` | `targeted` | Policy to use when setting the host mode. |
| `selinux_confine_services` | `false` | Build and load policy modules for the services selected on each host. |
| `selinux_policy_module_dir` | `/usr/share/selinux/autobase` | Directory for policy sources and compiled modules on the managed host. |

## Usage

To enforce SELinux policy and confine cluster services, set both variables in the cluster configuration.

```yaml
selinux_state: enforcing
selinux_confine_services: true
```

These settings are independent. Enabling service confinement alone leaves a permissive host in
permissive mode. Setting the host to enforcing alone does not install the Autobase policy modules.

## Domains

With `selinux_confine_services: true`, the role selects modules by inventory group and service settings.
It skips the build when the module is already loaded and its sources are unchanged.

| Service | Domain | Module | Inventory group | Additional conditions |
|---------|--------|--------|-----------------|-----------------------|
| Patroni | `patroni_t` | `autobase_patroni` | `postgres_cluster` | — |
| PostgreSQL | `postgresql_t` (base policy) | `autobase_patroni` | `postgres_cluster` | — |
| pgBackRest | `pgbackrest_t` | `autobase_pgbackrest` | `postgres_cluster` | `pgbackrest_install` |
| WAL-G | `walg_t` | `autobase_walg` | `postgres_cluster` | `wal_g_install` |
| PgBouncer | `pgbouncer_t` | `autobase_pgbouncer` | `postgres_cluster` | `pgbouncer_install` |
| [PgDog](../pgdog/README.md#operations) | `pgdog_t` | `autobase_pgdog` | `postgres_cluster` | `pgdog_install` |
| vip-manager | `vip_manager_t` | `autobase_vip_manager` | `postgres_cluster` | `cluster_vip` set, HAProxy and PgDog disabled |
| etcd | `etcd_t` | `autobase_etcd` | `etcd_cluster` | `dcs_type: etcd`, `dcs_exists: false` |
| Consul | `consul_t` | `autobase_consul` | `consul_instances` | `dcs_type: consul` |
| HAProxy | `haproxy_t` (base policy) | `autobase_haproxy` | `balancers` | `with_haproxy_load_balancing` |
| confd | `confd_t` | `autobase_confd` | `balancers` | HAProxy enabled, `confd_install`, `dcs_type: etcd` |
| keepalived | `keepalived_t` (base policy) | `autobase_keepalived` | `balancers` | HAProxy enabled, `cluster_vip` set |

The role labels configured service paths and ports, including custom PostgreSQL and Patroni ports.
When `tls_cert_generate` is enabled, it labels the certificate directories for PostgreSQL and enabled
poolers as `cert_t`. On HAProxy hosts, it enables `haproxy_connect_any` persistently and removes
permissive exceptions for the managed HAProxy and keepalived domains.

## Existing clusters

Set `selinux_confine_services: true` and run the following command from the `automation` directory.
Use the full inventory and the same variable files as for deployment.

```sh
ansible-playbook -i inventory.yml playbooks/config_pgcluster.yml --tags selinux
```

This includes dedicated DCS and load balancer hosts unless you select a single shard.
For pgBackRest, this run recursively checks the entire local POSIX repository. Allow extra time for
large repositories. The role skips object storage prefixes and paths on remote repository hosts.

The role does not restart services. Running processes enter their new domains on restart.
Restart services one node at a time. Preserve DCS quorum and restart Patroni on replicas first.
Verify the host mode with `getenforce`, process domains with `ps -eZ` and exceptions with `semanage permissive -l`.

## Limitations

- Autobase provides no policy modules for Netdata or Prometheus exporters.
- Service confinement does not support pg_probackup or Consul DNS forwarding via dnsmasq or systemd-resolved.
- The pgBackRest policy allows SSH connections to a dedicated repository host. This setup is untested.

The [SELinux KVM workflow](../../../.github/workflows/selinux_kvm.yml) checks service domains, file labels and access denials on Rocky Linux.
Select `all` in a manual run to test every supported scenario.

## Disabling confinement

Setting `selinux_confine_services: false` does not unload installed modules or undo file and port labels.
Previously confined services can remain confined. With this setting, the HAProxy and keepalived roles
set their own domains to permissive when those roles run. To stop enforcing the policy for another
service, make its domain permissive, for example `semanage permissive -a pgbouncer_t`.

## Tags

- `selinux` runs the full SELinux configuration, including host mode and service domain settings.
- `selinux_policy` builds and loads service modules and registers port and file context rules.
- `selinux_contexts` registers PostgreSQL file context rules and applies file labels on database hosts.
