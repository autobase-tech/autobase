# Extension maintenance

The `update_pgcluster` and `pg_upgrade` extension tasks can run release-specific
maintenance on each database before generic extension updates. The default list
is empty. Only enable this during a drained maintenance window.

```yaml
update_extensions: true
postgresql_extension_maintenance_rules: ["postgis:6173"]
```

Before the rollout, stop application access to the affected databases and
prevent reconnects, including through pools. Keep traffic off until every
check passes. The role rejects other client backends in the target database
on every shard member. It neither manages external traffic nor kills sessions.
For a binary-only extension rollout, use the existing `update_pgcluster`
playbook with `target: postgres` and set `postgresql_packages` to the required
extension packages for the installed PostgreSQL major version on all members. A switchover by itself cannot refresh every backend. The role
opens fresh connections and does not request another restart.

## PostGIS 6173

[The release notes](https://github.com/postgis/postgis/blob/3.7.1/NEWS#L8-L14)
call for rebuilding affected geography indexes. The first fixed patch levels
are 3.5.8, 3.6.5 and 3.7.1. Unknown branches, prerelease versions, downgrades and
unfixed targets stop for review. The rule requires PostgreSQL 12 or later and
PostGIS installed in a trusted `public` schema. It supports single-key GiST
indexes on stored geography points and direct geometry-to-geography casts on
ordinary tables. Review other expressions, stored non-points, partial or
partitioned indexes, SP-GiST and BRIN separately. Unsupported cases stop before
the extension update. The rule never rewrites application data.

The plan logs each index before changes. Budget for blocking `REINDEX` and
per-index table scans. The primary uses one transaction per database for the
extension update, repairs, verification and receipts. A lock wait exceeding
five seconds aborts this transaction. The role compares index and sequential scans at
both poles and the equatorial antimeridian. These probes supplement the
repair and do not prove that every key is correct.

The only repair state is a private table, `autobase_maintenance.index_repairs`,
owned by the existing PostgreSQL maintenance account. The role grants no
application permissions and rejects unexpected owners or grants. A receipt
binds the fix to the cluster, database, table and index identities, physical
index file and definition. Existing populated indexes without matching proof
are rebuilt once, even at the target version. An empty table only needs
verification. A probe mismatch forces repair even with a receipt.

If verification fails, keep clients drained and retry extension maintenance.
After a completed package rollout, use the `update-extensions` tag of
`update_pgcluster` to repeat just the extension phase.
Physical replicas wait for WAL replay and verify the primary's receipts and
query results in read-only sessions. A subsequent attempt rechecks replicas
even after a successful primary commit. No repair command runs on a replica.
