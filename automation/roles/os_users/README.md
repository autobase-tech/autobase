# Ansible Role: os_users

Manages OS users of the database servers besides the Ansible user: their password, shell and groups, optionally their SSH keys and their own sshd settings.

## Description

For each user in `os_users`:

- the user is created or changed: `password`, `shell`, `home`, `groups`, `comment`, `uid`. The password is given in plain text, for example from Ansible Vault, and set as its SHA-512 crypt hash, which OpenSSL makes on the server, with a salt of the user and the host, so the same password gives the same hash on every run. The password does not appear in the output of the role. Without `password` a new user has none: `*`, which is not a locked account, so SSH key authentication works; the password of an existing user stays;
- with `ssh_public_keys`, `~/.ssh/authorized_keys` holds exactly these keys: a key removed from the list is removed from the file. A key can carry `authorized_keys` options, such as `restrict,port-forwarding`. Without `ssh_public_keys` the file is left as it is;
- with `sshd_match`, its lines go to the end of `/etc/ssh/sshd_config` under `Match User <name>`. The file is checked with `sshd -t` before it is written, and sshd is reloaded. A server without `/etc/ssh/sshd_config` is left as it is;
- `state: absent` removes the user, its home directory and its `Match` block.

`root`, `postgres` and the Ansible user are not managed by this role: the role fails if `os_users` names one of them. Use `sudo_users` to give a user sudo rights.

## Role Variables

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `os_users` | list | `[]` | Users to manage, see the keys below |

| Key | Default | Description |
|-----|---------|-------------|
| `name` | required | User name |
| `password` | `*` (no password) for a new user | Password in plain text |
| `update_password` | `always` with `password`, otherwise `on_create` | `on_create` sets the password only when the user is created |
| `shell` | the system default | Login shell, for example `/bin/bash` or `/usr/sbin/nologin` |
| `home` | the system default | Home directory |
| `groups` | — | Supplementary groups |
| `append` | `false` | `true` adds `groups` to the user's groups instead of replacing them |
| `comment` | — | GECOS field |
| `uid` | — | User ID |
| `ssh_public_keys` | — | `authorized_keys` lines; when set, the file holds exactly these |
| `sshd_match` | — | sshd_config lines for `Match User <name>` |
| `state` | `present` | `absent` removes the user |

## Examples

A user with a password and SSH access:

```yaml
os_users:
  - name: "joe"
    password: "{{ joe_password }}" # e.g. from Ansible Vault
    shell: "/bin/bash"
    groups: ["adm"]
    append: true
    ssh_public_keys:
      - "ssh-ed25519 AAAAC3... joe@example"
```

A user without a password or a shell that can only forward local connections, such as `ssh -N -L 127.0.0.1:15432:/var/run/postgresql/.s.PGSQL.5432 migrator@<server>` to the PostgreSQL Unix socket, for a tool that logs in to PostgreSQL by `peer` authentication. OpenSSH allows forwarding to a Unix socket only together with local TCP forwarding (`AllowTcpForwarding local`), and `PermitOpen` cannot name a socket, so such a user can also open TCP connections from the server:

```yaml
os_users:
  - name: "migrator"
    shell: "/usr/sbin/nologin"
    ssh_public_keys:
      - "restrict,port-forwarding ssh-ed25519 AAAAC3... migrations"
    sshd_match: |
      AllowTcpForwarding local
      AllowStreamLocalForwarding local
      AllowAgentForwarding no
      X11Forwarding no
      PermitTTY no
      ForceCommand /bin/false

postgresql_pg_hba:
  - { type: "local", database: "mydb", user: "mydb_migrator", address: "", method: "peer", options: "map=migrations" }
  # ...
postgresql_pg_ident:
  - { mapname: "migrations", system_username: "migrator", pg_username: "mydb_migrator" }
```
