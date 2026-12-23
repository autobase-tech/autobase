"""Label merging, idempotency and request coverage for the gcp_labels module."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


# The module imports the google.cloud helpers at load time; load it with fakes in their place.
STUBS = {name: types.ModuleType(name) for name in (
    'ansible_collections', 'ansible_collections.google', 'ansible_collections.google.cloud',
    'ansible_collections.google.cloud.plugins', 'ansible_collections.google.cloud.plugins.module_utils',
    'ansible_collections.google.cloud.plugins.module_utils.gcp_utils')}
STUBS['ansible_collections.google.cloud.plugins.module_utils.gcp_utils'].GcpModule = object
STUBS['ansible_collections.google.cloud.plugins.module_utils.gcp_utils'].GcpSession = object

MODULE_PATH = Path(__file__).resolve().parents[4] / 'plugins/modules/gcp_labels.py'
SPEC = importlib.util.spec_from_file_location('gcp_labels', MODULE_PATH)
gcp_labels = importlib.util.module_from_spec(SPEC)
with patch.dict(sys.modules, STUBS):
    SPEC.loader.exec_module(gcp_labels)

INSTANCE_URL = 'https://compute.googleapis.com/compute/v1/projects/my-project/zones/europe-west1-b/instances/pgnode01'
OPERATION_URL = 'https://compute.googleapis.com/compute/v1/projects/my-project/zones/europe-west1-b/operations/op-1'


class Failed(Exception):
    pass


class Response:
    def __init__(self, body, status_code=200):
        self.body = body
        self.status_code = status_code

    def json(self):
        return self.body


class Module:
    def __init__(self, check_mode=False, **overrides):
        self.params = dict(resource_type='instance', name='pgnode01', zone='europe-west1-b', project='my-project',
                           labels={'cluster': 'pg', 'managed': 'autobase'}, timeout=300)
        self.params.update(overrides)
        self.check_mode = check_mode

    def fail_json(self, **kwargs):
        raise Failed(kwargs['msg'])

    def raise_for_status(self, response):
        if response.status_code >= 400:
            self.fail_json(msg='GCP returned error: {0}'.format(response.body))


class Session:
    """Serve one resource and record every request made to it."""

    def __init__(self, resource, status_code=200, operations=None):
        self.resource = resource
        self.status_code = status_code
        self.operations = list(operations or [{'status': 'DONE'}])
        self.requests = []

    def full_get(self, url, **kwargs):
        self.requests.append(('GET', url, None))
        if url == OPERATION_URL:
            return Response(self.operations.pop(0))
        return Response(self.resource, self.status_code)

    def full_post(self, url, json=None, **kwargs):
        self.requests.append(('POST', url, json))
        return Response(dict(self.operations.pop(0), selfLink=OPERATION_URL, name='op-1'))

    def full_patch(self, url, json=None, **kwargs):
        self.requests.append(('PATCH', url, json))
        return Response({})


class EnsureLabelsTest(unittest.TestCase):
    def test_adds_new_keys_and_keeps_labels_set_by_others(self):
        session = Session({'labels': {'cluster': 'pg', 'team': 'x'}, 'labelFingerprint': 'fp-1'})
        result = gcp_labels.ensure_labels(Module(), session)
        self.assertTrue(result['changed'])
        self.assertEqual(result['labels'], {'cluster': 'pg', 'team': 'x', 'managed': 'autobase'})
        self.assertEqual(result['previous_labels'], {'cluster': 'pg', 'team': 'x'})
        self.assertEqual(session.requests[1], ('POST', INSTANCE_URL + '/setLabels', {
            'labels': {'cluster': 'pg', 'team': 'x', 'managed': 'autobase'}, 'labelFingerprint': 'fp-1'}))

    def test_updates_changed_values(self):
        session = Session({'labels': {'cluster': 'pg', 'managed': 'other'}, 'labelFingerprint': 'fp-1'})
        result = gcp_labels.ensure_labels(Module(), session)
        self.assertTrue(result['changed'])
        self.assertEqual(session.requests[1][2]['labels'], {'cluster': 'pg', 'managed': 'autobase'})

    def test_no_request_when_labels_are_present(self):
        session = Session({'labels': {'cluster': 'pg', 'managed': 'autobase', 'team': 'x'}, 'labelFingerprint': 'fp-1'})
        result = gcp_labels.ensure_labels(Module(), session)
        self.assertFalse(result['changed'])
        self.assertEqual([request[0] for request in session.requests], ['GET'])

    def test_labels_a_disk_without_labels(self):
        session = Session({'labelFingerprint': 'fp-1'})
        result = gcp_labels.ensure_labels(Module(resource_type='disk', name='pgnode01-system'), session)
        self.assertTrue(result['changed'])
        self.assertEqual(result['previous_labels'], {})
        self.assertEqual(session.requests[1][1], INSTANCE_URL.replace('instances/pgnode01', 'disks/pgnode01-system') + '/setLabels')

    def test_check_mode_sends_no_change(self):
        session = Session({'labels': {'cluster': 'pg'}, 'labelFingerprint': 'fp-1'})
        result = gcp_labels.ensure_labels(Module(check_mode=True), session)
        self.assertTrue(result['changed'])
        self.assertEqual(result['labels'], {'cluster': 'pg', 'managed': 'autobase'})
        self.assertEqual([request[0] for request in session.requests], ['GET'])

    def test_accepts_a_zone_url(self):
        session = Session({'labels': {'cluster': 'pg', 'managed': 'autobase'}})
        gcp_labels.ensure_labels(Module(zone='https://www.googleapis.com/compute/v1/projects/my-project/zones/europe-west1-b'), session)
        self.assertEqual(session.requests[0][1], INSTANCE_URL)

    def test_waits_for_the_operation(self):
        session = Session({'labels': {'cluster': 'pg'}, 'labelFingerprint': 'fp-1'},
                          operations=[{'status': 'RUNNING'}, {'status': 'RUNNING'}, {'status': 'DONE'}])
        with patch.object(gcp_labels.time, 'sleep'):
            gcp_labels.ensure_labels(Module(), session)
        self.assertEqual([request[1] for request in session.requests[2:]], [OPERATION_URL, OPERATION_URL])

    def test_fails_on_an_operation_error(self):
        session = Session({'labels': {'cluster': 'pg'}, 'labelFingerprint': 'fp-1'},
                          operations=[{'status': 'DONE', 'error': {'errors': [{'code': 'CONDITION_NOT_MET'}]}}])
        with self.assertRaisesRegex(Failed, 'CONDITION_NOT_MET'):
            gcp_labels.ensure_labels(Module(), session)

    def test_fails_on_a_missing_resource(self):
        with self.assertRaisesRegex(Failed, "Instance 'pgnode01' was not found"):
            gcp_labels.ensure_labels(Module(), Session({}, status_code=404))

    def test_patches_only_the_changed_bucket_labels(self):
        session = Session({'labels': {'cluster': 'pg', 'managed': 'other', 'team': 'x'}})
        result = gcp_labels.ensure_labels(Module(resource_type='bucket', name='pg-backups', zone=None, project=None), session)
        self.assertTrue(result['changed'])
        self.assertEqual(session.requests, [
            ('GET', 'https://storage.googleapis.com/storage/v1/b/pg-backups', None),
            ('PATCH', 'https://storage.googleapis.com/storage/v1/b/pg-backups', {'labels': {'managed': 'autobase'}}),
        ])


if __name__ == '__main__':
    unittest.main()
