#!/usr/bin/python
# -*- coding: utf-8 -*-

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: gcp_labels
short_description: Add or update the labels of an existing GCP VM, persistent disk or Cloud Storage bucket
description:
  - Merges I(labels) into the labels of an existing resource. Labels that are not in I(labels) are kept; no label is removed.
  - Sends a request only when a key is missing or has a different value.
  - The C(google.cloud) modules compare only the label keys that a resource already has, so they never add a new key to an existing
    resource and never label a disk created without labels. This module covers these cases.
  - Requires C(compute.instances.get) and C(compute.instances.setLabels) for VMs, C(compute.disks.get) and C(compute.disks.setLabels)
    for disks, C(storage.buckets.get) and C(storage.buckets.update) for buckets.
options:
  resource_type:
    description: The type of the resource.
    required: true
    type: str
    choices: [instance, disk, bucket]
  name:
    description: The name of the VM, disk or bucket.
    required: true
    type: str
  zone:
    description: The zone of the VM or disk, as a name or a URL. Required for C(instance) and C(disk).
    type: str
  labels:
    description: The labels to add or update.
    required: true
    type: dict
  timeout:
    description: Seconds to wait for the Compute Engine operation.
    type: int
    default: 300
  project:
    description: The Google Cloud project of the VM or disk. Required for C(instance) and C(disk).
    type: str
  auth_kind:
    description: The credential type.
    required: true
    type: str
    choices: [application, machineaccount, serviceaccount, accesstoken]
  service_account_contents:
    description: Service account JSON, as a dictionary or JSON string.
    type: jsonarg
  service_account_file:
    description: Path to a service account JSON file.
    type: path
  service_account_email:
    description: Service account email for machine account authentication.
    type: str
  access_token:
    description: OAuth2 token for access token authentication.
    type: str
  scopes:
    description: OAuth scopes. Defaults to the C(cloud-platform) scope.
    type: list
    elements: str
  env_type:
    description: Optional Ansible environment identifier used in the user agent.
    type: str
requirements:
  - google-auth
  - requests
"""

EXAMPLES = r"""
- name: Add the cost center label to a VM
  vitabaks.autobase.gcp_labels:
    auth_kind: serviceaccount
    service_account_contents: "{{ gcp_service_account_contents }}"
    project: my-project
    zone: europe-west1-b
    resource_type: instance
    name: pgnode01
    labels:
      costcenter: cc-42
"""

RETURN = r"""
labels:
  description: The labels of the resource after the change (in check mode, the labels it would have).
  returned: always
  type: dict
previous_labels:
  description: The labels of the resource before the change.
  returned: always
  type: dict
"""

import time
from urllib.parse import quote

from ansible_collections.google.cloud.plugins.module_utils.gcp_utils import GcpModule, GcpSession

COMPUTE_URL = "https://compute.googleapis.com/compute/v1/projects/{project}/zones/{zone}/{collection}/{name}"
STORAGE_URL = "https://storage.googleapis.com/storage/v1/b/{name}"


def decode_response(module, response):
    module.raise_for_status(response)
    try:
        return response.json()
    except ValueError:
        module.fail_json(msg="Google Cloud returned an invalid JSON response.")


def resource_url(params):
    name = quote(params["name"], safe="")
    if params["resource_type"] == "bucket":
        return STORAGE_URL.format(name=name)
    return COMPUTE_URL.format(
        project=quote(params["project"], safe=""),
        zone=quote(params["zone"].rstrip("/").rsplit("/", 1)[-1], safe=""),
        collection="instances" if params["resource_type"] == "instance" else "disks",
        name=name,
    )


def wait_for_operation(module, session, operation):
    link = operation.get("selfLink")
    deadline = time.monotonic() + module.params["timeout"]
    while operation.get("status") != "DONE":
        if time.monotonic() > deadline:
            module.fail_json(msg="Timed out waiting for operation {0}.".format(link))
        time.sleep(2)
        operation = decode_response(module, session.full_get(link, timeout=60))
    if operation.get("error"):
        module.fail_json(msg="Failed to set labels: {0}".format(operation["error"]))


def ensure_labels(module, session):
    params = module.params
    url = resource_url(params)
    response = session.full_get(url, timeout=60)
    if response.status_code == 404:
        module.fail_json(msg="{0} '{1}' was not found.".format(params["resource_type"].capitalize(), params["name"]))
    resource = decode_response(module, response)

    current = resource.get("labels") or {}
    changes = dict((key, value) for key, value in params["labels"].items() if current.get(key) != value)
    labels = dict(current)
    labels.update(changes)

    if changes and not module.check_mode:
        if params["resource_type"] == "bucket":
            # PATCH merges the given keys into the bucket labels.
            decode_response(module, session.full_patch(url, json={"labels": changes}, timeout=60))
        else:
            # setLabels replaces the labels as a whole; the fingerprint rejects a concurrent change.
            body = {"labels": labels, "labelFingerprint": resource.get("labelFingerprint")}
            wait_for_operation(module, session, decode_response(module, session.full_post(url + "/setLabels", json=body, timeout=60)))

    return dict(changed=bool(changes), labels=labels, previous_labels=current)


def main():
    module = GcpModule(
        argument_spec=dict(
            resource_type=dict(type="str", required=True, choices=["instance", "disk", "bucket"]),
            name=dict(type="str", required=True),
            zone=dict(type="str"),
            labels=dict(type="dict", required=True),
            timeout=dict(type="int", default=300),
        ),
        supports_check_mode=True,
    )
    if module.params["resource_type"] != "bucket" and not (module.params["project"] and module.params["zone"]):
        module.fail_json(msg="project and zone are required for resource_type={0}.".format(module.params["resource_type"]))
    if not module.params["scopes"]:
        module.params["scopes"] = ["https://www.googleapis.com/auth/cloud-platform"]
    product = "storage" if module.params["resource_type"] == "bucket" else "compute"
    module.exit_json(**ensure_labels(module, GcpSession(module, product)))


if __name__ == "__main__":
    main()
