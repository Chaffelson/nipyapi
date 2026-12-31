"""Tests for `nipyapi.profiles` module."""

import os
import tempfile
import pytest
from unittest.mock import patch
import nipyapi.profiles
from tests import conftest


class TestLoadProfilesFromFile:
    """Test profile file loading functionality."""

    def test_load_yaml_profiles(self):
        """Test loading profiles from YAML file."""
        yaml_content = """
single-user:
  nifi_url: https://localhost:9444/nifi-api
  nifi_user: einstein
  nifi_pass: password1234

secure-ldap:
  nifi_url: https://localhost:9444/nifi-api
  nifi_user: einstein
  nifi_pass: password
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            profiles = nipyapi.profiles.load_profiles_from_file(yaml_path)

            assert 'single-user' in profiles
            assert 'secure-ldap' in profiles
            assert profiles['single-user']['nifi_url'] == 'https://localhost:9444/nifi-api'
            assert profiles['secure-ldap']['nifi_user'] == 'einstein'
        finally:
            os.unlink(yaml_path)

    def test_load_json_profiles(self):
        """Test loading profiles from JSON file."""
        json_content = """
{
  "single-user": {
    "nifi_url": "https://localhost:9444/nifi-api",
    "nifi_user": "einstein"
  },
  "secure-mtls": {
    "client_cert": "/path/to/cert.pem",
    "client_key": "/path/to/key.pem"
  }
}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write(json_content)
            json_path = f.name

        try:
            profiles = nipyapi.profiles.load_profiles_from_file(json_path)

            assert 'single-user' in profiles
            assert 'secure-mtls' in profiles
            assert profiles['single-user']['nifi_url'] == 'https://localhost:9444/nifi-api'
            assert profiles['secure-mtls']['client_cert'] == '/path/to/cert.pem'
        finally:
            os.unlink(json_path)

    def test_load_nonexistent_file(self):
        """Test loading from nonexistent file raises appropriate error."""
        with pytest.raises(FileNotFoundError):
            nipyapi.profiles.load_profiles_from_file('/nonexistent/path.yml')


class TestDetectAndValidateAuth:
    """Test authentication method detection and validation."""

    def test_detect_oidc_auth_password_flow(self):
        """Test OIDC Resource Owner Password flow detection and validation."""
        config = {
            'oidc_token_endpoint': 'https://keycloak/token',
            'oidc_client_id': 'nipyapi-client',
            'oidc_client_secret': 'secret123',
            'nifi_user': 'einstein',
            'nifi_pass': 'password'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
        )

        assert method == 'oidc'
        assert params['oidc_token_endpoint'] == 'https://keycloak/token'
        assert params['nifi_user'] == 'einstein'
        assert len(params) == 5  # All params including optional username/password

    def test_detect_oidc_auth_client_credentials_flow(self):
        """Test OIDC Client Credentials flow detection and validation."""
        config = {
            'oidc_token_endpoint': 'https://keycloak/token',
            'oidc_client_id': 'nipyapi-client',
            'oidc_client_secret': 'secret123',
            # No nifi_user/nifi_pass - client credentials flow
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
        )

        assert method == 'oidc'
        assert params['oidc_token_endpoint'] == 'https://keycloak/token'
        assert params['oidc_client_id'] == 'nipyapi-client'
        assert params['oidc_client_secret'] == 'secret123'
        assert 'nifi_user' not in params  # Should not include optional params if not provided
        assert 'nifi_pass' not in params
        assert len(params) == 3  # Only required params

    def test_detect_mtls_auth(self):
        """Test mTLS authentication detection and validation."""
        config = {
            'client_cert': '/path/to/cert.pem',
            'client_key': '/path/to/key.pem',
            'client_key_password': 'keypass'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
        )

        assert method == 'mtls'
        assert params['client_cert'] == '/path/to/cert.pem'
        assert params['client_key'] == '/path/to/key.pem'
        assert params['client_key_password'] == 'keypass'

    def test_detect_basic_auth(self):
        """Test basic authentication detection and validation."""
        config = {
            'nifi_user': 'einstein',
            'nifi_pass': 'password1234'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
        )

        assert method == 'basic'
        assert params['nifi_user'] == 'einstein'
        assert params['nifi_pass'] == 'password1234'

    def test_oidc_validation_failure(self):
        """Test OIDC validation fails with missing required params."""
        config = {
            'oidc_token_endpoint': 'https://keycloak/token',
            'oidc_client_id': 'nipyapi-client',
            # Missing oidc_client_secret (required for OIDC)
        }

        with pytest.raises(ValueError, match="NiFi oidc authentication requires"):
            nipyapi.profiles._detect_and_validate_auth(
                config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
            )

    def test_no_valid_auth_method(self):
        """Test error when no valid authentication method is detected."""
        config = {
            'some_random_key': 'value',
            'nifi_user': '',  # Empty string = invalid
        }

        with pytest.raises(ValueError, match="No valid NiFi authentication method detected"):
            nipyapi.profiles._detect_and_validate_auth(
                config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
            )

    def test_empty_string_handling(self):
        """Test that empty strings are treated as missing values."""
        config = {
            'oidc_token_endpoint': '',  # Empty string should not trigger OIDC
            'nifi_user': 'einstein',
            'nifi_pass': 'password'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.NIFI_AUTH_METHODS, 'NiFi'
        )

        # Should fall back to basic auth since OIDC detection fails
        assert method == 'basic'

    def test_registry_auth_detection(self):
        """Test registry-specific authentication detection."""
        config = {
            'registry_user': 'reg_user',
            'registry_pass': 'reg_pass'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        assert method == 'basic'
        assert params['registry_user'] == 'reg_user'
        assert params['registry_pass'] == 'reg_pass'

    def test_registry_unauthenticated_explicit(self):
        """Test explicit unauthenticated method specification for Registry."""
        config = {
            'registry_url': 'http://localhost:18080/nifi-registry-api',
            'registry_auth_method': 'unauthenticated'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        assert method == 'unauthenticated'
        assert params == {}

    def test_registry_unauthenticated_fallback(self):
        """Test auto-detection falls back to unauthenticated when no credentials."""
        config = {
            'registry_url': 'http://localhost:18080/nifi-registry-api',
            'registry_user': None,
            'registry_pass': None
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        assert method == 'unauthenticated'
        assert params == {}

    def test_explicit_method_overrides_auto_detection(self):
        """Test that explicit method specification overrides auto-detection."""
        config = {
            'registry_url': 'http://localhost:18080/nifi-registry-api',
            'registry_auth_method': 'unauthenticated',
            'registry_user': 'testuser',  # These should be ignored
            'registry_pass': 'testpass'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        assert method == 'unauthenticated'
        assert params == {}  # Credentials ignored when explicit method specified

    def test_registry_method_resolution_order_mtls_beats_unauthenticated(self):
        """Test mTLS is detected over unauthenticated when both could apply."""
        config = {
            'registry_url': 'https://localhost:18443/nifi-registry-api',
            'client_cert': '/path/to/cert.pem',
            'client_key': '/path/to/key.pem',
            # No registry_user/registry_pass, so unauthenticated could also match
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        # mTLS should win over unauthenticated
        assert method == 'mtls'
        assert 'client_cert' in params

    def test_registry_method_resolution_order_basic_beats_unauthenticated(self):
        """Test basic auth is detected over unauthenticated when both could apply."""
        config = {
            'registry_url': 'https://localhost:18443/nifi-registry-api',
            'registry_user': 'testuser',
            'registry_pass': 'testpass',
            # No client certs, so unauthenticated could also match
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        # Basic should win over unauthenticated
        assert method == 'basic'
        assert 'registry_user' in params

    def test_registry_method_resolution_order_mtls_beats_basic(self):
        """Test that when both mTLS and basic credentials are present, mTLS wins."""
        config = {
            'registry_url': 'https://localhost:18443/nifi-registry-api',
            'client_cert': '/path/to/cert.pem',
            'client_key': '/path/to/key.pem',
            'registry_user': 'testuser',
            'registry_pass': 'testpass'
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        # mTLS should win when both are present (depends on dictionary iteration order)
        assert method == 'mtls'
        assert 'client_cert' in params
        assert 'registry_user' not in params

    def test_unauthenticated_only_when_no_other_method_matches(self):
        """Test unauthenticated is only selected when no other method can be detected."""
        config = {
            'registry_url': 'http://localhost:18080/nifi-registry-api',
            # Deliberately incomplete credentials that don't match any method
            'registry_user': 'testuser',  # Missing registry_pass
            'client_cert': '/path/to/cert.pem',  # Missing client_key
        }

        method, params = nipyapi.profiles._detect_and_validate_auth(
            config, nipyapi.profiles.REGISTRY_AUTH_METHODS, 'Registry'
        )

        # Should fall back to unauthenticated since other methods can't be fully detected
        assert method == 'unauthenticated'
        assert params == {}


class TestResolveProfileConfig:
    """Test complete profile configuration resolution with environment variables."""

    def test_resolve_profile_basic(self):
        """Test basic profile resolution."""
        yaml_content = """
single-user:
  nifi_url: https://localhost:9444/nifi-api
  nifi_user: einstein
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.resolve_profile_config(profile_name='single-user', profiles_file_path=yaml_path)

            assert config['nifi_url'] == 'https://localhost:9444/nifi-api'
            assert config['nifi_user'] == 'einstein'
            assert config['profile'] == 'single-user'
        finally:
            os.unlink(yaml_path)

    def test_env_variable_overrides(self):
        """Test that environment variables override profile values."""
        yaml_content = """
single-user:
  nifi_url: https://localhost:9444/nifi-api
  nifi_user: einstein
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            # Set environment variables
            old_url = os.environ.get('NIFI_API_ENDPOINT')
            old_user = os.environ.get('NIFI_USERNAME')
            os.environ['NIFI_API_ENDPOINT'] = 'https://override:9443/nifi-api'
            os.environ['NIFI_USERNAME'] = 'override_user'

            config = nipyapi.profiles.resolve_profile_config(profile_name='single-user', profiles_file_path=yaml_path)

            # Environment variables should override profile values
            assert config['nifi_url'] == 'https://override:9443/nifi-api'
            assert config['nifi_user'] == 'override_user'
        finally:
            # Clean up environment
            if old_url is not None:
                os.environ['NIFI_API_ENDPOINT'] = old_url
            else:
                os.environ.pop('NIFI_API_ENDPOINT', None)
            if old_user is not None:
                os.environ['NIFI_USERNAME'] = old_user
            else:
                os.environ.pop('NIFI_USERNAME', None)
            os.unlink(yaml_path)

    def test_path_resolution(self):
        """Test that relative paths are converted to absolute paths."""
        yaml_content = """
test-profile:
  ca_path: resources/certs/ca.pem
  client_cert: ../certs/client.crt
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.resolve_profile_config(profile_name='test-profile', profiles_file_path=yaml_path)

            # Paths should be converted to absolute
            assert os.path.isabs(config['ca_path'])
            assert os.path.isabs(config['client_cert'])
            assert config['ca_path'].endswith('resources/certs/ca.pem')
        finally:
            os.unlink(yaml_path)


class TestProfileSwitch:
    """Test the main profile switching functionality."""

    def test_switch_basic_functionality(self):
        """Test that switch() function returns expected tuple format."""

        try:
            # Test with existing active profile (no actual switching to avoid corruption)
            profile_name, metadata = nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=False)

            # Should return tuple with profile name and metadata
            assert profile_name == conftest.ACTIVE_PROFILE
            # Metadata varies by auth method, but should be None for login=False
            assert metadata is None
        finally:
            # CRITICAL: Always re-authenticate to restore session state
            # (login=False causes logout but doesn't login, leaving session unauthenticated)
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)

    def test_switch_nipyapi_profile_env_var(self):
        """Test that NIPYAPI_PROFILE environment variable selects profile when switch() called with None.

        This tests the auto-resolution logic that reads NIPYAPI_PROFILE to select
        a specific profile from the profiles file, rather than using the first profile.
        """
        yaml_content = """
first-profile:
  nifi_url: https://first.example.com/nifi-api
  nifi_user: user1
  nifi_pass: pass1

second-profile:
  nifi_url: https://second.example.com/nifi-api
  nifi_user: user2
  nifi_pass: pass2
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        # Store original environment
        original_env = {
            'NIPYAPI_PROFILE': os.environ.get('NIPYAPI_PROFILE'),
            'NIPYAPI_PROFILES_FILE': os.environ.get('NIPYAPI_PROFILES_FILE'),
            'NIFI_API_ENDPOINT': os.environ.get('NIFI_API_ENDPOINT'),
        }

        try:
            # Clear env vars that would take priority
            os.environ.pop('NIFI_API_ENDPOINT', None)

            # Set NIPYAPI_PROFILE to select second profile
            os.environ['NIPYAPI_PROFILE'] = 'second-profile'
            os.environ['NIPYAPI_PROFILES_FILE'] = yaml_path

            # Call switch() with None - should auto-detect from NIPYAPI_PROFILE
            profile_name, _ = nipyapi.profiles.switch(None, login=False)

            # Should have selected second-profile, not first-profile
            assert profile_name == 'second-profile'
            assert nipyapi.config.nifi_config.host == 'https://second.example.com/nifi-api'

        finally:
            # Restore original environment
            for key, value in original_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            os.unlink(yaml_path)

            # CRITICAL: Re-authenticate to restore session state
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)

    def test_switch_nifi_api_endpoint_takes_priority_over_nipyapi_profile(self):
        """Test that NIFI_API_ENDPOINT takes priority over NIPYAPI_PROFILE.

        When both are set, the CI/CD pattern (NIFI_API_ENDPOINT) should win
        because it indicates explicit environment variable configuration.
        """
        yaml_content = """
named-profile:
  nifi_url: https://named.example.com/nifi-api
  nifi_user: user1
  nifi_pass: pass1
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        # Store original environment
        original_env = {
            'NIPYAPI_PROFILE': os.environ.get('NIPYAPI_PROFILE'),
            'NIPYAPI_PROFILES_FILE': os.environ.get('NIPYAPI_PROFILES_FILE'),
            'NIFI_API_ENDPOINT': os.environ.get('NIFI_API_ENDPOINT'),
            'NIFI_USERNAME': os.environ.get('NIFI_USERNAME'),
            'NIFI_PASSWORD': os.environ.get('NIFI_PASSWORD'),
        }

        try:
            # Set both - NIFI_API_ENDPOINT should win
            os.environ['NIFI_API_ENDPOINT'] = 'https://env-endpoint.example.com/nifi-api'
            os.environ['NIFI_USERNAME'] = 'env_user'
            os.environ['NIFI_PASSWORD'] = 'env_pass'
            os.environ['NIPYAPI_PROFILE'] = 'named-profile'
            os.environ['NIPYAPI_PROFILES_FILE'] = yaml_path

            # Call switch() with None - should use env mode, not named-profile
            profile_name, _ = nipyapi.profiles.switch(None, login=False)

            # Should have selected 'env' profile (environment variable mode)
            assert profile_name == 'env'
            assert nipyapi.config.nifi_config.host == 'https://env-endpoint.example.com/nifi-api'

        finally:
            # Restore original environment
            for key, value in original_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            os.unlink(yaml_path)

            # CRITICAL: Re-authenticate to restore session state
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)

    def test_switch_explicit_arg_overrides_nipyapi_profile_env(self):
        """Test that explicit profile_name argument overrides NIPYAPI_PROFILE env var."""
        yaml_content = """
env-selected-profile:
  nifi_url: https://env-selected.example.com/nifi-api
  nifi_user: user1
  nifi_pass: pass1

arg-selected-profile:
  nifi_url: https://arg-selected.example.com/nifi-api
  nifi_user: user2
  nifi_pass: pass2
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        # Store original environment
        original_env = {
            'NIPYAPI_PROFILE': os.environ.get('NIPYAPI_PROFILE'),
            'NIPYAPI_PROFILES_FILE': os.environ.get('NIPYAPI_PROFILES_FILE'),
            'NIFI_API_ENDPOINT': os.environ.get('NIFI_API_ENDPOINT'),
        }

        try:
            # Clear env vars that would take priority over profile file
            os.environ.pop('NIFI_API_ENDPOINT', None)

            # Set NIPYAPI_PROFILE to one profile
            os.environ['NIPYAPI_PROFILE'] = 'env-selected-profile'
            os.environ['NIPYAPI_PROFILES_FILE'] = yaml_path

            # But pass a different profile as argument - argument should win
            profile_name, _ = nipyapi.profiles.switch('arg-selected-profile', login=False)

            # Should have selected arg-selected-profile, not env-selected-profile
            assert profile_name == 'arg-selected-profile'
            assert nipyapi.config.nifi_config.host == 'https://arg-selected.example.com/nifi-api'

        finally:
            # Restore original environment
            for key, value in original_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            os.unlink(yaml_path)

            # CRITICAL: Re-authenticate to restore session state
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)


    def test_switch_invalid_profile(self):
        """Test switching to nonexistent profile raises error."""
        # Test with standard profiles file - 'nonexistent' profile doesn't exist
        with pytest.raises(ValueError, match="Profile 'nonexistent' not found"):
            nipyapi.profiles.switch('nonexistent')

    def test_switch_no_services_configured(self):
        """Test error when profile has no services configured."""
        yaml_content = """
empty-profile:
  some_key: some_value
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            with pytest.raises(ValueError, match="has no nifi_url or registry_url"):
                nipyapi.profiles.switch('empty-profile', yaml_path)
        finally:
            os.unlink(yaml_path)

    def test_switch_env_profile(self):
        """Test that 'env' profile loads configuration purely from environment variables.

        The 'env' profile is a special profile that does not require a profiles file.
        All configuration comes from environment variables, making it ideal for CI/CD
        pipelines and containerized deployments.
        """
        # Store original environment to restore later
        original_env = {}
        env_vars_to_set = {
            'NIFI_API_ENDPOINT': 'https://test-nifi.example.com/nifi-api',
            'NIFI_USERNAME': 'test_user',
            'NIFI_PASSWORD': 'test_password',
        }

        try:
            # Save original values and set test values
            for key, value in env_vars_to_set.items():
                original_env[key] = os.environ.get(key)
                os.environ[key] = value

            # Test resolve_profile_config with 'env' profile
            config = nipyapi.profiles.resolve_profile_config('env')

            # Should pick up values from environment variables
            assert config['nifi_url'] == 'https://test-nifi.example.com/nifi-api'
            assert config['nifi_user'] == 'test_user'
            assert config['nifi_pass'] == 'test_password'
            assert config['profile'] == 'env'

            # Should not require a profiles file (no file lookup error)
            # The fact we got here without ValueError proves it works

        finally:
            # Restore original environment
            for key in env_vars_to_set:
                if original_env[key] is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = original_env[key]

            # CRITICAL: Re-authenticate to restore session state
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)

    @staticmethod
    def _active_profile_as_dict():
        """The active test profile's own keys, as a caller would pass them."""
        profiles = nipyapi.profiles.load_profiles_from_file(conftest.ACTIVE_PROFILES_PATH)
        return {k: v for k, v in profiles[conftest.ACTIVE_PROFILE].items() if v is not None}

    def test_switch_dict_connects(self):
        """A dict of profile keys connects and logs in like the named profile."""
        try:
            label, _ = nipyapi.profiles.switch(self._active_profile_as_dict())

            assert label is None
            assert nipyapi.canvas.get_root_pg_id()
        finally:
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)

    def test_resolve_dict_ignores_environment(self):
        """A dict is used as given: environment variables do not override it."""
        with patch.dict(os.environ, {'NIFI_API_ENDPOINT': 'https://elsewhere.example.com/nifi-api',
                                     'NIFI_BEARER_TOKEN': 'env-token'}):
            config = nipyapi.profiles.resolve_profile_config(
                {'nifi_url': 'https://host.example.com/runtime/nifi-api/',
                 'nifi_bearer_token': 'dict-token'})

        assert config['nifi_url'] == 'https://host.example.com/runtime/nifi-api'
        assert config['nifi_bearer_token'] == 'dict-token'
        assert config['nifi_verify_ssl'] is True
        assert config['profile'] is None

    def test_resolve_dict_rejects_unknown_keys(self):
        """A misspelt key raises rather than being ignored."""
        with pytest.raises(ValueError, match="Unknown profile keys: \\['nifi_token'\\]"):
            nipyapi.profiles.resolve_profile_config(
                {'nifi_url': 'https://host.example.com/nifi-api', 'nifi_token': 'x'})

    def test_switch_dict_does_not_log_credentials(self, caplog):
        """Credentials in a dict do not appear in the switch logs."""
        config = self._active_profile_as_dict()
        secrets = [
            v for k, v in config.items()
            if isinstance(v, str) and v and any(s in k for s in ('pass', 'secret', 'token'))
        ]
        if not secrets:
            pytest.skip("Active profile has no secret values to check")
        try:
            with caplog.at_level('DEBUG', logger='nipyapi.profiles'):
                nipyapi.profiles.switch(config)
            for secret in secrets:
                assert secret not in caplog.text
        finally:
            nipyapi.profiles.switch(conftest.ACTIVE_PROFILE, login=True)


class TestAuthMethodDefinitions:
    """Test authentication method data structures."""

    def test_nifi_auth_methods_structure(self):
        """Test NiFi authentication methods are properly defined."""
        methods = nipyapi.profiles.NIFI_AUTH_METHODS

        assert 'oidc' in methods
        assert 'mtls' in methods
        assert 'basic' in methods

        # Each method should have required structure
        for method_name, method_def in methods.items():
            assert 'detection_keys' in method_def
            assert 'required_keys' in method_def
            assert 'optional_keys' in method_def
            assert isinstance(method_def['detection_keys'], list)
            assert isinstance(method_def['required_keys'], list)
            assert isinstance(method_def['optional_keys'], list)

    def test_registry_auth_methods_structure(self):
        """Test Registry authentication methods are properly defined."""
        methods = nipyapi.profiles.REGISTRY_AUTH_METHODS

        assert 'mtls' in methods
        assert 'basic' in methods
        # OIDC not supported for Registry
        assert 'oidc' not in methods

    def test_oidc_requirements(self):
        """Test OIDC method has correct required and optional parameters."""
        oidc_method = nipyapi.profiles.NIFI_AUTH_METHODS['oidc']

        required = oidc_method['required_keys']
        optional = oidc_method['optional_keys']

        # Required for both flows
        assert 'oidc_token_endpoint' in required
        assert 'oidc_client_id' in required
        assert 'oidc_client_secret' in required

        # Optional - enables Resource Owner Password flow
        assert 'nifi_user' in optional
        assert 'nifi_pass' in optional

    def test_mtls_requirements(self):
        """Test mTLS method has correct required/optional parameters."""
        mtls_method = nipyapi.profiles.NIFI_AUTH_METHODS['mtls']

        required = mtls_method['required_keys']
        optional = mtls_method['optional_keys']

        assert 'client_cert' in required
        assert 'client_key' in required
        assert 'client_key_password' in optional


class TestNiFiCliPropertiesIntegration:
    """Test NiFi CLI properties file integration functionality.

    Note: These tests are unit tests that don't require live NiFi infrastructure.
    They test the properties file parsing and profile integration logic in isolation.
    """

    def test_load_basic_properties_file(self):
        """Test loading basic NiFi CLI properties file."""
        properties_content = """# NiFi CLI Properties
baseUrl=https://localhost/runtime-cluster
oidcTokenUrl=https://localhost/keycloak/realms/test/protocol/openid-connect/token
oidcClientId=runtime
oidcClientSecret=password123
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)

            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
            assert config['oidc_token_endpoint'] == 'https://localhost/keycloak/realms/test/protocol/openid-connect/token'
            assert config['oidc_client_id'] == 'runtime'
            assert config['oidc_client_secret'] == 'password123'
        finally:
            os.unlink(properties_path)

    def test_load_properties_file_with_comments_and_empty_lines(self):
        """Test properties file parsing handles comments and empty lines correctly."""
        properties_content = """# This is a comment
# Another comment

baseUrl=https://localhost/runtime-cluster

# OIDC Configuration
oidcTokenUrl=https://localhost/keycloak/token
oidcClientId=runtime
! This is also a comment
oidcClientSecret=password123

# End of file
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)

            assert len(config) == 4  # Only non-comment, non-empty lines
            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
            assert config['oidc_client_id'] == 'runtime'
        finally:
            os.unlink(properties_path)

    def test_load_properties_file_with_equals_in_values(self):
        """Test properties file parsing handles equals signs in values."""
        properties_content = """baseUrl=https://localhost/runtime-cluster
oidcTokenUrl=https://localhost/keycloak/realms/test/protocol/openid-connect/token?param=value
complexValue=key=value&another=key
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)

            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
            assert config['oidc_token_endpoint'] == 'https://localhost/keycloak/realms/test/protocol/openid-connect/token?param=value'
            # complexValue should not be mapped since it's not in NIFI_CLI_PROPERTY_MAPPINGS
            assert 'complexValue' not in config
        finally:
            os.unlink(properties_path)

    def test_load_properties_file_missing_file(self):
        """Test loading nonexistent properties file returns empty dict."""
        config = nipyapi.profiles._load_nifi_cli_properties('/nonexistent/path.properties')
        assert config == {}

    def test_load_properties_file_empty_path(self):
        """Test loading with empty path returns empty dict."""
        config = nipyapi.profiles._load_nifi_cli_properties(None)
        assert config == {}

        config = nipyapi.profiles._load_nifi_cli_properties('')
        assert config == {}

    def test_properties_integration_with_profile_resolution(self):
        """Test properties file integration with complete profile resolution."""
        # Create properties file
        properties_content = """baseUrl=https://localhost/runtime-cluster
oidcTokenUrl=https://localhost/keycloak/token
oidcClientId=runtime
oidcClientSecret=password123
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        # Create profile that references properties file
        yaml_content = f"""
test-cli-profile:
  nifi_cli_properties_file: {properties_path}
  nifi_ca_path: /path/to/ca.pem
  nifi_verify_ssl: false
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.resolve_profile_config('test-cli-profile', yaml_path)

            # Properties from CLI file should be merged
            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
            assert config['oidc_token_endpoint'] == 'https://localhost/keycloak/token'
            assert config['oidc_client_id'] == 'runtime'
            assert config['oidc_client_secret'] == 'password123'

            # Profile values should also be present
            assert config['nifi_ca_path'] == '/path/to/ca.pem'
            assert config['nifi_verify_ssl'] is False
            assert config['profile'] == 'test-cli-profile'
        finally:
            os.unlink(properties_path)
            os.unlink(yaml_path)

    def test_properties_precedence_with_environment_variables(self):
        """Test that environment variables override properties file values."""
        # Create properties file
        properties_content = """baseUrl=https://localhost/runtime-cluster
oidcClientId=runtime
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        # Create profile that references properties file
        yaml_content = f"""
test-cli-profile:
  nifi_cli_properties_file: {properties_path}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            # Set environment variable that should override properties file
            old_url = os.environ.get('NIFI_API_ENDPOINT')
            old_client_id = os.environ.get('OIDC_CLIENT_ID')
            os.environ['NIFI_API_ENDPOINT'] = 'https://override:9443/nifi-api'
            os.environ['OIDC_CLIENT_ID'] = 'override_client'

            config = nipyapi.profiles.resolve_profile_config('test-cli-profile', yaml_path)

            # Environment variables should override properties file values
            assert config['nifi_url'] == 'https://override:9443/nifi-api'
            assert config['oidc_client_id'] == 'override_client'
        finally:
            # Clean up environment
            if old_url is not None:
                os.environ['NIFI_API_ENDPOINT'] = old_url
            else:
                os.environ.pop('NIFI_API_ENDPOINT', None)
            if old_client_id is not None:
                os.environ['OIDC_CLIENT_ID'] = old_client_id
            else:
                os.environ.pop('OIDC_CLIENT_ID', None)
            os.unlink(properties_path)
            os.unlink(yaml_path)

    def test_properties_file_path_resolution(self):
        """Test that properties file path is resolved relative to current directory."""
        # Create properties file in a subdirectory
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            subdir = os.path.join(temp_dir, 'config')
            os.makedirs(subdir)

            properties_content = """baseUrl=https://localhost/runtime-cluster
oidcClientId=runtime
"""
            properties_path = os.path.join(subdir, 'nifi-cli.properties')
            with open(properties_path, 'w') as f:
                f.write(properties_content)

            # Test relative path resolution
            relative_path = os.path.relpath(properties_path)
            config = nipyapi.profiles._load_nifi_cli_properties(relative_path)

            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
            assert config['oidc_client_id'] == 'runtime'

    def test_env_var_nifi_cli_properties_file(self):
        """Test NIPYAPI_NIFI_CLI_PROPERTIES_FILE environment variable support."""
        # Create properties file
        properties_content = """baseUrl=https://env-test/nifi-api
oidcClientId=env_runtime
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        # Create profile without explicit properties file
        yaml_content = """
test-env-profile:
  nifi_ca_path: /path/to/ca.pem
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            # Set environment variable to specify properties file
            old_env = os.environ.get('NIPYAPI_NIFI_CLI_PROPERTIES_FILE')
            os.environ['NIPYAPI_NIFI_CLI_PROPERTIES_FILE'] = properties_path

            config = nipyapi.profiles.resolve_profile_config('test-env-profile', yaml_path)

            # Properties from environment-specified file should be loaded
            assert config['nifi_url'] == 'https://env-test/nifi-api'
            assert config['oidc_client_id'] == 'env_runtime'
            assert config['nifi_ca_path'] == '/path/to/ca.pem'
        finally:
            # Clean up environment
            if old_env is not None:
                os.environ['NIPYAPI_NIFI_CLI_PROPERTIES_FILE'] = old_env
            else:
                os.environ.pop('NIPYAPI_NIFI_CLI_PROPERTIES_FILE', None)
            os.unlink(properties_path)
            os.unlink(yaml_path)

    def test_properties_file_malformed_handling(self):
        """Test handling of malformed properties file."""
        # Create malformed properties file (missing equals signs)
        properties_content = """# Valid comment
baseUrl=https://localhost/nifi-api
invalid_line_without_equals
oidcClientId=runtime
another_invalid_line
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)

            # Should only parse valid lines
            assert config['nifi_url'] == 'https://localhost/nifi-api'
            assert config['oidc_client_id'] == 'runtime'
            # Invalid lines should be skipped
            assert len(config) == 2
        finally:
            os.unlink(properties_path)

    def test_empty_values_handling(self):
        """Test that empty values in properties file are not included."""
        properties_content = """baseUrl=https://localhost/nifi-api
oidcClientId=
oidcClientSecret=
oidcTokenUrl=https://localhost/keycloak/token
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)

            # Non-empty values should be included
            assert config['nifi_url'] == 'https://localhost/nifi-api'
            assert config['oidc_token_endpoint'] == 'https://localhost/keycloak/token'
            # Empty/whitespace values should not be included
            assert 'oidc_client_id' not in config
            assert 'oidc_client_secret' not in config
        finally:
            os.unlink(properties_path)

    def test_property_mappings_completeness(self):
        """Test that NIFI_CLI_PROPERTY_MAPPINGS covers expected properties."""
        mappings = nipyapi.profiles.NIFI_CLI_PROPERTY_MAPPINGS

        # Test expected mappings exist
        assert mappings['baseUrl'] == 'nifi_url'
        assert mappings['oidcTokenUrl'] == 'oidc_token_endpoint'
        assert mappings['oidcClientId'] == 'oidc_client_id'
        assert mappings['oidcClientSecret'] == 'oidc_client_secret'

        # Test all mapped values are valid profile keys
        for cli_key, profile_key in mappings.items():
            assert profile_key in nipyapi.profiles.DEFAULT_PROFILE_CONFIG, \
                f"Mapped profile key '{profile_key}' not found in DEFAULT_PROFILE_CONFIG"

    def test_base_url_nifi_api_appending(self):
        """Test that /nifi-api is automatically appended to baseUrl."""
        # Test baseUrl without /nifi-api
        properties_content = """baseUrl=https://localhost/runtime-cluster
oidcClientId=runtime
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)
            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
        finally:
            os.unlink(properties_path)

        # Test baseUrl that already has /nifi-api (should not double-append)
        properties_content_with_api = """baseUrl=https://localhost/runtime-cluster/nifi-api
oidcClientId=runtime
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.properties', delete=False) as f:
            f.write(properties_content_with_api)
            properties_path = f.name

        try:
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)
            assert config['nifi_url'] == 'https://localhost/runtime-cluster/nifi-api'
        finally:
            os.unlink(properties_path)

    def test_load_properties_unicode_error(self):
        """Test handling of files with invalid encoding."""
        # Create a file with invalid UTF-8 bytes
        with tempfile.NamedTemporaryFile(mode='wb', suffix='.properties', delete=False) as f:
            f.write(b'baseUrl=https://localhost\n\xff\xfe invalid bytes')
            properties_path = f.name

        try:
            # Should return empty dict and log error, not raise
            config = nipyapi.profiles._load_nifi_cli_properties(properties_path)
            assert config == {}
        finally:
            os.unlink(properties_path)

    def test_load_properties_none_path(self):
        """Test that None path returns empty dict."""
        config = nipyapi.profiles._load_nifi_cli_properties(None)
        assert config == {}


class TestProfileManagementFunctions:
    """Test profile management functions (list_profiles, show, current)."""

    def test_list_profiles_returns_profile_names(self):
        """Test list_profiles returns list of profile names from file."""
        yaml_content = """
single-user:
  nifi_url: https://localhost:9443/nifi-api
  nifi_user: einstein
  nifi_pass: password1234

secure-ldap:
  nifi_url: https://localhost:9444/nifi-api
  nifi_user: einstein
  nifi_pass: password

secure-mtls:
  nifi_url: https://localhost:9445/nifi-api
  client_cert: /path/to/cert.pem
  client_key: /path/to/key.pem
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            profiles = nipyapi.profiles.list_profiles(yaml_path)

            assert isinstance(profiles, list)
            assert len(profiles) == 3
            assert 'single-user' in profiles
            assert 'secure-ldap' in profiles
            assert 'secure-mtls' in profiles
        finally:
            os.unlink(yaml_path)

    def test_show_masks_sensitive_values(self):
        """Test show() masks sensitive configuration values."""
        yaml_content = """
test-profile:
  nifi_url: https://localhost:9443/nifi-api
  nifi_user: einstein
  nifi_pass: supersecretpassword
  nifi_bearer_token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9
  oidc_client_secret: client_secret_value
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.show('test-profile', yaml_path, mask_secrets=True)

            # Non-sensitive values should be visible
            assert config['nifi_url'] == 'https://localhost:9443/nifi-api'
            assert config['nifi_user'] == 'einstein'

            # Sensitive values should be masked
            assert config['nifi_pass'] == '********'
            assert config['nifi_bearer_token'] == '********'
            assert config['oidc_client_secret'] == '********'
        finally:
            os.unlink(yaml_path)

    def test_show_without_masking(self):
        """Test show() with mask_secrets=False shows real values."""
        yaml_content = """
test-profile:
  nifi_url: https://localhost:9443/nifi-api
  nifi_pass: supersecretpassword
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.show('test-profile', yaml_path, mask_secrets=False)

            # With mask_secrets=False, sensitive values should be visible
            assert config['nifi_pass'] == 'supersecretpassword'
        finally:
            os.unlink(yaml_path)

    def test_show_filters_none_values(self):
        """Test show() filters out None values for cleaner output."""
        yaml_content = """
test-profile:
  nifi_url: https://localhost:9443/nifi-api
  nifi_user: einstein
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.show('test-profile', yaml_path)

            # Only non-None values should be present
            assert 'nifi_url' in config
            assert 'nifi_user' in config
            # None values from DEFAULT_PROFILE_CONFIG should be filtered out
            assert 'registry_url' not in config
            assert 'client_cert' not in config
        finally:
            os.unlink(yaml_path)

    def test_show_masks_all_sensitive_key_types(self):
        """Test that all sensitive keys defined in SENSITIVE_KEYS are masked."""
        yaml_content = """
test-profile:
  nifi_url: https://localhost:9443/nifi-api
  nifi_pass: pass1
  registry_pass: pass2
  nifi_bearer_token: token1
  client_key_password: keypass1
  nifi_client_key_password: keypass2
  registry_client_key_password: keypass3
  oidc_client_secret: secret1
  github_registry_token: ghtoken
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        try:
            config = nipyapi.profiles.show('test-profile', yaml_path, mask_secrets=True)

            # All sensitive keys should be masked
            for key in nipyapi.profiles.SENSITIVE_KEYS:
                if key in config:
                    assert config[key] == '********', f"Key {key} was not masked"
        finally:
            os.unlink(yaml_path)

    def test_current_returns_endpoint_info(self):
        """Test current() returns currently configured endpoints."""
        # current() reads from nipyapi.config, which should be configured by conftest
        result = nipyapi.profiles.current()

        assert isinstance(result, dict)
        assert 'nifi_url' in result
        assert 'registry_url' in result
        # At least nifi_url should be configured in test environment
        assert result['nifi_url'] is not None


class TestGetDefaultProfileName:
    """Test auto-detection of default profile name."""

    def test_get_default_profile_from_env_file(self):
        """Test getting default profile from NIPYAPI_PROFILES_FILE env var."""
        yaml_content = """
first-profile:
  nifi_url: https://localhost:9444/nifi-api
second-profile:
  nifi_url: https://other:9444/nifi-api
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        old_env = os.environ.get("NIPYAPI_PROFILES_FILE")
        try:
            os.environ["NIPYAPI_PROFILES_FILE"] = yaml_path
            result = nipyapi.profiles.get_default_profile_name()
            assert result == "first-profile"
        finally:
            if old_env:
                os.environ["NIPYAPI_PROFILES_FILE"] = old_env
            else:
                os.environ.pop("NIPYAPI_PROFILES_FILE", None)
            os.unlink(yaml_path)

    def test_get_default_profile_no_profiles_file(self):
        """Test that None is returned when no profiles file exists."""
        old_env = os.environ.get("NIPYAPI_PROFILES_FILE")
        old_user_file = nipyapi.config.user_profiles_file
        try:
            os.environ.pop("NIPYAPI_PROFILES_FILE", None)
            # Point to nonexistent file
            nipyapi.config.user_profiles_file = "/nonexistent/profiles.yml"
            result = nipyapi.profiles.get_default_profile_name()
            assert result is None
        finally:
            if old_env:
                os.environ["NIPYAPI_PROFILES_FILE"] = old_env
            nipyapi.config.user_profiles_file = old_user_file

    def test_get_default_profile_empty_profiles(self):
        """Test handling of empty profiles file with no fallback."""
        yaml_content = "{}"
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
            f.write(yaml_content)
            yaml_path = f.name

        old_env = os.environ.get("NIPYAPI_PROFILES_FILE")
        old_user_file = nipyapi.config.user_profiles_file
        try:
            os.environ["NIPYAPI_PROFILES_FILE"] = yaml_path
            # Also block fallback to user profiles
            nipyapi.config.user_profiles_file = "/nonexistent/profiles.yml"
            result = nipyapi.profiles.get_default_profile_name()
            # Empty profiles with no fallback should return None
            assert result is None
        finally:
            if old_env:
                os.environ["NIPYAPI_PROFILES_FILE"] = old_env
            else:
                os.environ.pop("NIPYAPI_PROFILES_FILE", None)
            nipyapi.config.user_profiles_file = old_user_file
            os.unlink(yaml_path)
