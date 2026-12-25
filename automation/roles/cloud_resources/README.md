# Ansible Role: cloud_resources

Provision the PostgreSQL cluster infrastructure in public clouds (AWS, GCP, Azure, DigitalOcean, Hetzner). The role can:

- Create/delete servers (count, size, image, region), distributed across availability zones (AWS, GCP, Azure)
- Configure private networking/VPC/VNet and firewalls/Security Groups
- Optionally create Load Balancers (AWS NLB, GCP TCP Proxy or internal passthrough NLB for PgDog, Azure LB, DigitalOcean LB, Hetzner LB)
- Optionally create object storage for backups (S3/GCS/Azure Blob/Spaces/Hetzner Object Storage)
- Generate in-memory inventory (postgres_cluster, master/replica, etcd_cluster/consul_instances).

New PostgreSQL VMs default to their cloud server names when those names are valid hostname labels. An explicit inventory `hostname` takes precedence. Existing VMs retain their system hostnames so their Patroni and DCS member names are preserved.

## Requirements

- Collections on control host:
  - amazon.aws, community.aws
  - google.cloud
  - azure.azcollection
  - community.digitalocean
  - hetzner.hcloud
- Credentials via environment variables:
  - AWS: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (and `AWS_SESSION_TOKEN` for temporary credentials); see also `aws_assume_role_arn`
  - GCP: `GCP_SERVICE_ACCOUNT_CONTENTS` (JSON or base64)
  - Azure: `AZURE_SUBSCRIPTION_ID`, `AZURE_CLIENT_ID`, `AZURE_SECRET`, `AZURE_TENANT`
  - DigitalOcean: `DO_API_TOKEN`
  - Hetzner: `HCLOUD_API_TOKEN`

Collection versions are specified in [requirements.yml](../../requirements.yml).

## Variables

The zone placement variables apply to AWS, GCP and Azure; see [Availability zones](#availability-zones) for placement rules and examples.

| Variable | Type | Default | Description |
|---------|------|---------|-------------|
| cloud_provider | string | "" | Specifies the Cloud provider for server creation. Available options: 'aws', 'gcp', 'azure', 'digitalocean', 'hetzner' |
| cloud_backup_provider | string | cloud_provider | Specifies the Cloud provider for backup storage independently of the server provider. |
| cloud_provider_tags | dict | Managed: autobase | Custom tags for supported resources; see [Custom resource tags](#custom-resource-tags). |
| cloud_backup_provider_tags | dict | cloud_provider_tags | Tags for backup storage resources. An explicit dictionary replaces the inherited tags. |
| state | string | present | present to create, absent to delete |
| server_count | int | `3` | Number of servers per shard with automatic placement. |
| shards_count | int | `1` | Set above `1` for automatic shard placement with PgDog |
| server_shards | dict | `{}` | Complete map of VM names to their shard IDs and bootstrap roles. Takes precedence over automatic placement |
| server_name | string | `cluster_name` with automatic sharding, otherwise `{{ cluster_name }}-pgnode` | Prefix for generated VM names |
| server_type | string | "" | Instance/VM size (required) |
| server_image | string | "" | OS image. For Azure, use variables 'azure_vm_image_offer', 'azure_vm_image_publisher', 'azure_vm_image_sku', 'azure_vm_image_version' instead of 'server_image' variable |
| server_location | string | "" | Region/zone (required) |
| server_network | string | "" | Existing network/subnet/VPC. If provided, the server will be added to this network (needs to be created beforehand) |
| server_spot | bool | false | Spot/preemptible where supported. Applicable for AWS, GCP, Azure |
| server_public_ip | bool | true | Assign public IPs to servers |
| server_zones_count | int | 3 | Required number of zones to select. Set to `1` for single-zone placement. AWS, GCP and Azure only. |
| server_zones | list | [] | Preferred zones in priority order. If empty, zones are selected automatically. AWS, GCP and Azure only. |
| server_placement | dict | {} | Explicit zone overrides for new servers, keyed by server name. AWS, GCP and Azure only. |
| volume_type | string | "" | Data disk type. Set to `local` to use the system disk and skip creating an external data disk. Defaults: 'gp3' for AWS, 'pd-ssd' for GCP, 'StandardSSD_LRS' for Azure |
| volume_size | int | 100 | Data disk size (GB). Set to `0` to use the system disk; this is equivalent to `volume_type: local` |
| system_volume_type | string | "" | System disk type. Defaults: 'gp3' for AWS, 'pd-ssd' for GCP, 'StandardSSD_LRS' for Azure |
| system_volume_size | int | 100 | System disk size (GB) |
| ssh_key_name | string | "" | Name of an SSH key to use from the cloud. If not provided, all available keys will be added (DigitalOcean, Hetzner) |
| ssh_key_content | string | "" | If provided, the public key content will be added to the cloud (directly to the server for GCP) |
| cloud_firewall | bool | true | Manage firewall/Security Groups |
| ssh_public_access | bool | true | Allow public ssh access (required for deployment from the public network). Applicable if server_public_ip is set to true |
| ssh_public_allowed_ips | string | "" | Comma-separated CIDRs for SSH (empty = 0.0.0.0/0,::/0) |
| netdata_public_access | bool | false | Allow public Netdata (if 'netdata_install' is 'true') |
| netdata_public_allowed_ips | string | "" | Comma-separated CIDRs for Netdata |
| database_public_access | bool | false | Allow public DB access |
| database_public_allowed_ips | string | "" | Comma-separated CIDRs for DB |
| prometheus_allowed_ips | string | "" | Comma-separated CIDRs of Prometheus servers outside of the cluster network, allowed to scrape the metrics endpoints (exporters and Patroni). The cluster network is always allowed |
| cloud_load_balancer | bool | true | Create cloud Load Balancers (master switch) |
| cloud_load_balancer_replica | bool | true | Create a Load Balancer for all replicas; ignored with PgDog |
| cloud_load_balancer_replica_sync | bool | false | Create a Load Balancer for synchronous replicas (requires synchronous_mode); ignored with PgDog |
| cloud_load_balancer_replica_async | bool | false | Create a Load Balancer for asynchronous replicas (requires synchronous_mode); ignored with PgDog |
| aws_nlb_client_routing_policy | string | availability_zone_affinity | NLB DNS client routing policy: `availability_zone_affinity`, `partial_availability_zone_affinity` or `any_availability_zone` |
| aws_nlb_cross_zone | bool | true | Cross-zone load balancing for the primary and PgDog NLBs |
| aws_nlb_replica_cross_zone | bool | false | Cross-zone load balancing for replica NLBs (replica, sync, async) |
| aws_nlb_preserve_client_ip | bool | `true` with `database_public_access: true` and non-empty `database_public_allowed_ips`, otherwise `false` | Pass client IP addresses to the servers (all NLBs); see [AWS Network Load Balancer](#aws-network-load-balancer) |
| cloud_backup_storage_id | string | "" | Stable, globally unique backup storage ID. Adds a deterministic suffix to generated bucket and Azure Storage Account names; see [Backup storage names](#backup-storage-names). |
| cloud_backup_storage_suffix | string | First 12 hex characters of SHA-256 of the ID, or empty | Optional explicit suffix for generated names. |
| cloud_backup_bucket_name | string | Generated bucket name | Optional common name for S3, GCS, Spaces and Hetzner buckets. Provider-specific names override it. |
| cloud_backup_azure_account_name | string | Generated Azure Storage Account name | Optional common Azure account name. `azure_blob_storage_account_name` overrides it. |
| aws_s3_bucket_create | bool | true | Create S3 bucket (if 'pgbackrest_install' or 'wal_g_install' is 'true') |
| aws_s3_bucket_name | string | {{ cluster_name }}-backup | Bucket name |
| aws_s3_bucket_region | string | {{ server_location }} | Bucket region |
| aws_s3_bucket_object_lock_enabled | bool | false | Enable S3 Object Lock |
| aws_s3_bucket_encryption | string | AES256 | Server-side encryption ("AES256","aws:kms") |
| aws_s3_bucket_block_public_acls | bool | true | BlockPublicAcls |
| aws_s3_bucket_ignore_public_acls | bool | true | IgnorePublicAcls |
| aws_s3_bucket_absent | bool | false | Allow delete bucket on state=absent |
| gcp_bucket_create | bool | true | Create GCS bucket (if 'pgbackrest_install' or 'wal_g_install' is 'true') |
| gcp_bucket_name | string | {{ cluster_name }}-backup | Storage bucket name |
| gcp_bucket_storage_class | string | MULTI_REGIONAL | Storage bucket class |
| gcp_bucket_default_object_acl | string | projectPrivate | Default object ACL |
| gcp_bucket_absent | bool | false | Allow delete bucket on state=absent |
| azure_blob_storage_create | bool | true | Create Azure Blob container (if 'pgbackrest_install' or 'wal_g_install' is 'true') |
| azure_backup_location | string | {{ server_location }} | Azure region for backup storage. Can differ from the server region. |
| azure_blob_storage_name | string | {{ cluster_name }}-backup | Name of a blob container within the storage account |
| azure_blob_storage_blob_type | string | block | Type of blob object. Values include: block, page |
| azure_blob_storage_account_name | string | {{ cluster_name }} | Storage account name. Must be between 3 and 24 characters in length and use numbers and lower-case letters only |
| azure_blob_storage_account_type | string | Standard_RAGRS | Type of storage account. Values include: Standard_LRS, Standard_GRS, Standard_RAGRS, Standard_ZRS, Standard_RAGZRS, Standard_GZRS, Premium_LRS, Premium_ZRS |
| azure_blob_storage_account_kind | string | StorageV2 | The kind of storage. Values include: StorageV2, BlockBlobStorage, FileStorage |
| azure_blob_storage_account_access_tier | string | Hot | The access tier for blob data in this storage account |
| azure_blob_storage_account_public_network_access | string | Enabled | Allow public network access to Storage Account to create Blob Storage container |
| azure_blob_storage_account_allow_blob_public_access | bool | false | Allow anonymous blob access |
| azure_blob_storage_absent | bool | false | Allow delete Azure Blob Storage on state=absent |
| digital_ocean_spaces_create | bool | true | Create Spaces bucket (if 'pgbackrest_install' or 'wal_g_install' is 'true') |
| digital_ocean_spaces_name | string | {{ cluster_name }}-backup | Spaces name |
| digital_ocean_spaces_region | string | nyc3 | Spaces region |
| digital_ocean_spaces_absent | bool | false | Allow delete Spaces on state=absent |
| hetzner_object_storage_create | bool | true | Create Hetzner Object Storage (if 'pgbackrest_install' or 'wal_g_install' is 'true') |
| hetzner_object_storage_name | string | {{ cluster_name }}-backup | Bucket name |
| hetzner_object_storage_region | string | {{ server_location }} | Region |
| hetzner_object_storage_endpoint | string | https://{{ hetzner_object_storage_region }}.your-objectstorage.com | S3 endpoint |
| hetzner_object_storage_access_key | string | "" | Object Storage ACCESS KEY (required) |
| hetzner_object_storage_secret_key | string | "" | Object Storage SECRET KEY (required) |
| hetzner_object_storage_absent | bool | false | Allow delete Object Storage on state=absent |

Set `cloud_backup_provider` when backup storage should be provisioned in a different cloud than the database servers. In that case, also provide the credentials and region-related variables required by the selected backup provider (for example, `azure_backup_location` for Azure). The `server_location` value continues to describe the server provider and is not translated between clouds.

### Backup storage names

For a new backup storage, set a persistent, globally unique `cloud_backup_storage_id`, for example a UUID generated once with `uuidgen`:

```yaml
# group_vars/all.yml, or all.vars in inventory
cluster_name: postgres-cluster-01
cloud_backup_storage_id: "8bc4111e-8a6d-4b1a-a3db-1ab9d2c6e705"
```

The ID must be available to both `localhost` (which provisions storage) and the PostgreSQL/backup hosts.
Setting it only in `group_vars/postgres_cluster.yml` is insufficient. Use a different ID for each independent backup storage.
Platform integrations should persist the ID before the first deployment attempt and pass it to every subsequent Ansible operation.
They can also pin `cloud_backup_storage_suffix`, `cloud_backup_bucket_name` and `cloud_backup_azure_account_name`
in the same variables. Explicit common names are used by provisioning and standalone pgBackRest/WAL-G configuration;
provider-specific names and backup-tool settings still take precedence. UI integrations can display the pinned names
without reproducing the generation algorithm. Changing the ID alone does not change an explicitly pinned name.

When the ID is non-empty, the first 12 hexadecimal characters of its SHA-256 hash form a deterministic suffix:

- AWS S3, GCS, DigitalOcean Spaces and Hetzner Object Storage use `<cluster-prefix>-backup-<suffix>`.
  The cluster prefix is converted to lowercase, characters other than `a-z0-9` are replaced with a hyphen,
  and leading/trailing hyphens are removed. The prefix is limited to 43 characters so the full name fits within 63 characters.
- Azure Storage Accounts use `<account-prefix><suffix>`. The prefix contains only lowercase letters and numbers
  and is limited to 12 characters, keeping the full name within 24 characters. The Blob container name is unchanged.
- If normalization leaves an empty prefix, `postgres` is used.

Without an ID, all generated names retain their previous behavior, as shown in the variable table above.
Explicit provider names (`aws_s3_bucket_name`, `gcp_bucket_name`, `digital_ocean_spaces_name`,
`hetzner_object_storage_name`, `azure_blob_storage_account_name`) still take precedence.
pgBackRest and WAL-G use the same generated names even when run without `cloud_resources`.

When relying on generated defaults, keep the ID and cluster name unchanged for the lifetime of the backup storage, including retries, configuration changes,
scaling and deletion. Adding or changing the ID for an existing storage changes its generated name; it does not migrate backups.
Keep the ID empty for existing installations, or explicitly pin their current storage names before setting it.
The suffix reduces accidental collisions but does not guarantee that a name is available globally.

### Provider-specific variables

| Provider | Variable | Type | Default | Description |
|----------|----------|------|---------|-------------|
| AWS | aws_subnet_ids | list | [] | Subnets for servers in a custom VPC, one per Availability Zone (a list or a comma-separated string). Required for multi-AZ in a custom VPC. If specified, `server_network` is ignored. |
| AWS | aws_security_group_ids | list | [] | Additional Security Group IDs to attach to AWS EC2 instances. |
| AWS | aws_ec2_spot_instance | string | "" | Fallback for `server_spot`. |
| AWS | aws_ebs_encrypted | bool | true | Encrypt AWS EBS system and data volumes. |
| AWS | aws_ec2_imds_v2_required | bool | true | Require IMDSv2 (session tokens) for the instance metadata service on new EC2 instances (IMDSv1 disabled). Not applied to Spot instances. |
| AWS | aws_ebs_kms_key_id | string | "" | Customer-managed AWS KMS key ID or ARN for EBS encryption. If empty, AWS uses the default EBS encryption key. |
| AWS | aws_ec2_instance_profile | string | "" | ARN or name of an existing IAM instance profile to attach to new EC2 instances. Existing instances are not changed. Requires `iam:PassRole` on its role; a name instead of an ARN also requires `iam:GetInstanceProfile`. |
| AWS | aws_assume_role_arn | string | "" | ARN of an IAM role to assume for the EC2 instances, security groups, key pairs and load balancers, for example to manage them in another AWS account. The credentials from the environment must be allowed `sts:AssumeRole` on this role, and its trust policy must allow them. Also used for the S3 backup bucket (`aws_s3_bucket_create`, `aws_s3_bucket_absent`). |
| GCP | gcp_project | string | "" | Falls back to `project_id` from the service account credentials. |
| GCP | gcp_subnetwork | string | "" | Name of a private subnetwork in `server_network` and the selected region. Defaults to the existing VMs' subnetwork, or the only private subnetwork in the region. Required when multiple private subnetworks exist and there are no existing VMs. |
| GCP | gcp_compute_instance_preemptible | bool | false | Fallback for `server_spot`. |
| GCP | gcp_compute_health_check_interval_sec | int | "provider default" | Interval tuning for health checks. |
| GCP | gcp_compute_health_check_check_timeout_sec | int | "provider default" | Timeout tuning for health checks. |
| GCP | gcp_compute_health_check_unhealthy_threshold | int | "provider default" | Unhealthy threshold tuning for health checks. |
| GCP | gcp_compute_health_check_healthy_threshold | int | "provider default" | Healthy threshold tuning for health checks. |
| GCP | gcp_compute_backend_service_timeout_sec | int | "provider default" | Backend service timeout tuning. |
| GCP | gcp_compute_backend_service_log_enable | bool | false | Enables backend service logging. |
| DigitalOcean | digital_ocean_vpc_name | string | "" | Custom VPC name if creating one. |
| DigitalOcean | digital_ocean_load_balancer_size | string | "lb-medium" | Default for `server_location` values `ams2`, `nyc2`, `sfo1`. |
| DigitalOcean | digital_ocean_load_balancer_size_unit | int | 3 | Default when `server_location` is not in `['ams2', 'nyc2', 'sfo1']`. |
| DigitalOcean | digital_ocean_load_balancer_port | int | `pgbouncer_listen_port` | Load balancer port. |
| DigitalOcean | digital_ocean_load_balancer_target_port | int | `pgbouncer_listen_port` | Target port for the load balancer. |
| Azure | azure_resource_group | string | "" | Resource group name. |
| Azure | azure_virtual_network | string | postgres-cluster-network | VNet name. |
| Azure | azure_subnet | string | postgres-cluster-subnet | Subnet name. |
| Azure | azure_virtual_network_prefix | string | 10.0.0.0/16 | VNet CIDR. |
| Azure | azure_subnet_prefix | string | 10.0.1.0/24 | Subnet CIDR. |
| Azure | azure_admin_username | string | azureadmin | Administrative username for the VM. |
| Azure | azure_vm_image_offer | string | "" | Image offer. |
| Azure | azure_vm_image_publisher | string | "" | Image publisher. |
| Azure | azure_vm_image_sku | string | "" | Image SKU. |
| Azure | azure_vm_image_version | string | "" | Image version. |
| Hetzner | hetzner_load_balancer_type | string | lb21 | Load balancer type. |
| Hetzner | hetzner_placement_group | bool | true | Place servers in a spread placement group per shard or unsharded cluster. Maximum 10 servers per group. |
| Hetzner | hcloud_network_name | string | postgres-cluster-network-<zone> | Network name if creating one. |
| Hetzner | hcloud_network_ip_range | string | 10.0.0.0/16 | Network CIDR. |
| Hetzner | hcloud_subnetwork_ip_range | string | 10.0.1.0/24 | Subnet CIDR. |

### Shard placement

Use `shards_count` and `server_count` for shards of equal size. The total number of VMs is `shards_count × server_count`. A complete `server_shards` map takes precedence over both settings. Both sharding modes require `pgdog_install: true`.

Both scaling examples start with `orders-db` deployed with `shards_count: 4` and the default `server_count: 3`, for a total of twelve VMs. Each shard has VMs numbered `pg01` through `pg03`. The `pg01` VM bootstraps the shard and the other VMs are replicas.

#### Automatic placement with `server_count`

Set `server_count: 4` to add one VM ending in `pg04` to each shard, bringing the cluster to sixteen VMs.

```yaml
cluster_name: orders-db
pgdog_install: true
shards_count: 4
server_count: 4
```

#### Explicit placement with `server_shards`

Append `orders-db-shard2-pg04` to place a thirteenth VM in shard `2`. Autobase takes the VM names, shard assignments and bootstrap roles from `server_shards`. Preserve existing names, assignments, and entry order when adding a VM. To manage already provisioned VMs, use their current names as the keys.

Autobase records the shard ID and shard count in cloud metadata and verifies them before provisioning more VMs or changing load balancers. For a deployment created before this metadata was written, Autobase can verify the original generated VM names. For custom names, verify the installed shard assignment and set the `autobase-shard` tag or label to `<id>-of-<count>` on each existing VM. On DigitalOcean, use the tag `autobase-shard:<id>-of-<count>`.

```yaml
cluster_name: orders-db
pgdog_install: true
server_shards:
  orders-db-shard0-pg01: {shard_id: 0, role: master}
  orders-db-shard1-pg01: {shard_id: 1, role: master}
  orders-db-shard2-pg01: {shard_id: 2, role: master}
  orders-db-shard3-pg01: {shard_id: 3, role: master}
  orders-db-shard0-pg02: {shard_id: 0, role: replica}
  orders-db-shard1-pg02: {shard_id: 1, role: replica}
  orders-db-shard2-pg02: {shard_id: 2, role: replica}
  orders-db-shard3-pg02: {shard_id: 3, role: replica}
  orders-db-shard0-pg03: {shard_id: 0, role: replica}
  orders-db-shard1-pg03: {shard_id: 1, role: replica}
  orders-db-shard2-pg03: {shard_id: 2, role: replica}
  orders-db-shard3-pg03: {shard_id: 3, role: replica}
  orders-db-shard2-pg04: {shard_id: 2, role: replica}
```

Merge the chosen example into your deployment variables and run the add-node playbook with your existing cloud and SSH settings.
Use `target_shard=all` when adding replicas across shards. With `target_shard=N`, all planned additions must belong
to shard `N`. Autobase checks the plan before provisioning VMs or updating the load balancer.

```bash
ansible-playbook -i inventory.yml vitabaks.autobase.add_node
```

### Availability zones

AWS, GCP and Azure support placement across availability zones. The role selects `server_zones_count` zones (3 by default).
Surviving a zone failure also requires a healthy database replica and a DCS quorum; see [DCS cluster](#dcs-cluster).

DigitalOcean is not included in the role's multi-AZ placement because its managed load balancers cannot provide a PostgreSQL TCP endpoint across datacenters. [Regional load balancers](https://docs.digitalocean.com/products/networking/load-balancers/details/features/) serve a single datacenter, while [global load balancers](https://docs.digitalocean.com/products/networking/load-balancers/how-to/manage-global-load-balancers/#forwarding-rules) support only HTTP(S) forwarding; TCP is supported for health checks only.

Hetzner Cloud does not expose availability zones within its [locations](https://docs.hetzner.com/cloud/general/locations/) and is not included in multi-AZ placement. [Spread placement groups](#hetzner-placement-groups) separate servers across physical hosts but do not provide availability-zone isolation.

Cross-zone replication adds network latency, including to commits when `synchronous_mode` is enabled.
Consider your provider's inter-zone traffic costs when choosing a placement. Set `server_zones_count: 1` for a single-zone cluster.

#### Placement rules

The role selects zones from `server_zones`, or from the provider's discovery results when this list is empty.
Within that list, zones already used by existing servers take priority; the first `server_zones_count` zones are selected.
Deployment fails if fewer zones are available than requested, including when `server_zones` limits the selection.
Single-zone placement must be explicitly enabled with `server_zones_count: 1`.

The role places each VM using the following rules.

1. An existing server keeps its placement, even if `server_placement` requests another zone.
2. A new server listed in `server_placement` uses that zone, even if it is outside the selected set.
3. Other new servers use the selected zone with the fewest members of the same shard, then the fewest servers overall. Ties follow the zone order. For unsharded clusters, placement uses the overall server count.

Existing Azure VMs created without a zone keep their regional placement. Their actual zone is unknown.
To change an existing server's placement, follow [Moving an existing cluster to multiple zones](#moving-an-existing-cluster-to-multiple-zones).

#### Zones and networks

**AWS**

- With `aws_subnet_ids`, zones are taken from those subnets in the supplied order, with one subnet per zone in the same VPC.
- With only `server_network`, its subnet determines a single zone; set `server_zones_count: 1`.
- With neither, the default VPC's default subnets are used in alphabetical zone order.

**GCP**

- With a region in `server_location` (for example, `europe-west1`), zones with status `UP` that support `server_type` are discovered in alphabetical order.
- An explicit zone (for example, `europe-west1-b`) restricts new servers to that zone and requires `server_zones_count: 1`.
- `server_network` is the VPC network name (defaults to `default`). All VMs share one private regional subnetwork; use `gcp_subnetwork` to select it explicitly.

**Azure**

- `server_location` is a region (for example, `westeurope`). Logical zone IDs are `"1"`, `"2"`, `"3"` within the subscription; numeric YAML values are also accepted.
- Zones are discovered for `server_type`, excluding subscription restrictions. Discovery does not reserve allocation or Spot capacity.
- All VMs share one regional VNet and `azure_subnet`. Existing VMs must also use this subnet.
- If the VM SKU has no zonal support, regional placement requires `server_zones_count: 1` and empty `server_zones` and `server_placement`.
  The role warns that regional placement does not protect against a zone failure. Subscription restrictions cause an error.

#### Examples

AWS with a custom VPC:

```yaml
cloud_provider: aws
server_zones_count: 3
aws_subnet_ids:
  - subnet-0a1b2c3d4e5f60001 # us-east-1a
  - subnet-0a1b2c3d4e5f60002 # us-east-1b
  - subnet-0a1b2c3d4e5f60003 # us-east-1c
server_placement: # optional
  postgres-cluster-pgnode01: us-east-1b
```

GCP with preferred zones:

```yaml
cloud_provider: gcp
server_location: europe-west1
server_zones: # optional
  - europe-west1-b
  - europe-west1-c
  - europe-west1-d
```

Azure with preferred zones and a server override:

```yaml
cloud_provider: azure
server_location: westeurope
server_type: Standard_D4s_v5
server_zones: ["1", "2", "3"] # optional
server_placement: # optional
  postgres-cluster-pgnode01: "2"
```

#### DCS cluster

Unless `dcs_exists: true`, etcd or Consul runs on up to the first 7 database servers in inventory order, with existing servers before new ones.
To retain quorum after any single zone fails, the DCS must span at least 3 zones and keep a majority of its members outside each zone.
For example, 4 DCS members distributed 2/1/1 lose quorum if the zone with 2 members fails.

The role rejects an unsafe placement for a new multi-zone cluster and warns when scaling or changing an existing cluster.
This validation is skipped for single-zone placement and a dedicated DCS (`dcs_exists: true`).
If a DCS member is an Azure regional VM without a known zone, the role warns that zone-failure tolerance cannot be verified.
When scaling a cluster with more than 7 database servers, new servers join etcd only if it has fewer than 7 members, for example after a member was removed.
With Consul, the server role is still assigned to the first 7 servers.

For production, a dedicated etcd cluster with one member in each of 3 zones (`dcs_exists: true` and `patroni_etcd_hosts`)
keeps DCS quorum independent of database server count and placement.

#### Load balancers

##### AWS Network Load Balancer

NLBs are enabled in the zones of all servers. When new servers are added in a new zone, the zone is added to the existing NLBs online:
their DNS names and existing IP addresses are kept.

With `aws_nlb_client_routing_policy: availability_zone_affinity` (default), clients that use the Route 53 Resolver of the VPC
resolve the NLB IP address in their own zone, if it has a healthy target.

- Primary NLB: with `aws_nlb_cross_zone: true` (default), the NLB node in any zone forwards connections to the primary
  right after a failover, without waiting for DNS changes. With `aws_nlb_cross_zone: false`, DNS contains only the IP address
  in the zone of the primary. After a failover or switchover to another zone, clients need the new DNS record (TTL 60 seconds).
  Until then, they may reach the former primary, which is now a read-only replica, and writes fail.
- PgDog NLB: `aws_nlb_cross_zone` applies as well. With `false`, the NLB node in a zone forwards connections only to PgDog instances in its own zone.
- Replica NLBs: with `aws_nlb_replica_cross_zone: false` (default), reads stay in the client's zone when it has a healthy replica.
  The NLB node in a zone forwards connections only to targets in its own zone. If the zone has no healthy replica
  (for example, the zone of the primary), its IP address is removed from DNS and clients resolve the NLB in other zones.
  However, the NLB node in that zone fails open and forwards connections to all targets in its zone, including the primary.
  After a switchover, clients that still use a cached DNS record (TTL 60 seconds) or keep connecting to that IP address
  reach the primary through the replica endpoint until the record is refreshed, and replicas may receive uneven load.
  To make sure that such connections never use the primary, connect with `target_session_attrs=standby` (or `prefer-standby`),
  or set `aws_nlb_replica_cross_zone: true` to distribute connections across replicas in all zones.

Client IP preservation is disabled by default (`aws_nlb_preserve_client_ip: false`), except for public access with `database_public_allowed_ips`.
An NLB has one IP address per zone, and a client may use the same source port for connections to different NLB IP addresses. With cross-zone load balancing and client IP preservation,
such connections reach the same server with the same source address and port, and the older connection hangs without a reset until the client's TCP timeout
([AWS documentation](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/load-balancer-troubleshooting.html#intermittent-connection-failure)).

With `aws_nlb_preserve_client_ip: false`:

- Servers see the private IP addresses of the NLB instead of client addresses, for example in the connection pooler logs
  and in `pg_hba` rules when clients connect to PostgreSQL without a pooler.
- The Security Group of the servers no longer filters clients of the NLB by address: any client that can reach the NLB over the network
  (for example, from a peered VPC) can open a connection. Database authentication still applies.
- The Security Group of the servers must allow the database port (by default `6432` with a connection pooler, `5432` without it) from the NLB subnets.
  The Security Group created by Autobase allows it from the whole VPC. With `cloud_firewall: false`, add this rule to your own Security Group
  before you apply the change, otherwise new connections through the NLB fail.

With `database_public_access: true` and a non-empty `database_public_allowed_ips`, client IP preservation stays enabled by default,
because the Security Group of the servers needs client addresses to apply this list. Do not disable it, otherwise the database accepts
connections from any address. As a result, connections of public clients may still hang as described above if the cluster has servers in several zones.
To avoid this, set `aws_nlb_cross_zone: false`: each server is then reachable through only one IP address of the NLB.
For the primary NLB, consider the effect on failover described above. Otherwise, configure TCP keepalive and `TCP_USER_TIMEOUT` (`tcp_user_timeout` in libpq) on the clients, so that they detect hung connections sooner.

With `cloud_firewall: false`, Autobase does not apply `database_public_allowed_ips`. If your own Security Group restricts clients by address,
set `aws_nlb_preserve_client_ip: true`, otherwise these restrictions no longer apply to clients of the NLB.

A change applies only to new connections. Restart the connection pools of clients to move existing connections to the new mode.

##### PgDog load balancing

With `pgdog_install: true`, each provider creates one load balancer named after `cluster_name`, without a `-primary` suffix.
All PgDog instances are targets. Health checks use TCP on `pgdog_listen_port`; replica load balancer flags are ignored.
Connection info contains one address and port. Existing load balancers with role suffixes are not automatically removed when switching to PgDog.
Deletion uses the same endpoint list as creation. Keep the pooler and load balancer settings unchanged when deleting a cluster to include all its endpoints.

For GCP, `database_public_access: false` creates a regional internal passthrough Network Load Balancer with a reserved private IP
in the selected `gcp_subnetwork`. The endpoint allows access from other VPC regions, subject to routing and firewall rules.
PgDog must use `pgdog_listen_addr: "0.0.0.0"` (the default) to accept packets addressed to the load balancer IP.
With public access enabled, PgDog uses the global external TCP proxy load balancer.
Deployments without PgDog continue to use external TCP proxy load balancers on GCP.

##### Azure Load Balancer

In regions with three availability zones, new Standard public IPs (for VMs and load balancers) and internal load balancer frontends use zone redundancy.
Frontend placement uses the region's zones independently of VM SKU availability. Internal frontends use `azure_subnet`.
Each enabled primary/replica/sync/async endpoint uses the corresponding Patroni health probe; PgDog uses one endpoint with a TCP probe.
Backend pool settings and members are read before load balancer updates and reapplied afterwards; scaling adds the new servers' addresses.

Existing IP addresses and frontend zone settings are preserved. The role warns about zonal frontends/public IPs and internal frontends without explicit zone redundancy.
Migrate these frontends separately before relying on them during a zone failure; public IP zone settings cannot be changed in place.
Changing `database_public_access` for an existing load balancer also requires a separate frontend migration.
A Standard public IP without explicit zones may already be zone redundant and does not trigger this warning.

#### Delete a replica and its VM

By default, `remove_node.yml` removes a node from the PostgreSQL cluster and keeps its VM. Set `remove_vm=true` to also
delete the VM, its system and data disks, its network interface and its public IP address:

```bash
ansible-playbook -i inventory vitabaks.autobase.remove_node \
  -e node_to_remove=10.0.0.3 -e remove_vm=true \
  -e cloud_provider=aws -e server_location=eu-central-1 -e cluster_name=postgres-cluster-01
```

- Use the same cloud credentials, `cloud_provider`, `server_location` and `cluster_name` as for `add_node.yml`.
- The VM is found by its name, cluster tag and IP address before the cluster is changed. If it cannot be identified, or another
  cluster has a VM with the same name, the playbook stops.
- Prefer the cloud VM name as the inventory hostname, with the IP in `ansible_host`. If the inventory uses the IP as the
  host key, set the host's `hostname` variable to the cloud VM name.
- A node whose inventory key is an IP address requires `hostname`. Without it, the playbook stops before
  changing the cluster and reports any VM of the cluster using that IP. For GCP and Azure it checks the private IP.
  Verify the VM name before setting `hostname`, since another replica can reuse the address.
- For a reachable node, the playbook compares this name (`hostname`, or the inventory key if it is not set) with the short
  hostname reported over SSH and stops before changing the cluster if they differ. Use the VM name without a domain.
- The VM is deleted only after the node has left the cluster.
- GCP deletes disks configured for auto-delete with the VM. Azure deletes attached disks through the VM deletion module.
  Any disks left behind in GCP or Azure require separate cleanup.
- An unavailable or already deleted VM is supported. To remove a node whose VM is already deleted, set `hostname` to the VM name
  and specify the IP address of the node: otherwise the playbook stops, because the VM may exist under another name.
- The VM of an unavailable node is deleted only if another node is the Patroni leader.
- If deletion fails, run the same command again.

#### Moving an existing cluster to multiple zones

Configure the target zones with `server_zones_count`, optionally `server_zones` and `server_placement`, while keeping the existing cluster network:

- AWS: include the current and target zones' subnets in `aws_subnet_ids`.
- GCP: use a region in `server_location` and keep the shared regional subnetwork.
- Azure: ensure any reused disks and zonal public IPs are compatible with the target zone. Create a new zone-redundant public IP if needed.

Replace replicas one at a time:

1. Remove a replica and its VM using `remove_node.yml` with `remove_vm=true` (see [Delete a replica and its VM](#delete-a-replica-and-its-vm)).
2. Add it again using `add_node.yml` with the same VM layout. The role applies the new placement and updates the load balancers.
3. Repeat for the remaining replicas. Switch over to a replica before replacing the primary.

For a sharded cluster, run steps 1 and 2 with `target_shard` set to the VM's shard. With automatic placement
(`shards_count` and `server_count`), the first VM of each shard (`pg01`) is always that shard's bootstrap VM, and
`add_node.yml` does not re-create bootstrap VMs, even after a switchover. To replace one, first switch over in
that shard. Then switch to an explicit `server_shards` map that lists every existing VM with its current name,
shard and order, and give `role: master` to a remaining member of that shard and `role: replica` to the VM being
replaced, for example:

```yaml
server_shards:
  orders-db-shard0-pg01: {shard_id: 0, role: master}
  orders-db-shard1-pg01: {shard_id: 1, role: replica} # being replaced
  orders-db-shard0-pg02: {shard_id: 0, role: replica}
  orders-db-shard1-pg02: {shard_id: 1, role: master}
  orders-db-shard0-pg03: {shard_id: 0, role: replica}
  orders-db-shard1-pg03: {shard_id: 1, role: replica}
```

Keep using this map for later cloud operations on the cluster.

### Hetzner placement groups

In new deployments, each shard gets a `spread` placement group named `<cluster_name>-<server_location>-shard<shard_id>` by default.
An unsharded cluster uses one group named `<cluster_name>-<server_location>`.
Autobase reuses these groups when adding replicas and deletes them after the servers when `state: absent`.
Hetzner places members of the same group on different physical hosts. VMs from different groups can share a host, and a location outage can affect multiple groups.
See the [Hetzner placement group FAQ](https://docs.hetzner.com/cloud/placement-groups/faq/).

A spread group supports up to 10 servers, with up to 50 placement groups per Hetzner project. Four shards with three VMs each use four groups. See [Hetzner's placement group limits](https://docs.hetzner.com/cloud/placement-groups/overview/#limits).
Set `hetzner_placement_group: false` to provision new VMs without a group. Existing VMs keep their placement, and cluster deletion still removes the managed groups.

For example, to grow an unsharded cluster from 10 to 11 servers:

```yaml
server_count: 11
hetzner_placement_group: false
```

The original 10 servers remain in their group, while the new server is created without a placement group.
Keep the setting disabled on subsequent runs while the cluster exceeds 10 servers.

Existing servers outside the group must be powered off before they can be added.
The role fails if any such server is running and never forces a shutdown or moves a running node between groups.

## Custom resource tags

```yaml
cloud_provider_tags:
  Managed: autobase
  Environment: production
  Team: platform
cloud_backup_provider_tags: # Optional; inherits cloud_provider_tags when omitted
  Managed: autobase
  Environment: production
  Team: platform
  Purpose: backup
```

Autobase applies these tags when it creates resources and adds its own `Cluster` tag (the `cluster` label on GCP, the cluster name as a tag on DigitalOcean).
Autobase's `Name` (EC2 instances) and `Cluster` values take precedence over conflicting custom values.

To apply a change of `cloud_provider_tags` to an existing cluster, run `cloud_resources.yml` again with `state: present` and the same cluster variables:

- Servers and their disks are retagged only if they already belong to the cluster: EC2 instances and EBS volumes with the `Cluster` tag, Azure VMs (the role fails on an existing VM of another cluster) with their OS and data disks, GCP VMs with the `cluster` label with their system and data disks, the GCS backup bucket with the `cluster` label, Hetzner servers with the `Cluster` label, and Droplets with the cluster tag. Servers and disks that do not belong to the cluster are never tagged.
- On these resources, keys are added and values updated; a key removed from `cloud_provider_tags` stays. On DigitalOcean, a changed value adds a new `key:value` tag and the previous one stays.
- When a label value of the GCS backup bucket changes, `gcp_storage_bucket` replaces the bucket labels as a whole: keys removed from the tags and labels set by others are removed.
- The shard identity tag (`autobase-shard`) is written only when a server is created; on existing servers it is only verified.
- Other resources managed by create-or-update tasks, such as networks, firewalls, NICs, volumes and load balancers, are updated by their modules: AWS and Azure add and update tags, Hetzner replaces the labels as a whole.
- AWS Spot instances are named and tagged after the Spot request creates them. Their EBS volumes and ENIs are not tagged.

Tag rules:

- Use strings for all keys and values (quote numeric values), and follow the selected provider's naming and count limits.
- GCP requires label keys and values to use lowercase letters, numbers, underscores or hyphens, and keys to start with a lowercase letter. Autobase converts keys and values to lowercase before applying them as GCP labels.
- DigitalOcean tags are `key:value` strings, so custom keys cannot contain `:`.
- The DigitalOcean cluster tag and GCP network tags remain unchanged because firewalls and load balancers use them to select servers.
- When backup storage uses a different provider, inherited tags must also satisfy that provider's restrictions.

| Provider | Resources tagged by this role | Exceptions |
|----------|-------------------------------|------------|
| AWS | SSH keys created by the role, security groups, EC2 instances, Spot requests, EBS volumes created with regular EC2 instances, NLB, NLB target groups, S3 buckets | ENIs are not tagged. EBS volumes attached to Spot instances may remain untagged. Existing VPCs/subnets and service-managed load balancer child resources are not modified. |
| GCP | VM instances, system and data disks, GCS buckets | The Ansible modules used for global static load balancer IP addresses, forwarding rules, backend services, health checks, proxies, unmanaged instance groups and VPC firewall rules do not expose labels. Existing networks/subnets are not modified. |
| Azure | Resource groups, VNets created by the role, public IPs, security groups, NICs, VMs, OS and data managed disks, load balancers and backup storage accounts | Subnets, load balancer child configurations and Blob containers do not support resource tags. Tags on a resource group are not inherited automatically. |
| DigitalOcean | Droplets | Data volumes cannot be tagged through the collection module. VPCs, SSH keys, firewalls, load balancers and Spaces buckets do not support resource tagging. Root disks and public IPs belong to the Droplet. |
| Hetzner Cloud | SSH keys created by the role, networks created by the role, firewalls, servers, volumes and load balancers | Primary IPs are not labeled. Subnetworks and load balancer services/targets are child configurations without labels. Root disks belong to the server. Object Storage bucket tagging is unsupported. |

## Dependencies

This role depends on:

- `vitabaks.autobase.common` - Provides common variables and configurations
