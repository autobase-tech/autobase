# Ansible Role: deploy_finish

Auxiliary role that prints PostgreSQL cluster information and connection details at the end of a playbook run.

## What it prints
- PostgreSQL users list
- PostgreSQL databases list
- Patroni cluster status (patronictl list)
- Connection endpoints depending on environment:
  - etcd + cluster_vip (with/without HAProxy)
  - etcd without VIP (HAProxy or direct PostgreSQL, with optional PgBouncer)
  - Consul-based DNS names
  - Cloud load balancers (AWS NLB, GCP, Azure, DigitalOcean, Hetzner)

For direct access to PgDog, `Connection info` includes a `pgdog` URI listing all PgDog nodes with `target_session_attrs=any` and `connect_timeout=3`. With PostgreSQL 16 or newer configured, the URI also includes `load_balance_hosts=random`, which requires libpq 16 or newer.

For legacy direct connections, `Connection info` includes multi-host libpq URIs named `primary` and `replica`, with [`target_session_attrs=primary` and `standby`](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-TARGET-SESSION-ATTRS). These URIs use the PgBouncer port when installed or the PostgreSQL port otherwise, and require libpq 14 or newer. The `replica` URI includes `load_balance_hosts=random` when PostgreSQL 16 or newer is configured.

## Dependencies

This role depends on:
- `vitabaks.autobase.common` - Provides common variables and configurations
