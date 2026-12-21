# Autobase Automation: Ansible Collection

This repository contains the `vitabaks.autobase` Ansible Collection — part of the Autobase project for automating the PostgreSQL cluster lifecycle.

**Autobase for PostgreSQL®** automates the deployment and management of highly available PostgreSQL clusters in production environments. This solution is tailored for use on dedicated physical servers, virtual machines, and within both on-premises and cloud-based infrastructures.

For a detailed overview of cluster components, see the [Architecture](https://autobase.tech/docs/overview/architecture) page.

## Using this collection

To install the latest version of the collection from [Ansible Galaxy](https://galaxy.ansible.com/vitabaks/autobase), use the following:

```bash
ansible-galaxy collection install vitabaks.autobase
```

You can also install a specific version of the collection, for example, if you need to downgrade when something is broken in the latest version (please report an issue in this repository). Use the following syntax where `X.Y.Z` can be any [available version](https://galaxy.ansible.com/ui/repo/published/vitabaks/autobase/):

```bash
ansible-galaxy collection install vitabaks.autobase:X.Y.Z
```

You can also include it in a `requirements.yml` file and install it via `ansible-galaxy collection install -r requirements.yml` using the format:

```yaml
collections:
  - name: vitabaks.autobase
    version: 2.11.0
```

#### Use Autobase playbook

1. Prepare your inventory file

The [YAML inventory example](inventory.example.yml) defines four Patroni shards behind PgDog. For a single Patroni cluster, omit `shard_id` and use one bootstrap host in `master`. See [deploying and operating PgDog shards](roles/pgdog/README.md#deploy-a-sharded-cluster) for the group layout and maintenance commands.

2. Prepare your variables file

Refer to the default [variables](https://github.com/autobase-tech/autobase/blob/main/automation/roles/common/defaults/main.yml) for all configurable options. You can override them via group_vars, host_vars, or directly in your inventory.

3. Run the Autobase playbook

Execute it directly:

```bash
ansible-playbook -i inventory.yml vitabaks.autobase.deploy_pgcluster
```

Or include the playbook in your project by calling it from within an existing playbook:

```yaml
- name: Autobase
  hosts: all
  become: true
  become_user: root
  gather_facts: true
  any_errors_fatal: true

- name: Run Autobase playbook
  ansible.builtin.import_playbook: vitabaks.autobase.deploy_pgcluster
```

Tip: Start with `deploy_pgcluster` for initial provisioning, then use `config_pgcluster` for further configuration changes.

#### How to start from scratch

If you need to start from the very beginning, you can use the `remove_cluster` playbook.

Available variables:

- `remove_postgres`: stop the PostgreSQL service and remove data
- `remove_etcd`: stop the ETCD service and remove data
- `remove_consul`: stop the Consul service and remove data

⚠️ Caution: Only use this in non-production or when you’re absolutely sure.

## Internal Structure: Roles and Playbooks

Autobase adheres to a modular design separating atomic logic (roles) and orchestration logic (playbooks):

- **Roles** under `roles/` are designed to perform focused, reusable tasks (e.g., configuring Patroni, setting up firewall rules, installing extensions).  
  Most roles are not intended to be used standalone, but instead serve as building blocks.
- **Playbooks** under `playbooks/` implement orchestration logic — combining roles into coherent workflows such as deploying a cluster, upgrading PostgreSQL, or performing cleanup.  
  These playbooks represent full automation scenarios and manage host group coordination, conditions, and lifecycle sequencing.

## List of Playbooks

#### Infrastructure

- `cloud_resources` – Provision and configure cloud resources on AWS, GCP, Azure, DigitalOcean, and Hetzner Cloud. Note: also called by `deploy_pgcluster` when `cloud_provider` is defined.

#### Deployment

- `deploy_pgcluster` – Deploy a new highly available PostgreSQL cluster. This playbook also includes:
  - `etcd_cluster` – Provision and configure a new etcd cluster as the DCS (used if dcs_type: etcd).
  - `consul_cluster` – Provision and configure a new Consul cluster as the DCS (used if dcs_type: consul).
  - `balancers` – Deploy HAProxy for routing client traffic (used if with_haproxy_load_balancing: true).
  - `pgdog` – Deploy [PgDog](roles/pgdog/README.md) as a replacement for PgBouncer and HAProxy (used if pgdog_install: true). Optional and disabled by default; requires glibc 2.39+ (Debian 13, Ubuntu 24.04+, RHEL family 10).

#### Maintenance

- `config_pgcluster` – Reconfigure PostgreSQL cluster settings (users, databases, extensions, etc.) after the initial deployment.
- `stop_pgcluster` – Gracefully stop the entire Patroni cluster.
- `start_pgcluster` – Start the entire Patroni cluster.
- `restart_pgcluster` – Restart PostgreSQL in the entire cluster.
- `stop_pgnode` – Stop PostgreSQL on a specific Patroni node. Set the required `patroni_stop_node_name` to the Patroni node name.
- `start_pgnode` – Start PostgreSQL on a specific Patroni node. Set the required `patroni_start_node_name` to the Patroni node name.
- `restart_pgnode` – Restart PostgreSQL on a specific Patroni node. Set the required `patroni_restart_node_name` to the Patroni node name.
- `switchover_pgcluster` – Switch the Patroni leader role to a replica.
- `failover_pgcluster` – Promote the Patroni replica when there is no healthy Patroni leader.
- `reinit_pgcluster` – Rebuild a Patroni replica. Set the required `patroni_reinit_member_name` to the Patroni node name.
- `update_pgcluster` – Perform rolling updates of PostgreSQL or system packages with minimal downtime.
- `pg_upgrade` – Perform a major version in-place upgrade of PostgreSQL with minimal downtime.
  - `pg_upgrade_rollback` - Performs a rollback of a PostgreSQL upgrade (if possible).
- `pg_logical_upgrade` - Upgrades the target cluster and converting a physical replica into a logical replica.
  - `pg_logical_switchover` - Redirects PostgreSQL traffic from the source cluster to the target cluster with near-zero downtime.
  - `pg_logical_switchover_rollback` -  Switches PostgreSQL traffic back to the source cluster.
  - `pg_logical_replication_stop` - Clean up publications, subscriptions, and replication slots.
- `enable_backups` – Enable pgBackRest or WAL-G for an existing PostgreSQL cluster. If `cloud_backup_provider` is defined, the playbook can also provision S3 or other supported cloud backup storage.
- `backup_pgcluster` – Back up each selected shard, or the shard of the host set in `backup_pgcluster_target`. With a dedicated pgBackRest repository, the backup runs on the repository host.
- `backup_list` – Display the list of pgBackRest or WAL-G backups in text or JSON format.
- `restore_pgcluster` – Restore the current PostgreSQL cluster from a pgBackRest or WAL-G backup. Archiving is preserved by default; when cloning into an independent cluster, explicitly set `disable_archive_command: true` to prevent archiving to the source repository.

#### Scaling

- `add_node` – Add a new node to an existing cluster.

#### Removal

- `remove_node` – Remove a node from an existing cluster. Set the required `node_to_remove` to the node's `inventory_hostname` or `ansible_hostname`.
- `remove_cluster` – Remove the PostgreSQL cluster and, optionally, its DCS (etcd or Consul), including all data.

## Existing-primary peer authentication

Use this opt-in mode when adopting an existing, unsharded primary whose OS
`postgres` account already connects to database `postgres` locally by peer.
Verify that connection with `psql -X -w -h /var/run/postgresql -U postgres -d postgres`
as OS user `postgres` before deployment. Set `postgresql_exists: true` on the
original `master` host only. Set the following on every PostgreSQL member.

```yaml
patroni_existing_primary_peer_auth: true
patroni_superuser_password: ""
patroni_use_unix_socket: true
patroni_postgresql_use_pg_rewind: false
pgbouncer_install: false
postgresql_pg_hba:
  - { type: local, database: all, user: postgres, address: "", method: peer }
  # Append the remaining local and network rules required by this installation.
```

Autobase rewrites `pg_hba.conf`. Supply the complete site rules in inventory,
including any TCP restrictions. The first rule matching a local connection
by `postgres` to database `postgres` must use peer without options. TCP rules
and unrelated literal names may precede it. Put complex selectors after it
so the check can establish which rule applies. The default list uses trust.
Peer mode preserves the existing
superuser password verifier and skips default superuser passfile entries.
An explicit `postgresql_pgpass` list is still honored. Use a separate replication
role because Autobase manages its password.

Use the default `initdb` bootstrap method with the existing primary. Disable
standby-cluster mode, PgDog, Prometheus exporters and the PostgreSQL exporter.
Leave `postgresql_wal_dir` empty and `postgresql_users`, `postgresql_databases`,
`postgresql_schemas`, `postgresql_extensions` and `postgresql_privs` empty.
Both PgBouncer authentication paths require TCP superuser access.

This mode covers existing-primary deployment, adding a replica, switchover,
failover and reinitialization. Keep the flag enabled across calls. Stop,
restart, configuration, update, upgrade, rollback, logical migration and
restore playbooks require TCP superuser access and reject peer mode.
Other maintenance workflows are outside this feature's tested scope.
Turning the flag off does not provision TCP credentials.
