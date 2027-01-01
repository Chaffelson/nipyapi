"""Tests for `nipyapi` _utils package."""

import itertools
import os
import sys
import pytest
from unittest.mock import patch
from tests import conftest
import json
from deepdiff import DeepDiff
from nipyapi import utils, nifi, system, config, profiles
from nipyapi.config import default_string_encoding as DEF_ENCODING


@conftest.requires_registry
def test_dump(fix_flow_serde):
    # Testing that we don't modify or lose information in the round trip
    # Processing in memory for json
    export_obj = json.loads(fix_flow_serde.raw.decode(DEF_ENCODING))
    ss_json = utils.dump(
        obj=export_obj,
        mode='json'
    )
    assert isinstance(ss_json, str)
    round_trip_json = utils.load(ss_json)
    with pytest.raises(AssertionError):
        _ = utils.dump('', 'FakeNews')
    with pytest.raises(TypeError):
        _ = utils.dump({None}, 'json')
    # Test Yaml
    ss_yaml = utils.dump(
        obj=export_obj,
        mode='yaml'
    )
    assert isinstance(ss_yaml, str)
    round_trip_yaml = utils.load(ss_yaml)
    assert DeepDiff(
        round_trip_json,
        round_trip_yaml,
        verbose_level=2,
        ignore_order=False
    ) == {}


@conftest.requires_registry
def test_load(fix_flow_serde):
    # Validating load testing again in case we break the 'dump' test
    r1 = utils.load(
        obj=fix_flow_serde.json,
        dto=fix_flow_serde.dto
    )
    # Validate match
    assert DeepDiff(
        fix_flow_serde.snapshot.flow_contents,
        r1.flow_contents,
        verbose_level=2,
        ignore_order=True
    ) == {}
    with pytest.raises(AssertionError):
        _ = utils.load({})


def test_fs_write(tmpdir):
    f_fdir = tmpdir.mkdir(conftest.test_write_file_path)
    f_fpath = f_fdir.join(conftest.test_write_file_name)
    test_obj = conftest.test_write_file_name
    r1 = utils.fs_write(
        obj=test_obj,
        file_path=f_fpath
    )
    assert r1 == test_obj
    # Test writing to an invalid location - use a path that fails for both root and non-root
    invalid_path = '/nonexistent/directory/structure/that/cannot/exist/file.txt'
    if sys.version_info >= (3,3):
        with pytest.raises((OSError, IOError, PermissionError)):
            _ = utils.fs_write(
                obj=test_obj,
                file_path=invalid_path
            )
    else:
        with pytest.raises((OSError, IOError)):
            _ = utils.fs_write(
                obj=test_obj,
                file_path=invalid_path
            )


def test_fs_write_binary(tmpdir):
    """Test fs_write with binary=True for raw byte content."""
    f_fdir = tmpdir.mkdir("binary_test")
    f_fpath = f_fdir.join("test.bin")
    test_bytes = b"\x00\x01\x02\xff\xfe"

    # Write binary content
    result = utils.fs_write(test_bytes, str(f_fpath), binary=True)
    assert result == test_bytes

    # Verify content was written correctly
    with open(str(f_fpath), "rb") as f:
        read_content = f.read()
    assert read_content == test_bytes
    # Test writing an invalid object
    with pytest.raises((TypeError,AttributeError)):
        _ = utils.fs_write(
            obj={},
            file_path=f_fpath
        )


def test_fs_read(tmpdir):
    # Create a simple test file - no need for heavy Registry fixtures
    test_content = '{"test": "data", "nested": {"value": 123}}'
    test_file = tmpdir.join("test_file.json")
    test_file.write(test_content)

    r1 = utils.fs_read(file_path=str(test_file))
    assert r1 == test_content

    # Test reading from unreachable file
    with pytest.raises((OSError, IOError, FileNotFoundError, PermissionError)):
        _ = utils.fs_read(file_path='/dev/AlmostCertainlyNotAValidReadDevice')


def test_read_bytes(tmpdir):
    """Local files are read as bytes; bad arguments and non-http URLs are refused."""
    test_file = tmpdir.join("drv.jar")
    test_file.write_binary(b"\x00\x01jar")
    assert utils.read_bytes(file_path=str(test_file)) == b"\x00\x01jar"

    with pytest.raises(ValueError, match="File not found"):
        utils.read_bytes(file_path=str(tmpdir.join("missing.jar")))
    with pytest.raises(ValueError, match="exactly one"):
        utils.read_bytes()
    with pytest.raises(ValueError, match="exactly one"):
        utils.read_bytes(file_path=str(test_file), url="https://example.invalid/a.jar")
    with pytest.raises(ValueError, match="must use http or https"):
        utils.read_bytes(url="file:///etc/passwd")


def test_read_bytes_download():
    """Downloads return their bytes, are size-limited, and errors hide the URL."""
    from unittest.mock import MagicMock

    import requests

    url = "https://user:secret@example.invalid/drv.jar?token=hidden"
    ok = MagicMock(ok=True, headers={})
    ok.iter_content.return_value = [b"ab", b"cd"]
    ok.__enter__.return_value = ok
    with patch("nipyapi.utils.requests.get", return_value=ok) as get:
        assert utils.read_bytes(url=url) == b"abcd"
    assert get.call_args.kwargs["timeout"] == config.long_max_wait

    with patch.object(config, "asset_download_max_bytes", 3), patch(
        "nipyapi.utils.requests.get", return_value=ok
    ):
        with pytest.raises(ValueError, match="'drv.jar' exceeds the 3-byte limit"):
            utils.read_bytes(url=url)

    with patch("nipyapi.utils.requests.get", side_effect=requests.ConnectionError(url)):
        with pytest.raises(ValueError, match="'drv.jar': ConnectionError") as err:
            utils.read_bytes(url=url)
    assert "secret" not in str(err.value) and "hidden" not in str(err.value)


def test_filter_obj(fix_pg):
    f_pg = fix_pg.generate()
    t_1 = ['pie']
    with pytest.raises(ValueError):
        _ = utils.filter_obj(t_1, '', '')
    with pytest.raises(ValueError):
        _ = utils.filter_obj([f_pg], '', 'pie')
    r1 = utils.filter_obj([f_pg], conftest.test_pg_name, 'name')
    assert isinstance(r1, nifi.ProcessGroupEntity)
    r2 = utils.filter_obj([f_pg], 'FakeNews', 'name')
    assert r2 is None
    f_pg2 = fix_pg.generate(suffix='2')
    # Test greedy
    r3 = utils.filter_obj([f_pg, f_pg2], conftest.test_pg_name, 'name')
    assert isinstance(r3, list)
    # Test not greedy
    r4 = utils.filter_obj([f_pg, f_pg2], conftest.test_pg_name, 'name',
                          greedy=False)
    assert isinstance(r4, nifi.ProcessGroupEntity)
    r5 = utils.filter_obj([], '', '')
    assert r5 is None


def test_filter_obj_exact_name_is_case_sensitive():
    """An exact (non-greedy) name lookup matches the same name and case only."""
    services = [
        nifi.ControllerServiceEntity(id=f"id-{n}", component=nifi.ControllerServiceDTO(name=n))
        for n in ("CSV Reader", "csv reader", "CSV Reader Extra")
    ]
    assert utils.filter_obj(services, "CSV Reader", "name", greedy=False) is services[0]
    assert utils.filter_obj(services, "CSV READER", "name", greedy=False) is None


def test_wait_to_complete(monkeypatch):
    """Polling returns the truthy result, forwards arguments, and honors timing."""
    from types import SimpleNamespace
    ticks = iter([0, 0, 1])
    sleeps = []
    calls = []
    result = object()
    monkeypatch.setattr(utils, 'time', SimpleNamespace(
        time=lambda: next(ticks), sleep=sleeps.append))

    def check(value, *, marker):
        calls.append((value, marker))
        return result if len(calls) == 2 else False

    assert utils.wait_to_complete(check, 'value', marker='test',
                                  nipyapi_delay=0.25, nipyapi_max_wait=2) is result
    assert calls == [('value', 'test'), ('value', 'test')]
    assert sleeps == [0.25]


def test_wait_to_complete_timeout_and_error():
    """The existing polling utility propagates callback errors and raises on timeout."""
    def pending():
        return False

    with pytest.raises(ValueError, match='Timed Out'):
        utils.wait_to_complete(pending, nipyapi_max_wait=0)

    def failed():
        raise RuntimeError('poll failed')

    with pytest.raises(RuntimeError, match='poll failed'):
        utils.wait_to_complete(failed)


@pytest.mark.parametrize('scenario', [
    'success', 'server', 'delete_error', 'server_delete_error',
    'timeout', 'poll_error', 'interrupt',
])
def test_wait_for_request(scenario):
    """Only observed completion allows cleanup; terminal failures retain precedence.

    Fake request states follow NiFi's StandardAsynchronousWebRequest: failures and
    cancellations are reported as complete with failure_reason.
    """
    entity_type = nifi.ParameterContextUpdateRequestEntity
    dto_type = nifi.ParameterContextUpdateRequestDTO
    events = []
    completed = dto_type(complete=True, failure_reason=(
        'request failed' if scenario in ('server', 'server_delete_error') else None))
    pending = dto_type(complete=False)
    responses = (itertools.repeat(pending) if scenario == 'timeout'
                 else iter([pending, completed]))
    poll_error = RuntimeError('poll failed')
    delete_error = RuntimeError('delete failed')

    def get_request():
        events.append('poll')
        if scenario == 'poll_error':
            raise poll_error
        if scenario == 'interrupt':
            raise KeyboardInterrupt('interrupted')
        return entity_type(request=next(responses))

    def delete_request():
        events.append('delete')
        if scenario in ('delete_error', 'server_delete_error'):
            raise delete_error

    kwargs = {'nipyapi_delay': 0, 'nipyapi_max_wait': 0.05 if scenario == 'timeout' else 1}
    if scenario in ('server', 'server_delete_error'):
        with pytest.raises(ValueError, match='^request failed$'):
            utils.wait_for_request(get_request, delete_request, **kwargs)
    elif scenario in ('poll_error', 'delete_error'):
        # Cleanup errors must not be confused with an exception in the caller.
        try:
            raise LookupError('unrelated caller error')
        except LookupError:
            with pytest.raises(RuntimeError) as failed:
                utils.wait_for_request(get_request, delete_request, **kwargs)
        assert failed.value is (poll_error if scenario == 'poll_error' else delete_error)
    elif scenario == 'interrupt':
        with pytest.raises(KeyboardInterrupt, match='interrupted'):
            utils.wait_for_request(get_request, delete_request, **kwargs)
    elif scenario == 'timeout':
        with pytest.raises(ValueError, match='Timed Out'):
            utils.wait_for_request(get_request, delete_request, **kwargs)
    else:
        assert utils.wait_for_request(get_request, delete_request, **kwargs) is completed
    if scenario == 'timeout':
        # A request polled while still pending is never deleted (DELETE would cancel it).
        assert 'poll' in events and 'delete' not in events
    elif scenario in ('interrupt', 'poll_error'):
        assert events == ['poll']
    else:
        assert events == ['poll', 'poll', 'delete']


@pytest.mark.parametrize('scenario', ['success', 'server'])
def test_wait_for_request_named_fields(scenario):
    """A drop request names its DTO attribute and completion field."""
    events = []
    finished = nifi.DropRequestDTO(finished=True, failure_reason=(
        'drop failed' if scenario == 'server' else None))
    responses = iter([nifi.DropRequestDTO(finished=False), finished])

    def get_request():
        events.append('poll')
        return nifi.DropRequestEntity(drop_request=next(responses))

    kwargs = {'nipyapi_delay': 0, 'nipyapi_max_wait': 1,
              'request_attr': 'drop_request', 'complete_attr': 'finished'}
    if scenario == 'server':
        with pytest.raises(ValueError, match='^drop failed$'):
            utils.wait_for_request(get_request, lambda: events.append('delete'), **kwargs)
    else:
        assert utils.wait_for_request(
            get_request, lambda: events.append('delete'), **kwargs) is finished
    assert events == ['poll', 'poll', 'delete']


def test_wait_for_request_timing(monkeypatch):
    """Delegate timing to the existing polling utility, with runtime defaults."""
    timings = []
    request = nifi.VerifyConfigRequestDTO(complete=True)

    def wait(check, **kwargs):
        timings.append(kwargs)
        return check()

    monkeypatch.setattr(utils, 'wait_to_complete', wait)
    monkeypatch.setattr(conftest.nipyapi.config, 'short_retry_delay', 0.25)
    monkeypatch.setattr(conftest.nipyapi.config, 'short_max_wait', 7)
    get_request = lambda: nifi.VerifyConfigRequestEntity(request=request)
    utils.wait_for_request(get_request, lambda: None)
    utils.wait_for_request(get_request, lambda: None, nipyapi_delay=1, nipyapi_max_wait=99)
    assert timings == [
        {'nipyapi_delay': 0.25, 'nipyapi_max_wait': 7},
        {'nipyapi_delay': 1, 'nipyapi_max_wait': 99},
    ]


def test_needs_property_write():
    """Only a differing or sensitive requested property needs a write."""
    component = nifi.ControllerServiceDTO(
        properties={'Greeting': 'hi', 'Password': '********', 'Other': 'x'},
        descriptors={'Password': nifi.PropertyDescriptorDTO(name='Password', sensitive=True)})
    assert not utils.needs_property_write(component, None)
    assert not utils.needs_property_write(component, {'Greeting': 'hi'})
    assert utils.needs_property_write(component, {'Greeting': 'hello'})
    assert utils.needs_property_write(component, {'Password': '********'})
    assert utils.needs_property_write(component, {'New': 'value'})


def test_needs_property_write_non_string_values():
    """A number or bool is compared as the string NiFi stores, so an unchanged rerun is no write."""
    component = nifi.ControllerServiceDTO(
        properties={'Size': '5', 'Enabled': 'true', 'Unset': None}, descriptors={})
    assert not utils.needs_property_write(component, {'Size': 5, 'Enabled': True, 'Unset': None})
    assert utils.needs_property_write(component, {'Size': 6})
    assert utils.needs_property_write(component, {'Enabled': False})
    assert utils.needs_property_write(component, {'Size': None})


def test_wait_for_validation_settles(monkeypatch):
    """Polls past VALIDATING and returns the entity once validation settles."""
    # Zero delay keeps the polling fast; the delay is not under test
    monkeypatch.setattr(conftest.nipyapi.config, 'short_retry_delay', 0)
    states = iter(['VALIDATING', 'VALIDATING', 'VALID'])

    def settling():
        return nifi.ProcessorEntity(
            component=nifi.ProcessorDTO(validation_status=next(states)))

    assert utils.wait_for_validation(
        settling, nipyapi_max_wait=1).component.validation_status == 'VALID'


def test_wait_for_validation_times_out(monkeypatch):
    """Raises once the wait expires while the component is still VALIDATING."""
    monkeypatch.setattr(conftest.nipyapi.config, 'short_retry_delay', 0)

    def pending():
        return nifi.ControllerServiceEntity(
            component=nifi.ControllerServiceDTO(validation_status='VALIDATING'))

    with pytest.raises(ValueError, match='Timed Out'):
        utils.wait_for_validation(pending, nipyapi_max_wait=0.05)


def test_wait_for_validation_live(fix_cont):
    """Returns the refreshed entity for a real controller service."""
    cont = fix_cont()
    result = utils.wait_for_validation(
        lambda: conftest.nipyapi.canvas.get_controller(cont.id, 'id'))
    assert result.id == cont.id
    assert result.component.validation_status != 'VALIDATING'


class TestIsUuid:
    """Tests for the is_uuid utility function."""

    def test_valid_uuid_lowercase(self):
        """Test that lowercase UUIDs are recognized."""
        assert utils.is_uuid("550e8400-e29b-41d4-a716-446655440000") is True
        assert utils.is_uuid("00000000-0000-0000-0000-000000000000") is True
        assert utils.is_uuid("ffffffff-ffff-ffff-ffff-ffffffffffff") is True

    def test_valid_uuid_uppercase(self):
        """Test that uppercase UUIDs are recognized."""
        assert utils.is_uuid("550E8400-E29B-41D4-A716-446655440000") is True
        assert utils.is_uuid("FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF") is True

    def test_valid_uuid_mixed_case(self):
        """Test that mixed case UUIDs are recognized."""
        assert utils.is_uuid("550E8400-e29b-41D4-a716-446655440000") is True

    def test_invalid_uuid_wrong_length(self):
        """Test that wrong length strings are rejected."""
        assert utils.is_uuid("550e8400-e29b-41d4-a716-44665544000") is False  # too short
        assert utils.is_uuid("550e8400-e29b-41d4-a716-4466554400000") is False  # too long
        assert utils.is_uuid("550e8400e29b41d4a716446655440000") is False  # no dashes

    def test_invalid_uuid_wrong_format(self):
        """Test that wrong format strings are rejected."""
        assert utils.is_uuid("550e8400-e29b-41d4-a716446655440000") is False  # missing dash
        assert utils.is_uuid("550e8400-e29b41d4-a716-446655440000") is False  # wrong position

    def test_invalid_uuid_non_hex(self):
        """Test that non-hex characters are rejected."""
        assert utils.is_uuid("550g8400-e29b-41d4-a716-446655440000") is False  # 'g' invalid
        assert utils.is_uuid("550e8400-xxxx-41d4-a716-446655440000") is False  # 'x' invalid

    def test_non_string_types(self):
        """Test that non-string types return False."""
        assert utils.is_uuid(None) is False
        assert utils.is_uuid(123) is False
        assert utils.is_uuid(["550e8400-e29b-41d4-a716-446655440000"]) is False
        assert utils.is_uuid({"uuid": "550e8400-e29b-41d4-a716-446655440000"}) is False

    def test_empty_string(self):
        """Test that empty string returns False."""
        assert utils.is_uuid("") is False

    def test_registry_client_name_vs_id(self):
        """Test distinguishing registry client names from IDs."""
        # These look like names, not UUIDs
        assert utils.is_uuid("my-registry-client") is False
        assert utils.is_uuid("GitHub-FlowRegistry") is False
        assert utils.is_uuid("test-action-client") is False

        # This is a UUID
        assert utils.is_uuid("59c45063-019b-1000-d14f-fc1f5a10994c") is True


def test_check_version():
    # We expect the passed version to be older than the system version, and
    # the response to therefore be -1 (older/negative, newer/positive)

    # minimum version test
    assert utils.check_version('1.1.2') <= 0
    # Check equivalence
    assert utils.check_version('1.2.3', '1.2.3') == 0
    # base is older than comp
    assert utils.check_version('1.1.3', '1.2.3') == -1
    # base is newer than comp
    assert utils.check_version('1.2.3', '0.2.3') == 1
    # Check RC
    assert utils.check_version('1.0.0-rc1', '1.0.0') == 0
    # Check that snapshots are disregarded
    assert utils.check_version('1.11.0', '1.13.0-SNAPSHOT') == -1
    assert utils.check_version('1.11.0', "1.11.0-SNAPSHOT") == 0
    assert utils.check_version('1.11.0', "1.10.0-SNAPSHOT") == 1
    # Check current version
    assert utils.check_version(
        system.get_nifi_version_info().ni_fi_version
    ) == 0
    # Check 2.0.0-M4
    assert utils.check_version('2.0.0-M4', '2', service='nifi') == 0
    assert utils.check_version('2', '2.0.0-M4') == 0
    # Check 2.x vs 1.x
    assert utils.check_version('2.0.0-M4', '1.13.0') == 1
    assert utils.check_version('1.13.0', '2.0.0-M4') == -1


def test_validate_parameters_versioning_support_noop():
    # Should be a no-op; legacy warnings removed due to 2.x floor
    assert utils.validate_parameters_versioning_support() is None


@conftest.requires_registry
def test_get_registry_version_info_string():
    ver = system.get_registry_version_info()
    assert isinstance(ver, str) and len(ver) > 0


def test_platform_minimum_versions():
    # Both services should be 2.x or newer in supported environments
    assert utils.check_version('2', service='nifi') <= 0
    assert utils.check_version('2', service='registry') <= 0


class TestResolveRelativePaths:
    """Test path resolution utility function."""

    def test_resolve_relative_path(self):
        """Test resolving relative path to absolute."""
        result = utils.resolve_relative_paths('certs/ca.pem')

        # Should be absolute path
        assert os.path.isabs(result)
        # Should end with our relative path
        assert result.endswith('certs/ca.pem')

    def test_preserve_absolute_path(self):
        """Test that absolute paths are preserved unchanged."""
        absolute_path = '/etc/ssl/certs/ca.pem'
        result = utils.resolve_relative_paths(absolute_path)

        assert result == absolute_path

    def test_handle_none_input(self):
        """Test that None input returns None."""
        result = utils.resolve_relative_paths(None)
        assert result is None

    def test_handle_empty_string(self):
        """Test that empty string input returns empty string."""
        result = utils.resolve_relative_paths('')
        assert result == ''

    def test_handle_whitespace_only(self):
        """Test that whitespace-only string returns unchanged."""
        whitespace_path = '   '
        result = utils.resolve_relative_paths(whitespace_path)
        assert result == whitespace_path

    def test_custom_root_path(self):
        """Test using custom root path."""
        custom_root = '/custom/root'
        result = utils.resolve_relative_paths('certs/ca.pem', custom_root)

        expected = os.path.join(custom_root, 'certs/ca.pem')
        assert result == expected

    def test_custom_root_preserves_absolute(self):
        """Test that custom root doesn't affect absolute paths."""
        absolute_path = '/etc/ssl/certs/ca.pem'
        custom_root = '/custom/root'
        result = utils.resolve_relative_paths(absolute_path, custom_root)

        assert result == absolute_path

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix path tests")
    def test_unix_path_resolution(self):
        """Test Unix-style path resolution."""
        result = utils.resolve_relative_paths('resources/certs/ca.pem')

        # Should be absolute Unix path
        assert result.startswith('/')
        assert 'resources/certs/ca.pem' in result

    def test_project_root_default(self):
        """Test that default root uses PROJECT_ROOT_DIR parent."""
        import nipyapi.config

        result = utils.resolve_relative_paths('test/path')
        expected_root = os.path.dirname(nipyapi.config.PROJECT_ROOT_DIR)
        expected = os.path.join(expected_root, 'test/path')

        assert result == expected


class TestIsEndpointUp:
    """Test the is_endpoint_up function with various response scenarios."""

    def test_success_status_codes(self):
        """Test that success status codes (200-399) return True."""
        import unittest.mock
        import requests

        test_cases = [200, 201, 204, 301, 302, 399]

        for status_code in test_cases:
            with unittest.mock.patch('requests.get') as mock_get:
                mock_response = unittest.mock.Mock()
                mock_response.status_code = status_code
                mock_get.return_value = mock_response

                result = utils.is_endpoint_up('http://test-url')
                assert result is True, f"Status {status_code} should return True"

    def test_auth_error_status_codes(self):
        """Test that auth error codes (401, 403) return True (service ready for auth)."""
        import unittest.mock
        import requests

        test_cases = [401, 403]

        for status_code in test_cases:
            with unittest.mock.patch('requests.get') as mock_get:
                mock_response = unittest.mock.Mock()
                mock_response.status_code = status_code
                mock_get.return_value = mock_response

                result = utils.is_endpoint_up('http://test-url')
                assert result is True, f"Auth error {status_code} should return True"

    def test_server_error_status_codes(self):
        """Test that server error codes (4xx except 401/403, 5xx) return False."""
        import unittest.mock
        import requests

        test_cases = [400, 404, 405, 500, 502, 503]

        for status_code in test_cases:
            with unittest.mock.patch('requests.get') as mock_get:
                mock_response = unittest.mock.Mock()
                mock_response.status_code = status_code
                mock_get.return_value = mock_response

                result = utils.is_endpoint_up('http://test-url')
                assert result is False, f"Error status {status_code} should return False"

    def test_ssl_cert_error_returns_true(self):
        """Test that SSL certificate errors return True (service up, cert issues)."""
        import unittest.mock
        import requests

        cert_errors = [
            "CERTIFICATE_VERIFY_FAILED",
            "certificate verify failed",
            "WRONG_VERSION_NUMBER"
        ]

        for error_msg in cert_errors:
            with unittest.mock.patch('requests.get') as mock_get:
                mock_get.side_effect = requests.exceptions.SSLError(error_msg)

                result = utils.is_endpoint_up('https://test-url')
                assert result is True, f"SSL cert error '{error_msg}' should return True"

    def test_ssl_handshake_error_returns_false(self):
        """Test that SSL handshake errors return False (service not ready)."""
        import unittest.mock
        import requests

        handshake_errors = [
            "UNEXPECTED_EOF_WHILE_READING",
            "CONNECTION_RESET_BY_PEER",
            "SSL handshake failed"
        ]

        for error_msg in handshake_errors:
            with unittest.mock.patch('requests.get') as mock_get:
                mock_get.side_effect = requests.exceptions.SSLError(error_msg)

                result = utils.is_endpoint_up('https://test-url')
                assert result is False, f"SSL handshake error '{error_msg}' should return False"

    def test_read_timeout_error_returns_false(self):
        """Test that read timeout errors return False (service not ready)."""
        import unittest.mock
        import requests

        with unittest.mock.patch('requests.get') as mock_get:
            mock_get.side_effect = requests.exceptions.ReadTimeout("Read timeout")

            result = utils.is_endpoint_up('https://test-url')
            assert result is False, "Read timeout should return False"

    def test_connection_error_returns_false(self):
        """Test that connection errors return False (service down)."""
        import unittest.mock
        import requests

        with unittest.mock.patch('requests.get') as mock_get:
            mock_get.side_effect = requests.ConnectionError("Connection failed")

            result = utils.is_endpoint_up('http://test-url')
            assert result is False, "Connection errors should return False"

    def test_empty_status_code(self):
        """Test that empty/None status codes return False."""
        import unittest.mock

        with unittest.mock.patch('requests.get') as mock_get:
            mock_response = unittest.mock.Mock()
            mock_response.status_code = None
            mock_get.return_value = mock_response

            result = utils.is_endpoint_up('http://test-url')
            assert result is False, "Empty status code should return False"


class TestGetenvBool:
    """Tests for the getenv_bool utility function."""

    def setup_method(self):
        """Clean up environment variables before each test."""
        self.test_var = 'NIPYAPI_TEST_BOOL_VAR'
        if self.test_var in os.environ:
            del os.environ[self.test_var]

    def teardown_method(self):
        """Clean up environment variables after each test."""
        if self.test_var in os.environ:
            del os.environ[self.test_var]

    def test_falsy_values_return_false(self):
        """Test that standard falsy string values return False."""
        falsy_values = ['0', 'false', 'False', 'FALSE', 'no', 'No', 'NO', 'off', 'Off', 'OFF']

        for value in falsy_values:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is False, f"'{value}' should return False"

    def test_empty_string_returns_false(self):
        """Test that empty string returns False."""
        os.environ[self.test_var] = ''
        result = utils.getenv_bool(self.test_var)
        assert result is False, "Empty string should return False"

    def test_truthy_values_return_true(self):
        """Test that non-falsy string values return True."""
        truthy_values = ['1', 'true', 'True', 'TRUE', 'yes', 'Yes', 'YES', 'on', 'On', 'ON', 'anything']

        for value in truthy_values:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is True, f"'{value}' should return True"

    def test_unset_variable_returns_none(self):
        """Test that unset variable returns None."""
        result = utils.getenv_bool(self.test_var)
        assert result is None, "Unset variable should return None"

    def test_unset_variable_with_default_returns_default(self):
        """Test that unset variable returns default value when provided."""
        result = utils.getenv_bool(self.test_var, default=True)
        assert result is True, "Unset variable should return default True"

        result = utils.getenv_bool(self.test_var, default=False)
        assert result is False, "Unset variable should return default False"

    def test_set_variable_ignores_default(self):
        """Test that set variable ignores default value."""
        os.environ[self.test_var] = '1'
        result = utils.getenv_bool(self.test_var, default=False)
        assert result is True, "Set variable should ignore default"

        os.environ[self.test_var] = '0'
        result = utils.getenv_bool(self.test_var, default=True)
        assert result is False, "Set variable should ignore default"

    def test_case_insensitive_parsing(self):
        """Test that boolean parsing is case-insensitive."""
        test_cases = [
            ('false', False), ('FALSE', False), ('False', False),
            ('true', True), ('TRUE', True), ('True', True),
            ('no', False), ('NO', False), ('No', False),
            ('yes', True), ('YES', True), ('Yes', True),
            ('off', False), ('OFF', False), ('Off', False),
            ('on', True), ('ON', True), ('On', True),
        ]

        for value, expected in test_cases:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is expected, f"'{value}' should return {expected}"

    def test_whitespace_handling(self):
        """Test that whitespace doesn't affect parsing."""
        test_cases = [
            (' 0 ', False),
            (' false ', False),
            (' 1 ', True),
            (' true ', True),
            ('   ', False),  # whitespace-only string should be False
        ]

        for value, expected in test_cases:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is expected, f"'{value}' should return {expected}"

    def test_real_world_ssl_verification_examples(self):
        """Test with real-world SSL verification scenarios."""
        # Common ways to disable SSL verification
        disable_values = ['0', 'false', 'no', 'off', 'False', 'NO', 'OFF']
        for value in disable_values:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is False, f"SSL verification should be disabled for '{value}'"

        # Common ways to enable SSL verification
        enable_values = ['1', 'true', 'yes', 'on', 'True', 'YES', 'ON', 'enable']
        for value in enable_values:
            os.environ[self.test_var] = value
            result = utils.getenv_bool(self.test_var)
            assert result is True, f"SSL verification should be enabled for '{value}'"


class TestParseBool:
    """Tests for the parse_bool utility function."""

    def test_string_falsy_values_return_false(self):
        """Test that standard falsy string values return False."""
        falsy_values = ['0', 'false', 'False', 'FALSE', 'no', 'No', 'NO',
                        'off', 'Off', 'OFF', 'n', 'N']

        for value in falsy_values:
            result = utils.parse_bool(value)
            assert result is False, f"'{value}' should return False"

    def test_empty_string_returns_false(self):
        """Test that empty string returns False."""
        result = utils.parse_bool('')
        assert result is False, "Empty string should return False"

    def test_string_truthy_values_return_true(self):
        """Test that non-falsy string values return True."""
        truthy_values = ['1', 'true', 'True', 'TRUE', 'yes', 'Yes', 'YES',
                         'on', 'On', 'ON', 'y', 'Y', 'anything', 'enable']

        for value in truthy_values:
            result = utils.parse_bool(value)
            assert result is True, f"'{value}' should return True"

    def test_bool_passthrough(self):
        """Test that actual boolean values pass through unchanged."""
        assert utils.parse_bool(True) is True
        assert utils.parse_bool(False) is False

    def test_none_returns_default(self):
        """Test that None returns the default value."""
        assert utils.parse_bool(None) is None
        assert utils.parse_bool(None, default=True) is True
        assert utils.parse_bool(None, default=False) is False

    def test_default_ignored_for_non_none(self):
        """Test that default is ignored when value is not None."""
        assert utils.parse_bool('false', default=True) is False
        assert utils.parse_bool('true', default=False) is True
        assert utils.parse_bool(False, default=True) is False
        assert utils.parse_bool(True, default=False) is True

    def test_case_insensitive_parsing(self):
        """Test that boolean parsing is case-insensitive."""
        test_cases = [
            ('false', False), ('FALSE', False), ('False', False),
            ('true', True), ('TRUE', True), ('True', True),
            ('no', False), ('NO', False), ('No', False),
            ('yes', True), ('YES', True), ('Yes', True),
            ('off', False), ('OFF', False), ('Off', False),
            ('on', True), ('ON', True), ('On', True),
        ]

        for value, expected in test_cases:
            result = utils.parse_bool(value)
            assert result is expected, f"'{value}' should return {expected}"

    def test_whitespace_handling(self):
        """Test that whitespace doesn't affect parsing."""
        test_cases = [
            (' 0 ', False),
            (' false ', False),
            (' 1 ', True),
            (' true ', True),
            ('   ', False),  # whitespace-only string should be False
        ]

        for value, expected in test_cases:
            result = utils.parse_bool(value)
            assert result is expected, f"'{value}' should return {expected}"

    def test_cli_fire_gotcha_scenario(self):
        """Test the specific CLI fire gotcha: --flag=false passed as string 'false'."""
        # This is the main use case: fire passes --flag=false as string "false"
        # which is truthy in Python, but parse_bool correctly returns False
        result = utils.parse_bool("false")
        assert result is False, "String 'false' from CLI should return False"

        result = utils.parse_bool("False")
        assert result is False, "String 'False' from CLI should return False"

        result = utils.parse_bool("FALSE")
        assert result is False, "String 'FALSE' from CLI should return False"

    def test_other_types_use_python_truthiness(self):
        """Test that other types use Python's built-in truthiness."""
        # Non-zero numbers are truthy
        assert utils.parse_bool(1) is True
        assert utils.parse_bool(42) is True
        assert utils.parse_bool(-1) is True

        # Zero is falsy
        assert utils.parse_bool(0) is False

        # Non-empty list is truthy
        assert utils.parse_bool([1, 2, 3]) is True

        # Empty list is falsy
        assert utils.parse_bool([]) is False


class TestParseJson:
    """Tests for the parse_json utility function."""

    def test_string_is_parsed(self):
        """JSON strings are parsed to the expected type."""
        assert utils.parse_json('{"a": "1"}', 'parameters', dict) == {'a': '1'}
        assert utils.parse_json('["a", "b"]', 'names', list) == ['a', 'b']

    def test_parsed_value_passthrough(self):
        """Values fire has already parsed pass through unchanged."""
        assert utils.parse_json({'a': 1}, 'parameters', dict) == {'a': 1}
        assert utils.parse_json(['a'], 'names', list) == ['a']
        assert utils.parse_json({}, 'parameters', dict) == {}

    def test_none_and_empty_string_return_none(self):
        """An unset value or empty environment variable is None."""
        assert utils.parse_json(None, 'names', list) is None
        assert utils.parse_json('', 'names', list) is None

    def test_invalid_json_raises(self):
        """Invalid JSON names the argument."""
        with pytest.raises(ValueError, match='Invalid JSON in parameters'):
            utils.parse_json('{', 'parameters', dict)

    def test_wrong_type_raises(self):
        """A result of the wrong type names the argument and expected type."""
        with pytest.raises(ValueError, match='parameters must be a JSON object with key-value pairs'):
            utils.parse_json('["a"]', 'parameters', dict)
        with pytest.raises(ValueError, match='names must be a JSON list'):
            utils.parse_json('"a"', 'names', list)
        with pytest.raises(ValueError, match='names must be a JSON list'):
            utils.parse_json({'a': 1}, 'names', list)


class TestSetEndpoint:
    """Test class for set_endpoint function."""

    def teardown_method(self):
        """Restore authentication state after each test."""
        # CRITICAL: Always restore authentication state to avoid breaking subsequent tests
        profiles.switch(conftest.ACTIVE_PROFILE)

    def test_basic_nifi_endpoint_setting(self):
        """Test basic NiFi endpoint setting functionality."""
        result = utils.set_endpoint("http://localhost:8080/nifi-api", ssl=False, login=False)
        assert result is True
        assert config.nifi_config.host == "http://localhost:8080/nifi-api"

    def test_basic_registry_endpoint_setting(self):
        """Test basic Registry endpoint setting functionality."""
        result = utils.set_endpoint("http://localhost:18080/nifi-registry-api", ssl=False, login=False)
        assert result is True
        assert config.registry_config.host == "http://localhost:18080/nifi-registry-api"

    def test_trailing_slash_removal(self):
        """Test that trailing slashes are removed from endpoints."""
        result = utils.set_endpoint("http://localhost:8080/nifi-api/", ssl=False, login=False)
        assert result is True
        assert config.nifi_config.host == "http://localhost:8080/nifi-api"

    def test_invalid_endpoint_error(self):
        """Test error handling for invalid endpoints."""
        with pytest.raises(ValueError, match="Endpoint not recognised"):
            utils.set_endpoint("http://localhost:8080/invalid-api", ssl=False, login=False)

    def test_backwards_compatibility_positional_args(self):
        """Test backwards compatibility with positional arguments."""
        result = utils.set_endpoint("http://localhost:8080/nifi-api", False, False)
        assert result is True
        assert config.nifi_config.host == "http://localhost:8080/nifi-api"

    def test_mixed_positional_and_keyword_args(self):
        """Test mixing positional and keyword arguments."""
        result = utils.set_endpoint("http://localhost:8080/nifi-api", False, login=False)
        assert result is True
        assert config.nifi_config.host == "http://localhost:8080/nifi-api"

    def test_service_detection_nifi_vs_registry(self):
        """Test that nifi vs registry endpoints are detected correctly."""
        # Test NiFi detection
        utils.set_endpoint("http://localhost:8080/nifi-api", ssl=False, login=False)
        assert config.nifi_config.host == "http://localhost:8080/nifi-api"

        # Test Registry detection
        utils.set_endpoint("http://localhost:18080/nifi-registry-api", ssl=False, login=False)
        assert config.registry_config.host == "http://localhost:18080/nifi-registry-api"

    @patch('nipyapi.utils.enforce_min_ver')
    def test_http_login_warning(self, mock_enforce_ver):
        """Test that HTTP login attempts show warnings."""
        import unittest.mock

        # Mock the version check to isolate the HTTP login warning
        mock_enforce_ver.return_value = False

        with unittest.mock.patch('nipyapi.utils.log') as mock_log:
            utils.set_endpoint(
                "http://localhost:18080/nifi-registry-api",
                ssl=False,
                login=True,
                username="test",
                password="test"
            )

            # Should log warning about HTTP login
            mock_log.warning.assert_called_once()
            warning_msg = mock_log.warning.call_args[0][0]
            assert "Consider using HTTPS" in warning_msg

    @patch('nipyapi.security.service_login')
    def test_https_ssl_login_behavior(self, mock_login):
        """Test that HTTPS + ssl=True + login=True calls service_login."""
        mock_login.return_value = True

        utils.set_endpoint(
            "https://localhost:9443/nifi-api",
            ssl=True,
            login=True,
            username="test",
            password="test"
        )

        mock_login.assert_called_once_with("nifi", username="test", password="test")

    @patch('nipyapi.security.service_login')
    def test_https_no_ssl_no_login(self, mock_login):
        """Test that HTTPS + ssl=False + login=True does not call service_login."""
        utils.set_endpoint(
            "https://localhost:9443/nifi-api",
            ssl=False,
            login=True,
            username="test",
            password="test"
        )

        # Should NOT call service_login when ssl=False
        mock_login.assert_not_called()

    @patch('nipyapi.utils.enforce_min_ver')
    def test_version_check_called(self, mock_enforce_ver):
        """Test that version enforcement is called."""
        result = utils.set_endpoint("http://localhost:8080/nifi-api", ssl=False, login=False)
        assert result is True
        mock_enforce_ver.assert_called_once_with("2", service="nifi")

    @patch('nipyapi.utils.enforce_min_ver')
    def test_version_check_failure_ignored(self, mock_enforce_ver):
        """Test that version check failures don't break set_endpoint."""
        mock_enforce_ver.side_effect = Exception("Version check failed")

        result = utils.set_endpoint("http://localhost:8080/nifi-api", ssl=False, login=False)
        assert result is True  # Should still succeed despite version check failure


class TestResolveScheduleState:
    """Tests for the resolve_schedule_state utility function."""

    def test_bool_true_returns_true_state(self):
        """Test that True returns the true_state."""
        result = utils.resolve_schedule_state(True, "RUNNING", "STOPPED")
        assert result == "RUNNING"

        result = utils.resolve_schedule_state(True, "ENABLED", "DISABLED")
        assert result == "ENABLED"

    def test_bool_false_returns_false_state(self):
        """Test that False returns the false_state."""
        result = utils.resolve_schedule_state(False, "RUNNING", "STOPPED")
        assert result == "STOPPED"

        result = utils.resolve_schedule_state(False, "ENABLED", "DISABLED")
        assert result == "DISABLED"

    def test_string_valid_state_uppercase(self):
        """Test that valid state strings are accepted (uppercase)."""
        states = ("RUNNING", "STOPPED", "DISABLED", "RUN_ONCE")
        result = utils.resolve_schedule_state("RUNNING", "RUNNING", "STOPPED", states)
        assert result == "RUNNING"

        result = utils.resolve_schedule_state("RUN_ONCE", "RUNNING", "STOPPED", states)
        assert result == "RUN_ONCE"

    def test_string_valid_state_lowercase(self):
        """Test that valid state strings are case-insensitive."""
        states = ("RUNNING", "STOPPED", "DISABLED", "RUN_ONCE")
        result = utils.resolve_schedule_state("running", "RUNNING", "STOPPED", states)
        assert result == "RUNNING"

        result = utils.resolve_schedule_state("run_once", "RUNNING", "STOPPED", states)
        assert result == "RUN_ONCE"

    def test_string_invalid_state_raises(self):
        """Test that invalid state strings raise ValueError."""
        states = ("RUNNING", "STOPPED", "DISABLED")
        with pytest.raises(ValueError, match="scheduled must be bool or one of"):
            utils.resolve_schedule_state("BANANA", "RUNNING", "STOPPED", states)

    def test_default_valid_states(self):
        """Test that valid_states defaults to (true_state, false_state)."""
        # Should accept "ENABLED" and "DISABLED"
        result = utils.resolve_schedule_state("ENABLED", "ENABLED", "DISABLED")
        assert result == "ENABLED"

        result = utils.resolve_schedule_state("disabled", "ENABLED", "DISABLED")
        assert result == "DISABLED"

        # Should reject "RUNNING"
        with pytest.raises(ValueError):
            utils.resolve_schedule_state("RUNNING", "ENABLED", "DISABLED")

    def test_invalid_type_raises(self):
        """Test that non-bool/non-string types raise ValueError."""
        with pytest.raises(ValueError, match="scheduled must be bool or one of"):
            utils.resolve_schedule_state(123, "RUNNING", "STOPPED")

        with pytest.raises(ValueError, match="scheduled must be bool or one of"):
            utils.resolve_schedule_state(None, "RUNNING", "STOPPED")

        with pytest.raises(ValueError, match="scheduled must be bool or one of"):
            utils.resolve_schedule_state(["RUNNING"], "RUNNING", "STOPPED")


class TestResolveEntity:
    """Tests for the resolve_entity utility function."""

    def test_invalid_identifier_type_raises(self):
        """Test that invalid identifier_type raises ValueError."""
        class MockEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return None

        with pytest.raises(ValueError, match="Invalid identifier_type"):
            utils.resolve_entity("test", mock_getter, MockEntity, identifier_type="invalid")

    def test_object_input_returns_as_is(self):
        """Test that entity objects of expected_type are returned as-is."""
        class MockEntity:
            id = "test-uuid-1234"

        def mock_getter(identifier, identifier_type="name", greedy=True):
            raise AssertionError("Getter should not be called for object input")

        entity = MockEntity()
        result = utils.resolve_entity(entity, mock_getter, MockEntity)
        assert result is entity

    def test_wrong_type_raises_type_error(self):
        """Test that wrong object type raises TypeError."""
        class ExpectedEntity:
            pass

        class WrongEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            raise AssertionError("Getter should not be called")

        obj = WrongEntity()
        with pytest.raises(TypeError, match="Expected ExpectedEntity or identifier string"):
            utils.resolve_entity(obj, mock_getter, ExpectedEntity)

    def test_dict_raises_type_error(self):
        """Test that dict raises TypeError (caller must pass correct type)."""
        class MockEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            raise AssertionError("Getter should not be called")

        obj = {"id": "test"}
        with pytest.raises(TypeError, match="Expected MockEntity or identifier string"):
            utils.resolve_entity(obj, mock_getter, MockEntity)

    def test_uuid_calls_getter_with_id_type(self):
        """Test that UUID strings call getter with identifier_type='id'."""
        class MockEntity:
            pass

        call_args = []

        def mock_getter(identifier, identifier_type="name", greedy=True):
            call_args.append((identifier, identifier_type, greedy))
            return MockEntity()

        uuid_str = "550e8400-e29b-41d4-a716-446655440000"
        result = utils.resolve_entity(uuid_str, mock_getter, MockEntity)
        assert isinstance(result, MockEntity)
        assert call_args == [(uuid_str, "id", True)]

    def test_name_calls_getter_with_name_type(self):
        """Test that non-UUID strings call getter with identifier_type='name'."""
        class MockEntity:
            pass

        call_args = []

        def mock_getter(identifier, identifier_type="name", greedy=True):
            call_args.append((identifier, identifier_type, greedy))
            return MockEntity()

        result = utils.resolve_entity("MyProcessor", mock_getter, MockEntity)
        assert isinstance(result, MockEntity)
        assert call_args == [("MyProcessor", "name", True)]

    def test_getter_name_lookup_not_supported(self):
        """Test that getters without name support raise appropriate error."""
        class MockEntity:
            pass

        def id_only_getter(identifier):
            return None

        with pytest.raises(ValueError, match="does not support name lookup"):
            utils.resolve_entity(
                "my-entity", id_only_getter, MockEntity, identifier_type="name"
            )

    def test_strict_mode_raises_on_not_found(self):
        """Test that strict=True raises ValueError when entity not found."""
        class MockEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return None

        with pytest.raises(ValueError, match="Not found"):
            utils.resolve_entity("missing", mock_getter, MockEntity, strict=True)

    def test_strict_mode_raises_on_multiple(self):
        """Test that strict=True raises ValueError on multiple matches."""
        class MockEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return [MockEntity(), MockEntity()]

        with pytest.raises(ValueError, match="Ambiguous"):
            utils.resolve_entity("multiple", mock_getter, MockEntity, strict=True)

    def test_non_strict_returns_none(self):
        """Test that strict=False returns None when not found."""
        class MockEntity:
            pass

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return None

        result = utils.resolve_entity("missing", mock_getter, MockEntity, strict=False)
        assert result is None

    def test_non_strict_returns_list(self):
        """Test that strict=False returns list on multiple matches."""
        class MockEntity:
            pass

        entities = [MockEntity(), MockEntity()]

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return entities

        result = utils.resolve_entity("multiple", mock_getter, MockEntity, strict=False)
        assert result == entities

    @pytest.mark.parametrize(
        "strict, found, expected",
        [
            ("ambiguous", None, None),
            ("ambiguous", "one", "one"),
            ("ambiguous", "many", ValueError("Ambiguous")),
            ("missing", None, ValueError("Not found")),
            ("missing", "one", "one"),
            ("missing", "many", "many"),
        ],
    )
    def test_strict_names_one_check(self, strict, found, expected):
        """strict='ambiguous' or 'missing' raises only for that case."""
        class MockEntity:
            pass

        one, many = MockEntity(), [MockEntity(), MockEntity()]
        results = {None: None, "one": one, "many": many}

        def mock_getter(identifier, identifier_type="name", greedy=True):
            return results[found]

        if isinstance(expected, ValueError):
            with pytest.raises(ValueError, match=str(expected)):
                utils.resolve_entity("x", mock_getter, MockEntity, strict=strict)
        else:
            assert utils.resolve_entity("x", mock_getter, MockEntity, strict=strict) is results[expected]

    def test_strict_rejects_unknown_mode(self):
        """An unrecognised strict value is an error, not silently truthy."""
        class MockEntity:
            pass

        with pytest.raises(ValueError, match="strict must be"):
            utils.resolve_entity(
                "x", lambda i, identifier_type="name", greedy=True: None, MockEntity, strict="yes"
            )


class TestResolveEntityIntegration:
    """Integration tests for resolve_entity that require a running NiFi instance."""

    def test_resolve_processor_by_name(self, fix_proc):
        """Test resolving a processor by name."""
        from nipyapi import canvas, nifi
        proc = fix_proc.generate()

        # Resolve by name
        result = utils.resolve_entity(
            proc.status.name, canvas.get_processor, nifi.ProcessorEntity,
            strict=True, identifier_type="name"
        )
        assert result.id == proc.id

        # Cleanup
        canvas.delete_processor(proc, force=True)

    def test_resolve_processor_by_id(self, fix_proc):
        """Test resolving a processor by ID."""
        from nipyapi import canvas, nifi
        proc = fix_proc.generate()

        # Resolve by ID (auto-detected as UUID)
        result = utils.resolve_entity(
            proc.id, canvas.get_processor, nifi.ProcessorEntity, strict=True
        )
        assert result.id == proc.id

        # Cleanup
        canvas.delete_processor(proc, force=True)

    def test_resolve_entity_passthrough(self, fix_proc):
        """Test that entity objects pass through unchanged."""
        from nipyapi import canvas, nifi
        proc = fix_proc.generate()

        # Entity object should pass through without calling getter
        result = utils.resolve_entity(proc, canvas.get_processor, nifi.ProcessorEntity)
        assert result is proc

        # Cleanup
        canvas.delete_processor(proc, force=True)

    def test_resolve_processor_strict_not_found(self):
        """Test that strict mode raises on not found."""
        from nipyapi import canvas, nifi
        with pytest.raises(ValueError, match="Not found"):
            utils.resolve_entity(
                "nonexistent-processor-name-12345",
                canvas.get_processor,
                nifi.ProcessorEntity,
                strict=True,
                identifier_type="name"
            )

    def test_resolve_process_group_by_name(self, fix_pg):
        """Test resolving a process group by name."""
        from nipyapi import canvas, nifi

        # Use fixture with unique suffix to avoid name collisions
        pg = fix_pg.generate(suffix='_resolve_test')

        # Test name resolution (exact match)
        result = utils.resolve_entity(
            pg.component.name, canvas.get_process_group, nifi.ProcessGroupEntity,
            strict=True, identifier_type="name", greedy=False
        )
        assert result.id == pg.id

    def test_resolve_controller_by_name(self, fix_pg):
        """Test resolving a controller by name."""
        from nipyapi import canvas, nifi
        pg = fix_pg.generate()

        # Create a controller with explicit name
        cont_type = canvas.list_all_controller_types()[0]
        controller_name = conftest.test_basename + "resolve_controller"
        cont = canvas.create_controller(
            parent_pg=pg,
            controller=cont_type,
            name=controller_name
        )

        try:
            result = utils.resolve_entity(
                controller_name, canvas.get_controller, nifi.ControllerServiceEntity,
                strict=True, identifier_type="name"
            )
            assert result.id == cont.id
        finally:
            # Cleanup
            canvas.delete_controller(cont, force=True)
            canvas.delete_process_group(pg, force=True)
