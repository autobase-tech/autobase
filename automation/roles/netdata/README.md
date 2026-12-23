# Ansible Role: netdata

Installs and configures [Netdata](https://github.com/netdata/netdata) using the official kickstart script.

## Role Variables

| Variable | Default | Description |
|---|---|---|
| netdata_install | true | Enable Netdata installation and configuration. |
| netdata_kickstart_url | `https://get.netdata.cloud/kickstart.sh` | URL to the Netdata kickstart installer script. |
| netdata_install_options | --stable-channel --disable-telemetry --dont-wait | Extra options passed to [kickstart.sh](https://learn.netdata.cloud/docs/netdata-agent/installation/linux/). |
| netdata_install_ignore_errors | true | Continue playbook even if Netdata installation/config fails. |
| netdata_postgresql_collector | true | Create the `netdata` PostgreSQL user and allow its local connections. |
| netdata_patroni_collector | true | Collect metrics from the local Patroni REST API. |
| netdata_pgdog_collector | true | Collect metrics from the built-in OpenMetrics endpoint when PgDog is enabled. |
| netdata_pgbackrest_collector | `{{ pgbackrest_install }}` | Collect backup metrics from pgbackrest_exporter. |
| netdata_pgbackrest_collector_options | `{}` | Override pgBackRest job options, such as `url`, `tls_ca`, `username`, or `password`. |
| netdata_pgbouncer_collector | `{{ pgbouncer_install }}` | Configure the PgBouncer collector when `pgbouncer_install` is enabled. |
| netdata_pgbouncer_stats_user | `{{ patroni_superuser_username }}` | Existing database user used to collect PgBouncer statistics. Automatically added to PgBouncer's `stats_users`. |
| netdata_pgbouncer_stats_password | Managed superuser password or `""` | Password for the PgBouncer statistics user. |
| netdata_conf.web_default_port | "19999" | Port for the Netdata web UI. |
| netdata_conf.web_bind_to | "*" | Address to bind the Netdata web server. |
| netdata_conf.db_mode | "dbengine" | Storage mode: dbengine, ram, none. |
| netdata_conf.dbengine_page_cache_size | "64MiB" | In-memory page cache size. |
| netdata_conf.dbengine_tier_0_retention_size | "1024MiB" | Tier 0 retention size (per-second data). |
| netdata_conf.dbengine_tier_0_retention_time | "14d" | Tier 0 retention time. |
| netdata_conf.dbengine_tier_1_retention_size | "1024MiB" | Tier 1 retention size (per-minute data). |
| netdata_conf.dbengine_tier_1_retention_time | "3mo" | Tier 1 retention time. |
| netdata_conf.dbengine_tier_2_retention_size | "1024MiB" | Tier 2 retention size (per-hour data). |
| netdata_conf.dbengine_tier_2_retention_time | "1y" | Tier 2 retention time. |

## PostgreSQL monitoring

Netdata [discovers PostgreSQL](https://learn.netdata.cloud/docs/collecting-metrics/collectors/databases/postgresql) automatically. It connects to the Unix socket in `/var/run/postgresql` on port 5432 as the `netdata` user. Autobase creates this user on the primary without a password, grants it the `pg_monitor` role and adds a `peer` rule to the default `postgresql_pg_hba`. Only the `netdata` OS user can use this login.

With a custom `postgresql_pg_hba`, add the rule yourself, before the general `local` rule:

```yaml
- { type: "local", database: "all", user: "netdata", address: "", method: "peer" }
```

On an existing cluster, apply the configuration with `config_pgcluster.yml --tags pg_hba,netdata_postgresql`. Netdata is restarted on all nodes when the user is created. A standby cluster is read-only and receives the user from the source cluster.

If you use another port or socket directory, define the connection in `/etc/netdata/go.d/postgres.conf`. Setting `netdata_postgresql_collector: false` leaves an existing user in place.

## PgBouncer monitoring

When both Netdata and PgBouncer are enabled, the role writes `/etc/netdata/go.d/pgbouncer.conf` and notifies a handler to restart Netdata when the configuration changes. Each PgBouncer process gets a separate job (`pgbouncer`, `pgbouncer-2`, etc.) connected through its Unix socket using `pgbouncer_listen_port`. Unix socket connections also work when PgBouncer requires TLS for TCP clients.

By default the collector uses the generated or supplied Patroni superuser password. With `patroni_superuser_password: "none"`, Autobase disables the PgBouncer collector and removes its configuration unless you supply monitoring credentials. The PostgreSQL collector works independently.

To use a dedicated account with read-only access to the PgBouncer console, create a PostgreSQL login through `postgresql_users` and set `netdata_pgbouncer_stats_user` and `netdata_pgbouncer_stats_password` to its credentials. With `pgbouncer_auth_user: false`, the normal PgBouncer configuration step includes that account in `userlist.txt`.

The collector configuration is owned by `root:netdata` with mode `0640`, and its contents are hidden from Ansible logs. Setting `netdata_pgbouncer_collector: false` or `pgbouncer_install: false` removes the configuration when the Netdata role runs.

Use `--tags pgbouncer,netdata_pgbouncer` with `deploy_pgcluster.yml` or `config_pgcluster.yml` to update PgBouncer and its collector jobs together. The `netdata_pgbouncer` tag only manages the collector configuration; installation and general Netdata configuration use the `netdata` tag. The restart handler runs once after configuration changes.

## PgDog monitoring

PgDog's built-in OpenMetrics endpoint defaults to port 9090. When PgDog and Netdata are enabled, Autobase configures Netdata to scrape it. Set `netdata_pgdog_collector: false` to disable the collector or `pgdog_openmetrics_port: ""` to disable the endpoint.

With the default `pgdog_` metric prefix, the profile shows connected clients and seven charts per backend pool covering queued clients, wait time, backend connections, query rate, transaction rate, query duration and errors. A custom metric prefix uses Netdata's generic charts.

On an existing cluster, apply the configuration with `config_pgcluster.yml --tags pgdog,netdata_pgdog`. If the metrics listener is newly enabled or its address or port changed, PgDog reads the new settings on its next restart.

## Patroni monitoring

Netdata's [Prometheus collector](https://learn.netdata.cloud/docs/collecting-metrics/collectors/applications/prometheus-endpoint) reads Patroni's built-in [`/metrics`](https://patroni.readthedocs.io/en/latest/rest_api.html#monitoring-endpoint) on each database node. The job uses the configured REST API address, port and protocol, and verifies HTTPS with the Patroni CA when configured.

The chart profile groups metrics into six charts per Patroni member covering role, PostgreSQL availability, DCS status, maintenance, replication and WAL positions.

## pgBackRest monitoring

With Netdata and pgBackRest enabled, Autobase installs `pgbackrest_exporter` on each database node. The exporter uses `prometheus_exporters_listen_addr`. Netdata connects using that address and uses loopback for a wildcard bind. The job samples exporter, stanza and repository status, plus the age, duration, size and checksum error status of the latest backups. Nodes report the backups visible in their configured repositories. With per-node repositories, replicas may have no recent local backups. These jobs provide charts. Backup alert thresholds depend on your backup schedule.

For an exporter protected with `prometheus_exporters_web_config`, pass the scraper credentials and any custom CA through `netdata_pgbackrest_collector_options`. The job uses HTTPS when the exporter specifies a TLS certificate and trusts the Autobase CA when the exporter uses the Autobase certificate.

`enable_backups.yml` configures the pgBackRest job when enabling backups. Use `config_pgcluster.yml --tags netdata_pgbackrest` to update the job on an existing cluster. Include the `prometheus_exporters` tag to apply changes to the exporter service as well.

The profile groups backup types into dimensions. A stanza with one repository and a completed full backup has seven charts. Each additional repository gets its own status, backup age and backup duration charts.

Netdata loads the profiles from `/etc/netdata/go.d/prometheus.profiles/` when the corresponding collectors are enabled. The profiles suppress automatic charts for their metric prefixes. Netdata continues collecting the metrics selected by the jobs.

## Dependencies

This role depends on:
- `vitabaks.autobase.common` - Provides common variables and configurations
