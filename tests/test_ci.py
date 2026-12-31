"""Tests for `nipyapi.ci` module."""

import hashlib
import json
import os
from urllib.parse import urlparse

import pytest
from unittest.mock import patch, MagicMock

import nipyapi
from nipyapi import ci
from nipyapi.ci import _parameter_plan
from tests import conftest


# =============================================================================
# Pure Logic Tests (no NiFi required)
# =============================================================================

# Note: Tests for parse_bool and getenv_bool are in test_utils.py::TestParseBool
# and test_utils.py::TestGetenvBool respectively.


class TestEnsureRegistryValidation:
    """Test ensure_registry validation logic (no NiFi required)."""

    def test_invalid_provider(self):
        """Test invalid provider raises ValueError."""
        with pytest.raises(ValueError, match="Invalid provider"):
            ci.ensure_registry(provider="invalid", token="token", repo="owner/repo")

    def test_missing_token(self):
        """Test missing token raises ValueError."""
        old_gh = os.environ.pop("GH_REGISTRY_TOKEN", None)
        old_gl = os.environ.pop("GL_REGISTRY_TOKEN", None)
        try:
            with pytest.raises(ValueError, match="token is required"):
                ci.ensure_registry(repo="owner/repo")
        finally:
            if old_gh:
                os.environ["GH_REGISTRY_TOKEN"] = old_gh
            if old_gl:
                os.environ["GL_REGISTRY_TOKEN"] = old_gl

    def test_invalid_repo_format(self):
        """Test repo without slash raises ValueError."""
        with pytest.raises(ValueError, match="owner/repo format"):
            ci.ensure_registry(token="token", repo="invalid-repo-format")

    @patch("nipyapi.versioning.ensure_registry_client")
    def test_gitlab_uses_gl_token_first(self, mock_ensure):
        """Test GitLab provider prefers GL_REGISTRY_TOKEN over GH_REGISTRY_TOKEN."""
        # Mock the NiFi call to capture what token was used
        mock_client = MagicMock()
        mock_client.id = "test-id"
        mock_client.component.name = "test-name"
        mock_ensure.return_value = mock_client

        old_gh = os.environ.get("GH_REGISTRY_TOKEN")
        old_gl = os.environ.get("GL_REGISTRY_TOKEN")
        try:
            os.environ["GH_REGISTRY_TOKEN"] = "github-token"
            os.environ["GL_REGISTRY_TOKEN"] = "gitlab-token"

            ci.ensure_registry(provider="gitlab", repo="owner/repo")

            # Verify the GL token was used (not GH)
            call_kwargs = mock_ensure.call_args[1]
            assert call_kwargs["properties"]["Access Token"] == "gitlab-token"
        finally:
            if old_gh:
                os.environ["GH_REGISTRY_TOKEN"] = old_gh
            else:
                os.environ.pop("GH_REGISTRY_TOKEN", None)
            if old_gl:
                os.environ["GL_REGISTRY_TOKEN"] = old_gl
            else:
                os.environ.pop("GL_REGISTRY_TOKEN", None)

    @patch("nipyapi.versioning.ensure_registry_client")
    def test_github_uses_gh_token_first(self, mock_ensure):
        """Test GitHub provider prefers GH_REGISTRY_TOKEN over GL_REGISTRY_TOKEN."""
        mock_client = MagicMock()
        mock_client.id = "test-id"
        mock_client.component.name = "test-name"
        mock_ensure.return_value = mock_client

        old_gh = os.environ.get("GH_REGISTRY_TOKEN")
        old_gl = os.environ.get("GL_REGISTRY_TOKEN")
        try:
            os.environ["GH_REGISTRY_TOKEN"] = "github-token"
            os.environ["GL_REGISTRY_TOKEN"] = "gitlab-token"

            ci.ensure_registry(provider="github", repo="owner/repo")

            # Verify the GH token was used (not GL)
            call_kwargs = mock_ensure.call_args[1]
            assert call_kwargs["properties"]["Personal Access Token"] == "github-token"
        finally:
            if old_gh:
                os.environ["GH_REGISTRY_TOKEN"] = old_gh
            else:
                os.environ.pop("GH_REGISTRY_TOKEN", None)
            if old_gl:
                os.environ["GL_REGISTRY_TOKEN"] = old_gl
            else:
                os.environ.pop("GL_REGISTRY_TOKEN", None)


class TestEnsureRegistryAzureDevOps:
    """Test the Azure DevOps provider branch of ensure_registry (no NiFi)."""

    def test_azuredevops_missing_creds_raises(self, fix_cleared_ado_env):
        """ADO provider without any creds raises ValueError listing all missing."""
        with pytest.raises(ValueError, match="Azure DevOps provider requires"):
            ci.ensure_registry(provider="azuredevops")

    def test_azuredevops_partial_creds_lists_missing(self, fix_cleared_ado_env):
        """Only the missing ADO args are reported, not the supplied ones."""
        with pytest.raises(ValueError) as excinfo:
            ci.ensure_registry(
                provider="azuredevops",
                tenant_id="t",
                client_id="c",
                client_secret="s",
                organization="org",
                # project + repository intentionally omitted
            )
        message = str(excinfo.value)
        assert "project" in message
        assert "repository" in message
        assert "tenant_id" not in message

    @patch("nipyapi.versioning.ensure_azuredevops_registry")
    def test_azuredevops_reads_env_and_delegates(self, mock_ensure, fix_cleared_ado_env):
        """ADO provider resolves NIFI_ADO_* env vars and delegates to versioning."""
        mock_client = MagicMock()
        mock_client.id = "ado-client-id"
        mock_client.component.name = "AzureDevOps-FlowRegistry"
        mock_ensure.return_value = mock_client

        old_branch = os.environ.pop("NIFI_REGISTRY_BRANCH", None)
        try:
            os.environ["NIFI_ADO_TENANT_ID"] = "tenant-123"
            os.environ["NIFI_ADO_CLIENT_ID"] = "client-456"
            os.environ["NIFI_ADO_CLIENT_SECRET"] = "secret-789"
            os.environ["NIFI_ADO_ORG"] = "my-org"
            os.environ["NIFI_ADO_PROJECT"] = "my-project"
            os.environ["NIFI_ADO_REPO"] = "my-repo"

            result = ci.ensure_registry(provider="azuredevops")

            assert result["registry_client_id"] == "ado-client-id"
            assert result["registry_client_name"] == "AzureDevOps-FlowRegistry"

            call_kwargs = mock_ensure.call_args[1]
            assert call_kwargs["organization"] == "my-org"
            assert call_kwargs["project"] == "my-project"
            assert call_kwargs["repository"] == "my-repo"
            assert call_kwargs["tenant_id"] == "tenant-123"
            assert call_kwargs["client_id"] == "client-456"
            assert call_kwargs["client_secret"] == "secret-789"
            # Default branch applied when neither arg nor env override present
            assert call_kwargs["default_branch"] == "main"
        finally:
            if old_branch:
                os.environ["NIFI_REGISTRY_BRANCH"] = old_branch

    @patch("nipyapi.versioning.ensure_azuredevops_registry")
    def test_azuredevops_args_override_env(self, mock_ensure, fix_cleared_ado_env):
        """Explicit args take precedence over NIFI_ADO_* env vars."""
        mock_client = MagicMock()
        mock_client.id = "id"
        mock_client.component.name = "custom-name"
        mock_ensure.return_value = mock_client

        old_branch = os.environ.pop("NIFI_REGISTRY_BRANCH", None)
        try:
            os.environ["NIFI_ADO_ORG"] = "env-org"
            ci.ensure_registry(
                provider="azuredevops",
                client_name="custom-name",
                tenant_id="t",
                client_id="c",
                client_secret="s",
                organization="arg-org",
                project="p",
                repository="r",
                default_branch="develop",
            )
            call_kwargs = mock_ensure.call_args[1]
            assert call_kwargs["organization"] == "arg-org"
            assert call_kwargs["name"] == "custom-name"
            assert call_kwargs["default_branch"] == "develop"
        finally:
            if old_branch:
                os.environ["NIFI_REGISTRY_BRANCH"] = old_branch

    @patch("nipyapi.versioning.ensure_azuredevops_registry")
    def test_azuredevops_provider_aliases(self, mock_ensure, fix_cleared_ado_env):
        """'azure-devops' and 'ado' aliases route to the ADO branch."""
        mock_client = MagicMock()
        mock_client.id = "id"
        mock_client.component.name = "n"
        mock_ensure.return_value = mock_client

        for alias in ("azure-devops", "ado"):
            mock_ensure.reset_mock()
            ci.ensure_registry(
                provider=alias,
                tenant_id="t",
                client_id="c",
                client_secret="s",
                organization="o",
                project="p",
                repository="r",
            )
            assert mock_ensure.called


class TestEnsureAzureDevOpsRegistryValidation:
    """Test versioning.ensure_azuredevops_registry validation (no NiFi)."""

    def test_missing_required_args_raises(self):
        """Direct call with missing required args raises listing them."""
        import nipyapi

        with pytest.raises(ValueError) as excinfo:
            nipyapi.versioning.ensure_azuredevops_registry(
                name="client",
                organization="org",
                project="proj",
                repository="repo",
                tenant_id=None,
                client_id=None,
                client_secret=None,
            )
        message = str(excinfo.value)
        assert "tenant_id" in message
        assert "client_id" in message
        assert "client_secret" in message


class TestDeployFlowValidation:
    """Test deploy_flow validation logic (no NiFi required)."""

    def test_missing_registry_client(self):
        """Test missing registry_client raises ValueError."""
        old_val = os.environ.pop("NIFI_REGISTRY_CLIENT_ID", None)
        try:
            with pytest.raises(ValueError, match="registry_client is required"):
                ci.deploy_flow(bucket="test", flow="test")
        finally:
            if old_val:
                os.environ["NIFI_REGISTRY_CLIENT_ID"] = old_val

    def test_missing_bucket(self):
        """Test missing bucket raises ValueError."""
        old_val = os.environ.pop("NIFI_BUCKET", None)
        try:
            with pytest.raises(ValueError, match="bucket is required"):
                ci.deploy_flow(registry_client="test-client", flow="test")
        finally:
            if old_val:
                os.environ["NIFI_BUCKET"] = old_val

    def test_missing_flow(self):
        """Test missing flow raises ValueError."""
        old_val = os.environ.pop("NIFI_FLOW", None)
        try:
            with pytest.raises(ValueError, match="flow is required"):
                ci.deploy_flow(registry_client="test-client", bucket="test")
        finally:
            if old_val:
                os.environ["NIFI_FLOW"] = old_val


class TestListRegistryFlowsValidation:
    """Test list_registry_flows validation logic (no NiFi required)."""

    def test_missing_registry_client(self):
        """Test missing registry_client raises ValueError."""
        old_val = os.environ.pop("NIFI_REGISTRY_CLIENT_ID", None)
        try:
            with pytest.raises(ValueError, match="registry_client is required"):
                ci.list_registry_flows(bucket="test")
        finally:
            if old_val:
                os.environ["NIFI_REGISTRY_CLIENT_ID"] = old_val

    def test_missing_bucket(self):
        """Test missing bucket raises ValueError."""
        old_val = os.environ.pop("NIFI_BUCKET", None)
        try:
            with pytest.raises(ValueError, match="bucket is required"):
                ci.list_registry_flows(registry_client="test-client")
        finally:
            if old_val:
                os.environ["NIFI_BUCKET"] = old_val


class TestResolveGitRef:
    """Test resolve_git_ref function."""

    def test_resolve_git_ref_none(self):
        """Test None ref returns None."""
        result = ci.resolve_git_ref(None)
        assert result is None

    def test_resolve_git_ref_empty(self):
        """Test empty ref returns None."""
        result = ci.resolve_git_ref("")
        assert result is None

    def test_resolve_git_ref_sha_short(self):
        """Test short SHA (7 chars) is returned as-is."""
        result = ci.resolve_git_ref("abc1234")
        assert result == "abc1234"

    def test_resolve_git_ref_sha_full(self):
        """Test full SHA (40 chars) is returned as-is."""
        sha = "a" * 40
        result = ci.resolve_git_ref(sha)
        assert result == sha

    def test_resolve_git_ref_sha_various_lengths(self):
        """Test various valid SHA lengths."""
        for length in [7, 8, 10, 20, 40]:
            sha = "abcdef1234567890" * 3  # Long enough
            sha = sha[:length]
            result = ci.resolve_git_ref(sha)
            assert result == sha

    def test_resolve_git_ref_tag_no_repo(self):
        """Test resolving tag without repo raises error."""
        with pytest.raises(ValueError, match="repository not specified"):
            ci.resolve_git_ref("v1.0.0")

    def test_resolve_git_ref_tag_no_token(self):
        """Test resolving tag without token raises error."""
        with pytest.raises(ValueError, match="token not available"):
            ci.resolve_git_ref("v1.0.0", repo="owner/repo")

    @patch("requests.get")
    def test_resolve_git_ref_github(self, mock_get):
        """Test resolving ref via GitHub API."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"sha": "abc123def456"}
        mock_get.return_value = mock_response

        result = ci.resolve_git_ref("v1.0.0", repo="owner/repo", token="ghp_xxx")

        assert result == "abc123def456"
        mock_get.assert_called_once()
        call_args = mock_get.call_args
        assert urlparse(call_args[0][0]).hostname == "api.github.com"
        assert call_args[1]["headers"]["Authorization"] == "Bearer ghp_xxx"

    @patch("requests.get")
    def test_resolve_git_ref_gitlab(self, mock_get):
        """Test resolving ref via GitLab API."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": "def456abc789"}
        mock_get.return_value = mock_response

        result = ci.resolve_git_ref(
            "main", repo="namespace/project", token="glpat-xxx", provider="gitlab"
        )

        assert result == "def456abc789"
        mock_get.assert_called_once()
        call_args = mock_get.call_args
        assert urlparse(call_args[0][0]).hostname == "gitlab.com"
        assert call_args[1]["headers"]["PRIVATE-TOKEN"] == "glpat-xxx"

    @patch("requests.get")
    def test_resolve_git_ref_not_found(self, mock_get):
        """Test 404 response raises ValueError."""
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_get.return_value = mock_response

        with pytest.raises(ValueError, match="not found"):
            ci.resolve_git_ref("nonexistent", repo="owner/repo", token="token")


# =============================================================================
# Integration Tests (require NiFi connection)
# =============================================================================


def test_get_status_root(fix_pg):
    """Test get_status on root process group."""
    result = ci.get_status()

    assert isinstance(result, dict)
    assert "process_group_id" in result
    assert "process_group_name" in result
    assert "state" in result
    assert result["is_root"] == "true"
    assert "total_processors" in result
    assert "running_processors" in result
    assert "stopped_processors" in result
    # Port fields (R2, R7)
    assert "total_input_ports" in result
    assert "total_output_ports" in result
    assert "running_input_ports" in result
    assert "invalid_input_ports" in result
    assert "running_output_ports" in result
    assert "invalid_output_ports" in result


def test_get_status_specific_pg(fix_pg):
    """Test get_status on a specific process group."""
    pg = fix_pg.generate()

    result = ci.get_status(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert result["process_group_id"] == pg.id
    assert result["process_group_name"] == pg.component.name
    assert result["is_root"] == "false"


def test_get_status_invalid_pg():
    """Test get_status with invalid process group ID."""
    import uuid
    from nipyapi.nifi.rest import ApiException
    # Invalid PG ID raises either ValueError or ApiException depending on NiFi version
    with pytest.raises((ValueError, ApiException)):
        ci.get_status(process_group_id=str(uuid.uuid4()))


def test_stop_flow_missing_pg_id():
    """Test stop_flow without process_group_id raises error."""
    # Clear env var if set
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.stop_flow()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_stop_flow(fix_pg):
    """Test stopping a process group."""
    pg = fix_pg.generate()

    result = ci.stop_flow(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert result["stopped"] == "true"
    assert result["process_group_name"] == pg.component.name
    assert result["controllers_disabled"] == "false"


def test_stop_flow_with_disable_controllers(fix_pg):
    """Test stopping with controller disable option."""
    pg = fix_pg.generate()

    result = ci.stop_flow(process_group_id=pg.id, disable_controllers=True)

    assert result["stopped"] == "true"
    assert result["controllers_disabled"] == "true"


def test_start_flow(fix_pg):
    """Test starting a process group."""
    pg = fix_pg.generate()

    result = ci.start_flow(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert result["started"] == "true"
    assert result["process_group_name"] == pg.component.name


def test_start_flow_strict(fix_pg, fix_cont, monkeypatch):
    """strict raises when a service does not enable, before starting processors; the default does not."""
    pg = fix_pg.generate()
    fix_cont(parent_pg=pg, kind='StandardSSLContextService')  # INVALID: cannot be enabled
    scheduled = []
    real_schedule = nipyapi.canvas.schedule_process_group
    monkeypatch.setattr(nipyapi.canvas, "schedule_process_group",
                        lambda *args, **kwargs: scheduled.append(args) or real_schedule(*args, **kwargs))

    with pytest.raises(ValueError):
        ci.start_flow(process_group_id=pg.id, strict=True)
    assert scheduled == []

    assert ci.start_flow(process_group_id=pg.id)["started"] == "true"
    assert len(scheduled) == 1
    nipyapi.canvas.schedule_all_controllers(pg.id, False)


def test_start_flow_missing_pg_id():
    """Test start_flow without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.start_flow()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_cleanup_missing_pg_id():
    """Test cleanup without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.cleanup()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_cleanup(fix_pg):
    """Test cleanup (stop and delete) a process group."""
    # Create a PG specifically for deletion (not using fixture cleanup)
    import nipyapi

    pg = nipyapi.canvas.create_process_group(
        nipyapi.canvas.get_process_group("root", "name"),
        "test_ci_cleanup_target",
        location=(100, 100)
    )

    result = ci.cleanup(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert result["deleted"] == "true"
    assert result["process_group_name"] == "test_ci_cleanup_target"

    # Verify it's gone - get_process_group returns None for a missing ID
    assert nipyapi.canvas.get_process_group(pg.id, "id") is None


def test_cleanup_with_orphaned_contexts():
    """Test cleanup with delete_orphaned_contexts option."""
    import nipyapi
    import uuid

    ctx_name = f"test_ci_cleanup_orphan_ctx_{uuid.uuid4().hex[:8]}"
    pg_name = f"test_ci_cleanup_orphan_target_{uuid.uuid4().hex[:8]}"

    # Create a PG with a parameter context
    root = nipyapi.canvas.get_process_group("root", "name")
    ctx = nipyapi.parameters.create_parameter_context(
        name=ctx_name,
        description="Will become orphaned"
    )

    try:
        pg = nipyapi.canvas.create_process_group(
            root,
            pg_name,
            location=(200, 200)
        )
        # Assign context to PG (pass the context ID, not the object)
        nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

        # Refresh PG to get updated reference
        pg = nipyapi.canvas.get_process_group(pg.id, "id")

        # Cleanup with orphan deletion
        result = ci.cleanup(
            process_group_id=pg.id,
            delete_orphaned_contexts=True
        )

        assert result["deleted"] == "true"
        # The orphaned_contexts_deleted should include our context
        assert isinstance(result["orphaned_contexts_deleted"], list)

        # Context should be deleted (it became orphaned when PG was deleted)
        deleted_ctx = nipyapi.parameters.get_parameter_context(
            ctx.id, identifier_type="id"
        )
        assert deleted_ctx is None

    except Exception:
        # Manual cleanup on failure
        try:
            nipyapi.parameters.delete_parameter_context(ctx)
        except Exception:
            pass
        raise


def test_cleanup_orphaned_contexts_scoped(fix_pg, fix_context, fix_param_provider):
    """Orphan cleanup removes the deleted group's unused contexts and nothing else."""
    import nipyapi

    params = nipyapi.parameters
    name = conftest.test_basename + '_scoped_'
    provider = fix_param_provider.generate(suffix='_scoped')
    params.fetch_and_apply_parameter_provider(provider)
    secrets = params.get_parameter_context(
        provider.component.properties['parameter-group-name'], greedy=False)
    shared = fix_context.generate(name=name + 'shared')
    held = fix_context.generate(name=name + 'held')
    local = params.create_parameter_context(name + 'local', inherited_contexts=[secrets, shared, held])
    base = fix_context.generate(name=name + 'child_base')
    child_ctx = params.create_parameter_context(name + 'child', inherited_contexts=[base])
    unrelated = fix_context.generate(name=name + 'unrelated')
    holder = params.create_parameter_context(name + 'holder', inherited_contexts=[held])
    keeper_ctx = params.create_parameter_context(name + 'keeper', inherited_contexts=[shared])

    target = fix_pg.generate(suffix='_scoped_target')
    child = fix_pg.generate(parent_pg=target, suffix='_scoped_child')
    keeper = fix_pg.generate(suffix='_scoped_keeper')
    params.assign_context_to_process_group(target, local.id)
    params.assign_context_to_process_group(child, child_ctx.id)
    params.assign_context_to_process_group(keeper, keeper_ctx.id)

    result = ci.cleanup(process_group_id=target.id, delete_orphaned_contexts=True)

    assert result["deleted"] == "true"
    assert sorted(result["orphaned_contexts_deleted"]) == sorted(
        [local.component.name, secrets.component.name, child_ctx.component.name, base.component.name])

    def exists(ctx):
        return params.get_parameter_context(ctx.id, identifier_type="id") is not None

    # Still inherited by a bound context, by an unrelated unused context, or never a candidate.
    assert all(exists(ctx) for ctx in (shared, held, holder, unrelated, keeper_ctx))


def test_cleanup_orphaned_contexts_edge_cases(fix_pg, fix_context):
    """A group without a context deletes no contexts; with delete_parameter_context both flags combine."""
    import nipyapi

    params = nipyapi.parameters
    name = conftest.test_basename + '_edge_'
    unrelated = fix_context.generate(name=name + 'unrelated')
    bare = fix_pg.generate(suffix='_edge_bare')
    result = ci.cleanup(process_group_id=bare.id, delete_orphaned_contexts=True)
    assert result["orphaned_contexts_deleted"] == []
    assert params.get_parameter_context(unrelated.id, identifier_type="id") is not None

    base = fix_context.generate(name=name + 'base')
    local = params.create_parameter_context(name + 'local', inherited_contexts=[base])
    target = fix_pg.generate(suffix='_edge_target')
    params.assign_context_to_process_group(target, local.id)
    target = nipyapi.canvas.get_process_group(target.id, "id")
    result = ci.cleanup(
        process_group_id=target.id, delete_parameter_context=True, delete_orphaned_contexts=True)
    assert result["parameter_context_deleted"] == "true"
    assert result["orphaned_contexts_deleted"] == [base.component.name]
    assert params.get_parameter_context(base.id, identifier_type="id") is None


def test_revert_flow_missing_pg_id():
    """Test revert_flow without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.revert_flow()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_purge_flowfiles_missing_pg_id():
    """Test purge_flowfiles without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.purge_flowfiles()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_purge_flowfiles():
    """Test purging flowfiles from a process group."""
    import nipyapi

    # Create a fresh PG for this test
    root = nipyapi.canvas.get_process_group("root", "name")
    pg = nipyapi.canvas.create_process_group(
        root, "test_ci_purge_target", location=(200, 200)
    )

    try:
        result = ci.purge_flowfiles(process_group_id=pg.id)

        assert isinstance(result, dict)
        # purge_flowfiles returns purged=true on success, or has error key on failure
        assert "purged" in result or "error" in result
        if result.get("purged") == "true":
            assert "connections_purged" in result
    finally:
        # Clean up
        try:
            nipyapi.canvas.delete_process_group(pg, force=True)
        except Exception:
            pass  # Best effort cleanup


def test_configure_params_missing_pg_id():
    """Test configure_params without process_group_id raises error."""
    old_pg = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.configure_params()
    finally:
        if old_pg:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_pg


def test_configure_params_missing_parameters():
    """Test configure_params without parameters raises error."""
    old_params = os.environ.pop("NIFI_PARAMETERS", None)
    try:
        with pytest.raises(ValueError, match="parameters is required"):
            ci.configure_params(process_group_id="test-id")
    finally:
        if old_params:
            os.environ["NIFI_PARAMETERS"] = old_params


def test_configure_params_invalid_json():
    """Test configure_params with invalid JSON raises error."""
    with pytest.raises(ValueError, match="Invalid JSON"):
        ci.configure_params(process_group_id="test-id", parameters="{invalid json}")


def test_configure_params_non_dict():
    """Test configure_params with non-dict JSON raises error."""
    with pytest.raises(ValueError, match="must be a JSON object"):
        ci.configure_params(process_group_id="test-id", parameters="[1, 2, 3]")


# =============================================================================
# Complex JSON Input Parsing Tests (no NiFi required for parsing validation)
# =============================================================================
# These tests verify that configure_params accepts various complex JSON inputs.
# They will fail on PG lookup (expected) but should NOT fail on JSON parsing.


def test_configure_params_json_embedded_quotes():
    """Test configure_params accepts JSON with embedded quotes."""
    # Should fail on PG lookup, not on JSON parsing
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"message": "value with \\"quotes\\""}'
        )


def test_configure_params_json_newlines():
    """Test configure_params accepts JSON with escaped newlines."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"multiline": "line1\\nline2"}'
        )


def test_configure_params_json_backslashes():
    """Test configure_params accepts JSON with backslashes (Windows paths)."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"path": "C:\\\\Users\\\\data"}'
        )


def test_configure_params_json_nested_dict():
    """Test configure_params accepts JSON with nested dict values."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"config": {"nested": "value"}}'
        )


def test_configure_params_json_list_value():
    """Test configure_params accepts JSON with list values."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"items": ["a", "b", "c"]}'
        )


def test_configure_params_json_null_value():
    """Test configure_params accepts JSON with null values."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"optional": null}'
        )


def test_configure_params_json_empty_string():
    """Test configure_params accepts JSON with empty string values."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"empty": ""}'
        )


def test_configure_params_json_unicode():
    """Test configure_params accepts JSON with Unicode characters."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"greeting": "Hello \\u4e16\\u754c"}'
        )


def test_configure_params_json_special_key_chars():
    """Test configure_params accepts JSON with special chars in keys."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"my-key": "value1", "my.key": "value2"}'
        )


def test_configure_params_json_mixed_types():
    """Test configure_params accepts JSON with mixed value types."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters='{"str": "text", "int": 42, "float": 3.14, "bool": true}'
        )


def test_configure_params_dict_input():
    """Test configure_params accepts dict input directly (not JSON string)."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters={"key": "value", "nested": {"deep": "data"}}
        )


def test_configure_params_dict_with_complex_values():
    """Test configure_params accepts dict with complex nested values."""
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_params(
            process_group_id="nonexistent-pg-id",
            parameters={
                "simple": "value",
                "with_quotes": 'say "hello"',
                "with_newline": "line1\nline2",
                "nested": {"list": [1, 2, 3]},
            }
        )


def test_list_flows_default_root():
    """Test list_flows defaults to root when no PG ID provided."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        # list_flows defaults to root PG, doesn't raise error
        result = ci.list_flows()
        assert isinstance(result, dict)
        assert "parent_id" in result
        assert "total_count" in result
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_list_flows_unversioned_new_keys(fix_pg):
    """An unversioned group has empty registry ids and string run counts."""
    parent = fix_pg.generate()
    child = fix_pg.generate(parent_pg=parent, suffix='_child')
    for descendants in (False, True):
        result = ci.list_flows(process_group_id=parent.id, descendants=descendants)
        entry = next(e for e in result["process_groups"] if e["id"] == child.id)
        assert entry["registry_id"] == entry["bucket_id"] == entry["flow_id"] == ""
        assert entry["running_count"] == "0"
        assert entry["stopped_count"] == "0"


def test_list_flows_versioned_ids(fix_deployed_git_flow):
    """A versioned group reports its registry, bucket and flow ids."""
    import nipyapi

    flow = fix_deployed_git_flow
    root_id = nipyapi.canvas.get_root_pg_id()
    for descendants in (False, True):
        result = ci.list_flows(process_group_id=root_id, descendants=descendants)
        entry = next(e for e in result["process_groups"] if e["id"] == flow.pg.id)
        assert entry["registry_id"] == flow.client.id
        assert entry["bucket_id"] == flow.bucket_id
        assert entry["flow_id"] == flow.flow_id
        assert entry["running_count"].isdigit()
        assert entry["stopped_count"].isdigit()


def test_change_flow_version_missing_pg_id():
    """Test change_flow_version without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.change_flow_version()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


# =============================================================================
# Upload Asset Tests (validates octet-stream in CI context)
# =============================================================================


def test_upload_asset_missing_params():
    """Test upload_asset without required params raises error."""
    old_pg = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    old_ctx = os.environ.pop("NIFI_PARAMETER_CONTEXT_ID", None)
    try:
        with pytest.raises(ValueError, match="Either process_group_id or context_id"):
            ci.upload_asset()
    finally:
        if old_pg:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_pg
        if old_ctx:
            os.environ["NIFI_PARAMETER_CONTEXT_ID"] = old_ctx


def test_upload_asset_missing_file():
    """Test upload_asset without file source raises error."""
    old_path = os.environ.pop("NIFI_ASSET_FILE_PATH", None)
    old_url = os.environ.pop("NIFI_ASSET_URL", None)
    try:
        with pytest.raises(ValueError, match="Either file_path or url"):
            ci.upload_asset(context_id="fake-id")
    finally:
        if old_path:
            os.environ["NIFI_ASSET_FILE_PATH"] = old_path
        if old_url:
            os.environ["NIFI_ASSET_URL"] = old_url


# =============================================================================
# Configure Inherited Params Integration Tests
# =============================================================================


def test_configure_inherited_params_missing_pg_id():
    """Test configure_inherited_params without process_group_id raises error."""
    old_pg = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.configure_inherited_params(parameters='{"key": "value"}')
    finally:
        if old_pg:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_pg


def test_configure_inherited_params_missing_parameters():
    """Test configure_inherited_params without parameters raises error."""
    old_params = os.environ.pop("NIFI_PARAMETERS", None)
    old_file = os.environ.pop("NIFI_PARAMETERS_FILE", None)
    try:
        with pytest.raises(ValueError, match="parameters or parameters_file is required"):
            ci.configure_inherited_params(process_group_id="test-id")
    finally:
        if old_params:
            os.environ["NIFI_PARAMETERS"] = old_params
        if old_file:
            os.environ["NIFI_PARAMETERS_FILE"] = old_file


def test_configure_inherited_params_invalid_json():
    """Test configure_inherited_params with invalid JSON raises error."""
    with pytest.raises(ValueError, match="Invalid JSON"):
        ci.configure_inherited_params(
            process_group_id="test-id",
            parameters="{not valid json}"
        )


def test_configure_inherited_params_non_dict():
    """Test configure_inherited_params with non-dict JSON raises error."""
    with pytest.raises(ValueError, match="must be a JSON object"):
        ci.configure_inherited_params(
            process_group_id="test-id",
            parameters='["list", "not", "dict"]'
        )


def test_configure_inherited_params_pg_not_found():
    """Test configure_inherited_params with non-existent PG raises error."""
    import uuid
    with pytest.raises(ValueError, match="Process group not found"):
        ci.configure_inherited_params(
            process_group_id=str(uuid.uuid4()),
            parameters='{"key": "value"}'
        )


def test_configure_inherited_params_no_context(fix_pg):
    """Test configure_inherited_params on PG without parameter context."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="has no parameter context"):
        ci.configure_inherited_params(
            process_group_id=pg.id,
            parameters='{"key": "value"}'
        )


def test_configure_inherited_params_dry_run(fix_pg, fix_context):
    """Test configure_inherited_params dry run mode."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="TestParam",
        value="initial_value",
        description="Test parameter"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Dry run should return plan without making changes
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters='{"TestParam": "new_value"}',
        dry_run=True
    )

    assert result["dry_run"] == "true"
    assert result["parameters_updated"] == "0"
    assert "TestParam" in result["plan"]

    # Verify value was NOT changed
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "TestParam"
    )
    assert test_param.parameter.value == "initial_value"


def test_configure_inherited_params_execute(fix_pg, fix_context):
    """Test configure_inherited_params actually updates parameter."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="ExecuteTestParam",
        value="old_value",
        description="Test parameter for execution"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Execute update (not dry run)
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters='{"ExecuteTestParam": "new_value"}',
        dry_run=False
    )

    assert result["dry_run"] == "false"
    assert result["parameters_updated"] == "1"
    assert result["contexts_modified"] == "1"

    # Verify value WAS changed
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "ExecuteTestParam"
    )
    assert test_param.parameter.value == "new_value"


def test_configure_inherited_params_empty_string(fix_pg, fix_context):
    """Test configure_inherited_params sets empty string correctly."""
    import nipyapi

    # Create context with a parameter that has a value
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="EmptyStringTestParam",
        value="initial_value",
        description="Test parameter for empty string"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Set to empty string
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters='{"EmptyStringTestParam": ""}',
        dry_run=False
    )

    assert result["dry_run"] == "false"
    assert result["parameters_updated"] == "1"

    # Verify value is empty string (not None, not masked)
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "EmptyStringTestParam"
    )
    assert test_param.parameter.value == ""


def test_configure_inherited_params_none_unsets_value(fix_pg, fix_context):
    """Test configure_inherited_params with None unsets the parameter value."""
    import nipyapi

    # Create context with a parameter that has a value
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="UnsetTestParam",
        value="value_to_remove",
        description="Test parameter for unsetting"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Pass None to unset the value (using Python API directly since JSON can't
    # distinguish null from missing)
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters={"UnsetTestParam": None},
        dry_run=False
    )

    assert result["dry_run"] == "false"
    assert result["parameters_updated"] == "1"

    # Verify value was unset (None)
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "UnsetTestParam"
    )
    assert test_param.parameter.value is None


def test_configure_inherited_params_not_found_error(fix_pg, fix_context):
    """Test configure_inherited_params with non-existent parameter."""
    import nipyapi

    # Create empty context
    ctx = fix_context.generate()

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Try to update non-existent parameter (without allow_override)
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters='{"NonExistentParam": "value"}',
        dry_run=False,
        allow_override=False
    )

    # Should have error about parameter not found
    assert "errors" in result
    assert "NonExistentParam" in result["errors"]
    assert "not found" in result["errors"]


def test_configure_inherited_params_allow_override(fix_pg, fix_context):
    """Test configure_inherited_params with allow_override creates new param."""
    import nipyapi

    # Create empty context
    ctx = fix_context.generate()

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Create non-existent parameter with allow_override
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters='{"NewOverrideParam": "created_value"}',
        dry_run=False,
        allow_override=True
    )

    assert result["dry_run"] == "false"
    assert result["parameters_updated"] == "1"
    # Plan shows "ParamName→ContextName" format
    assert "NewOverrideParam" in result["plan"]

    # Verify parameter was created
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    param_names = [p.parameter.name for p in updated_ctx.component.parameters]
    assert "NewOverrideParam" in param_names


# =============================================================================
# Upload Asset Integration Tests
# =============================================================================


def test_upload_asset_from_file_path(fix_context, tmp_path):
    """Test ci.upload_asset from local file path."""
    import nipyapi

    ctx = fix_context.generate()

    # Create a temp file
    test_file = tmp_path / "test_driver.jar"
    test_file.write_bytes(b"fake jar content for testing")

    result = ci.upload_asset(
        context_id=ctx.id,
        file_path=str(test_file)
    )

    assert result["asset_name"] == "test_driver.jar"
    assert result["context_id"] == ctx.id
    assert "asset_id" in result
    assert "asset_digest" in result
    assert result["parameter_updated"] == "false"

    # Clean up
    nipyapi.parameters.delete_asset(ctx.id, result["asset_id"])


def test_upload_asset_from_process_group(fix_pg, fix_context, tmp_path):
    """Test ci.upload_asset resolves context from process group."""
    import nipyapi

    # Create context and attach to PG
    ctx = fix_context.generate()
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Create a temp file
    test_file = tmp_path / "pg_asset.txt"
    test_file.write_bytes(b"content via pg resolution")

    result = ci.upload_asset(
        process_group_id=pg.id,
        file_path=str(test_file)
    )

    assert result["asset_name"] == "pg_asset.txt"
    assert result["context_id"] == ctx.id
    assert result["context_name"] == ctx.component.name

    # Clean up
    nipyapi.parameters.delete_asset(ctx.id, result["asset_id"])


def test_upload_asset_with_param_link(fix_context, tmp_path):
    """Test ci.upload_asset with parameter linking."""
    import nipyapi

    ctx = fix_context.generate()

    # Create a temp file
    test_file = tmp_path / "linked_driver.jar"
    test_file.write_bytes(b"driver content")

    result = ci.upload_asset(
        context_id=ctx.id,
        file_path=str(test_file),
        param_name="JDBC Driver"
    )

    assert result["parameter_updated"] == "true"
    assert result["parameter_name"] == "JDBC Driver"
    assert result["asset_name"] == "linked_driver.jar"

    # Verify parameter was created with asset reference
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    driver_param = next(
        (p for p in updated_ctx.component.parameters if p.parameter.name == "JDBC Driver"),
        None
    )
    assert driver_param is not None
    assert driver_param.parameter.referenced_assets is not None
    assert len(driver_param.parameter.referenced_assets) == 1
    assert driver_param.parameter.referenced_assets[0].id == result["asset_id"]

    # Clean up
    nipyapi.parameters.delete_parameter_from_context(updated_ctx, "JDBC Driver")
    nipyapi.parameters.delete_asset(ctx.id, result["asset_id"])


def test_configure_params_overrides_with_inherited_sensitivity(fix_pg, fix_inherited_chain):
    """configure_params writes the PG's own context and keeps sensitivity."""
    own, child = fix_inherited_chain
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, own.id)

    result = ci.configure_params(
        process_group_id=pg.id, parameters={"Owned": "b", "Secret": "t", "Count": 3}
    )

    assert result["parameters_count"] == "3"
    assert conftest.live_parameter(own.id, "Owned").value == "b"
    assert conftest.live_parameter(own.id, "Secret").sensitive
    assert conftest.live_parameter(own.id, "Count").value == "3"
    assert conftest.live_parameter(child.id, "Owned").value == "a"


def test_configure_params_skips_unchanged_and_clears(fix_pg, fix_inherited_chain):
    """A repeat run writes only sensitive values; None clears a value."""
    own = fix_inherited_chain.parent
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, own.id)
    ci.configure_params(process_group_id=pg.id, parameters={"Owned": "b", "Secret": "t"})

    again = ci.configure_params(process_group_id=pg.id, parameters={"Owned": "b", "Secret": "t"})
    assert again["parameters_updated"] == "Secret"
    assert again["parameters_unchanged"] == "1"

    ci.configure_params(process_group_id=pg.id, parameters={"Owned": None})
    assert conftest.live_parameter(own.id, "Owned").value is None


def test_configure_inherited_params_skips_unchanged(fix_pg, fix_inherited_chain):
    """Values already at the desired value are not written."""
    child = fix_inherited_chain.child
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, fix_inherited_chain.parent.id)

    result = ci.configure_inherited_params(
        process_group_id=pg.id, parameters={"Owned": "a", "Secret": "s"}
    )

    assert result["parameters_updated"] == "1"
    assert result["parameters_unchanged"] == "1"
    assert result["plan"] == f"Secret→{child.component.name}"
    assert conftest.live_parameter(child.id, "Owned").description == conftest.test_owned_param_description


def test_upload_asset_binds_in_owner_and_skips_repeat(fix_pg, fix_inherited_chain, tmp_path):
    """The asset goes to the context defining the parameter; a repeat run does nothing."""
    own, child = fix_inherited_chain
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, own.id)
    driver = tmp_path / "owner-driver.jar"
    driver.write_bytes(b"driver")

    first = ci.upload_asset(process_group_id=pg.id, file_path=str(driver), param_name="Owned")
    assert first["context_id"] == child.id
    assert first["uploaded"] == "true"
    assert first["parameter_updated"] == "true"
    bound = conftest.live_parameter(child.id, "Owned")
    assert bound.referenced_assets[0].id == first["asset_id"]
    assert bound.description == conftest.test_owned_param_description
    assert conftest.live_parameter(own.id, "Owned") is None

    again = ci.upload_asset(process_group_id=pg.id, file_path=str(driver), param_name="Owned")
    assert again["asset_id"] == first["asset_id"]
    assert again["uploaded"] == "false"
    assert again["parameter_updated"] == "false"


def test_upload_asset_replaces_changed_content_under_same_name(fix_context, tmp_path):
    """New content under an existing asset name is uploaded; NiFi keeps the asset ID."""
    ctx = fix_context.generate()
    driver = tmp_path / "driver.jar"
    driver.write_bytes(b"driver v1")
    first = ci.upload_asset(context_id=ctx.id, file_path=str(driver))
    driver.write_bytes(b"driver v2")

    again = ci.upload_asset(context_id=ctx.id, file_path=str(driver))

    assert again["uploaded"] == "true"
    assert again["asset_id"] == first["asset_id"]
    assert again["asset_digest"] == hashlib.sha256(b"driver v2").hexdigest()
    assert [a["digest"] for a in nipyapi.parameters.list_assets(ctx.id)] == [again["asset_digest"]]
    nipyapi.parameters.delete_asset(ctx.id, again["asset_id"])


def test_asset_for_provided_parameter_is_refused_before_upload(fix_param_provider, fix_context, tmp_path):
    """A parameter a provider supplies cannot take an asset; nothing is uploaded to its context."""
    applied = fix_param_provider.generate_applied()
    target = fix_context.generate(conftest.test_parameter_context_name + "_provided_target")
    nipyapi.parameters.set_inherited_parameter_contexts(target, [applied.context], mode="append")
    driver = tmp_path / "driver.jar"
    driver.write_bytes(b"driver")

    with pytest.raises(ValueError, match="provided by parameter provider"):
        ci.upload_asset(context_id=target.id, file_path=str(driver), param_name="HOME")
    result = ci.apply_parameters(
        context_id=target.id, assets=[{"parameter": "HOME", "file_path": str(driver)}]
    )

    assert "provided by parameter provider" in result["errors"]
    assert result["assets"] == []
    assert nipyapi.parameters.list_assets(applied.context.id) == []


def test_upload_asset_reuploads_same_name_asset_missing_content(fix_context, tmp_path):
    """A same-named asset whose content NiFi reports missing is uploaded again, not reused."""
    ctx = fix_context.generate()
    driver = tmp_path / "driver.jar"
    driver.write_bytes(b"driver")
    first = ci.upload_asset(context_id=ctx.id, file_path=str(driver))
    stale = [dict(a, missing_content=True) for a in nipyapi.parameters.list_assets(ctx.id)]

    with patch.object(nipyapi.parameters, "list_assets", return_value=stale):
        again = ci.upload_asset(context_id=ctx.id, file_path=str(driver))

    assert first["uploaded"] == "true"
    assert again["uploaded"] == "true"
    assert again["asset_name"] == "driver.jar"
    for asset_id in {first["asset_id"], again["asset_id"]}:
        nipyapi.parameters.delete_asset(ctx.id, asset_id)


def test_upload_asset_rejects_non_http_url(fix_context):
    """Only http and https URLs are downloaded."""
    ctx = fix_context.generate()
    with pytest.raises(ValueError, match="must use http or https"):
        ci.upload_asset(context_id=ctx.id, url="file:///etc/hosts")


def test_upload_asset_download_size_limit(fix_context):
    """A download larger than the configured limit is refused."""
    import nipyapi

    ctx = fix_context.generate()
    response = MagicMock()
    response.headers = {}
    response.iter_content.return_value = [b"x" * 6, b"x" * 6]
    response.__enter__.return_value = response
    with patch.object(nipyapi.config, "asset_download_max_bytes", 10), patch(
        "nipyapi.ci._parameter_plan.requests.get", return_value=response
    ) as get:
        with pytest.raises(ValueError, match="exceeds the 10-byte limit"):
            ci.upload_asset(context_id=ctx.id, url="https://example.invalid/big.jar")
    assert get.call_args.kwargs["timeout"] == nipyapi.config.long_max_wait
    assert nipyapi.parameters.list_assets(ctx.id) == []


def test_upload_asset_download_errors_hide_url(fix_context, caplog):
    """Download logs and errors name the file, never the URL."""
    import logging

    import requests

    ctx = fix_context.generate()
    url = "https://user:secret@example.invalid/drv.jar?token=hidden"
    failed = MagicMock(ok=False, status_code=403)
    failed.__enter__.return_value = failed
    caplog.set_level(logging.DEBUG)
    with patch("nipyapi.ci._parameter_plan.requests.get", return_value=failed):
        with pytest.raises(ValueError, match="'drv.jar': HTTP 403") as denied:
            ci.upload_asset(context_id=ctx.id, url=url)
    with patch(
        "nipyapi.ci._parameter_plan.requests.get",
        side_effect=requests.ConnectionError(f"cannot reach {url}"),
    ):
        with pytest.raises(ValueError, match="'drv.jar': ConnectionError") as unreachable:
            ci.upload_asset(context_id=ctx.id, url=url)
    for text in (str(denied.value), str(unreachable.value), caplog.text):
        assert "secret" not in text and "token" not in text
    assert unreachable.value.__cause__ is None


def test_apply_parameters_routes_and_skips(fix_inherited_chain):
    """Parameters go to their owner, unchanged ones are skipped, sensitive ones always written."""
    parent, child = fix_inherited_chain
    with patch.object(
        nipyapi.parameters,
        "update_parameter_context",
        wraps=nipyapi.parameters.update_parameter_context,
    ) as update:
        result = ci.apply_parameters(
            context_id=parent.id, parameters={"Owned": "a", "Secret": "s", "Local": "y"}
        )
    actions = {e["parameter"]: (e["action"], e["context_id"]) for e in result["plan"]}
    assert actions == {
        "Owned": ("UNCHANGED", child.id),
        "Secret": ("UPDATE", child.id),
        "Local": ("UPDATE", parent.id),
    }
    assert "errors" not in result
    assert all("value" not in e for e in result["plan"])
    by_name = {e["parameter"]: e for e in result["plan"]}
    assert by_name["Secret"]["inherited"] and not by_name["Local"]["inherited"]
    assert by_name["Secret"]["context_name"] == child.component.name
    assert "affects every context inheriting" in by_name["Secret"]["detail"]
    assert "inherit" not in by_name["Local"]["detail"]
    assert update.call_count == 2
    assert result["contexts_modified"] == "2"
    assert result["parameters_updated"] == "2"
    assert result["parameters_unchanged"] == "1"
    assert conftest.live_parameter(parent.id, "Local").value == "y"
    assert conftest.live_parameter(child.id, "Owned").description == conftest.test_owned_param_description
    assert conftest.live_parameter(child.id, "Secret").sensitive


def test_apply_parameters_overrides(fix_inherited_chain):
    """Overrides are written in the target, with the inherited sensitivity."""
    parent, child = fix_inherited_chain
    result = ci.apply_parameters(
        context_id=parent.id,
        overrides={"Owned": "b", "Secret": "t", "Local": "x", "New": 1},
    )
    actions = {e["parameter"]: (e["action"], e["context_id"]) for e in result["plan"]}
    assert actions == {
        "Owned": ("OVERRIDE", parent.id),
        "Secret": ("OVERRIDE", parent.id),
        "Local": ("UNCHANGED", parent.id),
        "New": ("CREATE", parent.id),
    }
    by_name = {e["parameter"]: e for e in result["plan"]}
    assert by_name["Owned"]["overrides"] == child.component.name
    assert "will not apply" in by_name["Owned"]["detail"]
    assert by_name["New"]["overrides"] is None
    assert not any(e["inherited"] for e in result["plan"])
    assert conftest.live_parameter(parent.id, "Owned").value == "b"
    assert conftest.live_parameter(parent.id, "Secret").sensitive
    assert conftest.live_parameter(parent.id, "New").value == "1"
    assert conftest.live_parameter(child.id, "Owned").value == "a"


def test_apply_parameters_plan_errors_write_nothing(fix_inherited_chain, fix_context):
    """Unknown or repeated names are errors and no values are written; inheritance is."""
    parent, child = fix_inherited_chain
    extra = fix_context.generate(name=conftest.test_parameter_context_name + "_extra")
    result = ci.apply_parameters(
        context_id=parent.id,
        inherited_contexts=[extra.component.name],
        parameters={"Missing": "v", "Local": "z"},
        overrides={"Local": "z"},
    )
    assert "'Missing' not found" in result["errors"]
    assert "'Local' is declared more than once" in result["errors"]
    assert result["parameters_updated"] == "0"
    assert result["contexts_modified"] == "0"
    assert conftest.live_parameter(parent.id, "Local").value == "x"
    assert result["inherited_added"] == [extra.component.name]
    live = nipyapi.parameters.get_parameter_context(parent.id, identifier_type="id")
    assert [c.id for c in live.component.inherited_parameter_contexts] == [child.id, extra.id]

    split = ci.apply_parameters(
        context_id=parent.id, parameters={"Owned": "b"}, overrides={"Owned": "c"}
    )
    assert "errors" not in split
    assert sorted(e["context_id"] for e in split["plan"]) == sorted([parent.id, child.id])


def test_apply_parameters_inherits_and_skips_present(fix_inherited_chain, fix_context):
    """Inherited contexts are appended once, by name or ID, and their parameters are then known."""
    parent, child = fix_inherited_chain
    extra = fix_context.generate(name=conftest.test_parameter_context_name + "_extra")
    nipyapi.parameters.upsert_parameter_to_context(
        extra, nipyapi.parameters.prepare_parameter("Extra", "e")
    )
    result = ci.apply_parameters(
        context_id=parent.id,
        inherited_contexts=json.dumps([child.component.name, extra.component.name]),
        parameters={"Extra": "f"},
    )
    assert result["inherited_added"] == [extra.component.name]
    assert [(e["action"], e["context_id"]) for e in result["plan"]] == [("UPDATE", extra.id)]
    assert conftest.live_parameter(extra.id, "Extra").value == "f"
    live = nipyapi.parameters.get_parameter_context(parent.id, identifier_type="id")
    assert [c.id for c in live.component.inherited_parameter_contexts] == [child.id, extra.id]

    with patch.object(nipyapi.parameters, "set_inherited_parameter_contexts") as inherit:
        again = ci.apply_parameters(context_id=parent.id, inherited_contexts=[extra.id])
    inherit.assert_not_called()
    assert again["inherited_added"] == []

    with pytest.raises(ValueError):
        ci.apply_parameters(context_id=parent.id, inherited_contexts=["no such context"])


def test_apply_parameters_asset_binds_in_owner(fix_pg, fix_inherited_chain, tmp_path):
    """Through a process group, an asset goes to the context defining its parameter, once."""
    own, child = fix_inherited_chain
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, own.id)
    driver = tmp_path / "apply-driver.jar"
    driver.write_bytes(b"driver")
    assets = [{"parameter": "Owned", "file_path": str(driver)}]

    first = ci.apply_parameters(process_group_id=pg.id, assets=assets)
    assert first["context_id"] == own.id
    by_param = {a["parameter"]: a for a in first["assets"]}
    assert by_param["Owned"]["uploaded"] == "true"
    assert by_param["Owned"]["context"] == child.component.name
    actions = {e["parameter"]: (e["action"], e["context_id"]) for e in first["plan"]}
    assert actions == {"Owned": ("BIND", child.id)}
    bound = conftest.live_parameter(child.id, "Owned")
    assert bound.referenced_assets[0].id == by_param["Owned"]["asset_id"]
    assert bound.description == conftest.test_owned_param_description
    assert conftest.live_parameter(own.id, "Owned") is None

    again = ci.apply_parameters(process_group_id=pg.id, assets=assets)
    assert [a["uploaded"] for a in again["assets"]] == ["false"]
    assert [e["action"] for e in again["plan"]] == ["UNCHANGED"]
    assert again["contexts_modified"] == "0"

    undefined = ci.apply_parameters(
        process_group_id=pg.id,
        assets=assets + [{"parameter": "Driver", "file_path": str(driver), "name": "local.jar"}],
    )
    assert "Asset parameter 'Driver' is not defined" in undefined["errors"]
    assert undefined["assets"] == []
    assert undefined["parameters_updated"] == "0"
    assert "local.jar" not in [a["name"] for a in nipyapi.parameters.list_assets(own.id)]
    assert conftest.live_parameter(own.id, "Driver") is None

    with pytest.raises(ValueError, match="both a value and an asset"):
        ci.apply_parameters(process_group_id=pg.id, assets=assets, parameters={"Owned": "a"})
    with pytest.raises(ValueError, match="exactly one of"):
        ci.apply_parameters(process_group_id=pg.id, assets=[{"parameter": "Owned"}])


def test_apply_parameters_dry_run_writes_nothing(fix_inherited_chain, fix_context, tmp_path):
    """A dry run reports inheritance, assets and the plan without writing any of them."""
    parent, child = fix_inherited_chain
    extra = fix_context.generate(name=conftest.test_parameter_context_name + "_extra")
    driver = tmp_path / "dry-driver.jar"
    driver.write_bytes(b"driver")
    with patch.dict(os.environ, {"NIFI_DRY_RUN": "true"}):
        result = ci.apply_parameters(
            context_id=parent.id,
            inherited_contexts=[extra.id],
            parameters={"Secret": "t"},
            overrides={"Owned": "b"},
            assets=[{"parameter": "Local", "file_path": str(driver)}],
        )
    assert result["dry_run"] == "true"
    assert result["inherited_added"] == [extra.component.name]
    assert result["assets"][0]["uploaded"] == "true"
    assert result["assets"][0]["asset_id"] is None
    actions = {e["parameter"]: e["action"] for e in result["plan"]}
    assert actions == {"Secret": "UPDATE", "Owned": "OVERRIDE", "Local": "BIND"}
    assert result["parameters_updated"] == "0"
    assert result["contexts_modified"] == "0"
    live = nipyapi.parameters.get_parameter_context(parent.id, identifier_type="id")
    assert [c.id for c in live.component.inherited_parameter_contexts] == [child.id]
    assert nipyapi.parameters.list_assets(parent.id) == []
    assert conftest.live_parameter(parent.id, "Local").value == "x"
    assert conftest.live_parameter(parent.id, "Owned") is None


def test_parameter_plan_asset_references(fix_inherited_chain):
    """The planner binds asset references, refuses them on sensitive parameters, and checks shape."""
    parent, child = fix_inherited_chain
    asset = nipyapi.parameters.upload_asset(child.id, file_bytes=b"jar", filename="plan-driver.jar")
    plan = _parameter_plan.plan_changes(parent.id, owner_values={"Owned": asset})
    assert [(e["action"], e["context_id"]) for e in plan["entries"]] == [("BIND", child.id)]
    _parameter_plan.apply_changes(plan)
    bound = conftest.live_parameter(child.id, "Owned")
    assert bound.referenced_assets[0].id == asset["id"]

    # NiFi's own reference type is accepted as well as the upload_asset dict
    again = _parameter_plan.plan_changes(parent.id, owner_values={"Owned": bound.referenced_assets[0]})
    assert [e["action"] for e in again["entries"]] == ["UNCHANGED"]
    assert not again["changes"]

    replace = _parameter_plan.plan_changes(parent.id, owner_values={"Owned": "a"})
    assert [e["action"] for e in replace["entries"]] == ["UPDATE"]
    assert "replaces the reference" in replace["warnings"][0]

    overridden = _parameter_plan.plan_changes(parent.id, target_values={"Owned": asset})
    assert [(e["action"], e["context_id"]) for e in overridden["entries"]] == [
        ("OVERRIDE", parent.id)
    ]
    # NiFi refuses an asset on a sensitive parameter, so the plan errors first
    for kwarg in ("owner_values", "target_values"):
        refused = _parameter_plan.plan_changes(parent.id, **{kwarg: {"Secret": asset}})
        assert "cannot reference assets" in refused["errors"][0]
        assert not refused["changes"]
    with pytest.raises(ValueError, match="Parameter plan has errors"):
        _parameter_plan.apply_changes(refused)
    # One asset per parameter, and a reference needs both id and name
    with pytest.raises(ValueError, match="not a list"):
        _parameter_plan.plan_changes(parent.id, owner_values={"Owned": [asset]})
    with pytest.raises(ValueError, match="needs 'id' and 'name'"):
        _parameter_plan.plan_changes(parent.id, owner_values={"Owned": {"id": "x"}})


def test_upload_asset_custom_filename(fix_context, tmp_path):
    """Test ci.upload_asset with custom filename override."""
    import nipyapi

    ctx = fix_context.generate()

    # Create a temp file with one name
    test_file = tmp_path / "original_name.txt"
    test_file.write_bytes(b"some content")

    # Upload with different name
    result = ci.upload_asset(
        context_id=ctx.id,
        file_path=str(test_file),
        filename="custom_name.txt"
    )

    assert result["asset_name"] == "custom_name.txt"

    # Clean up
    nipyapi.parameters.delete_asset(ctx.id, result["asset_id"])


def test_upload_asset_file_not_found(fix_context):
    """Test ci.upload_asset with non-existent file raises error."""

    ctx = fix_context.generate()

    with pytest.raises(ValueError, match="File not found"):
        ci.upload_asset(
            context_id=ctx.id,
            file_path="/non/existent/path/file.jar"
        )


def test_upload_asset_invalid_context():
    """Test ci.upload_asset with invalid context_id raises error."""
    import uuid

    with pytest.raises(ValueError, match="Parameter context not found"):
        ci.upload_asset(
            context_id=str(uuid.uuid4()),
            file_path="/some/path.jar"
        )


# =============================================================================
# commit_flow Tests
# =============================================================================


def test_commit_flow_missing_pg_id():
    """Test commit_flow without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.commit_flow()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_commit_flow_initial_missing_registry(fix_pg):
    """Test commit_flow initial commit requires registry_client."""
    pg = fix_pg.generate()
    old_reg = os.environ.pop("NIFI_REGISTRY_CLIENT", None)
    try:
        with pytest.raises(ValueError, match="registry_client is required"):
            ci.commit_flow(process_group_id=pg.id)
    finally:
        if old_reg:
            os.environ["NIFI_REGISTRY_CLIENT"] = old_reg


def test_commit_flow_initial_missing_bucket(fix_pg):
    """Test commit_flow initial commit requires bucket."""
    pg = fix_pg.generate()
    old_bucket = os.environ.pop("NIFI_BUCKET", None)
    try:
        with pytest.raises(ValueError, match="bucket is required"):
            ci.commit_flow(process_group_id=pg.id, registry_client="test-client")
    finally:
        if old_bucket:
            os.environ["NIFI_BUCKET"] = old_bucket


def test_commit_flow_no_changes(fix_deployed_git_flow):
    """Test commit_flow on UP_TO_DATE flow returns no-changes message."""
    pg = fix_deployed_git_flow.pg

    result = ci.commit_flow(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert "message" in result
    assert result["initial_commit"] is False


# =============================================================================
# get_flow_versions Tests
# =============================================================================


def test_get_flow_versions_missing_pg_id():
    """Test get_flow_versions without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.get_flow_versions()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_get_flow_versions_not_versioned(fix_pg):
    """Test get_flow_versions on non-versioned PG raises error."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="not under version control"):
        ci.get_flow_versions(process_group_id=pg.id)


def test_get_flow_versions_success(fix_deployed_git_flow):
    """Test get_flow_versions returns version history."""
    pg = fix_deployed_git_flow.pg

    result = ci.get_flow_versions(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert "flow_id" in result
    assert "bucket_id" in result
    assert "registry_id" in result
    assert "current_version" in result
    assert "state" in result
    assert "version_count" in result
    assert "versions" in result
    assert isinstance(result["versions"], list)
    assert result["version_count"] >= 1


# =============================================================================
# detach_flow Tests
# =============================================================================


def test_detach_flow_missing_pg_id():
    """Test detach_flow without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.detach_flow()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_detach_flow_not_versioned(fix_pg):
    """Test detach_flow on non-versioned PG raises error."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="not under version control"):
        ci.detach_flow(process_group_id=pg.id)


def test_detach_flow_success(fix_deployed_git_flow):
    """Test detach_flow removes version control."""
    import nipyapi

    # Deploy a fresh flow for this test since we'll modify version control
    token = os.environ.get('GH_REGISTRY_TOKEN')
    if not token:
        pytest.skip("GH_REGISTRY_TOKEN not set")

    root_id = nipyapi.canvas.get_root_pg_id()
    pg = nipyapi.versioning.deploy_git_registry_flow(
        registry_client_id=fix_deployed_git_flow.client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_cicd_demo',
        parent_id=root_id,
        location=(700, 700),
        version=None
    )

    try:
        # Verify it's under version control
        vci = pg.component.version_control_information
        assert vci is not None

        # Detach
        result = ci.detach_flow(process_group_id=pg.id)

        assert isinstance(result, dict)
        assert result["detached"] is True
        assert result["process_group_name"] == pg.component.name
        assert "previous_flow_id" in result

        # Verify no longer under version control
        updated_pg = nipyapi.canvas.get_process_group(pg.id, 'id')
        assert updated_pg.component.version_control_information is None
    finally:
        # Cleanup
        try:
            nipyapi.canvas.schedule_process_group(pg.id, scheduled=False)
            nipyapi.canvas.delete_process_group(pg, force=True)
        except Exception:
            pass


# =============================================================================
# get_flow_diff Tests
# =============================================================================


def test_get_flow_diff_missing_pg_id():
    """Test get_flow_diff without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.get_flow_diff()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_get_flow_diff_not_versioned(fix_pg):
    """Test get_flow_diff on non-versioned PG raises error."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="not under version control"):
        ci.get_flow_diff(process_group_id=pg.id)


def test_get_flow_diff_no_modifications(fix_deployed_git_flow):
    """Test get_flow_diff on clean flow returns empty modifications."""
    pg = fix_deployed_git_flow.pg

    result = ci.get_flow_diff(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert "process_group_id" in result
    assert "process_group_name" in result
    assert "flow_id" in result
    assert "current_version" in result
    assert "state" in result
    assert "modification_count" in result
    assert "modifications" in result
    assert isinstance(result["modifications"], list)
    # Clean flow should have no modifications
    assert result["modification_count"] == 0


def test_get_flow_diff_with_modifications(fix_deployed_git_flow):
    """Test get_flow_diff detects local changes."""
    import nipyapi

    pg = fix_deployed_git_flow.pg

    # Make a local modification - update a processor's scheduling
    processors = nipyapi.canvas.list_all_processors(pg.id)
    if not processors:
        pytest.skip("No processors in test flow")

    proc = processors[0]
    original_period = proc.component.config.scheduling_period

    # Modify the processor
    nipyapi.canvas.update_processor(
        proc,
        nipyapi.nifi.ProcessorConfigDTO(
            scheduling_period="999 sec"
        )
    )

    try:
        result = ci.get_flow_diff(process_group_id=pg.id)

        assert isinstance(result, dict)
        assert result["modification_count"] >= 1
        assert len(result["modifications"]) >= 1

        # Check the modification structure
        mod = result["modifications"][0]
        assert "component_id" in mod
        assert "component_name" in mod
        assert "component_type" in mod
        assert "changes" in mod
    finally:
        # Revert the modification
        nipyapi.versioning.revert_flow_ver(pg, wait=True)


# =============================================================================
# export_flow_definition Tests
# =============================================================================


def test_export_flow_definition_missing_pg_id():
    """Test export_flow_definition without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.export_flow_definition()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_export_flow_definition_invalid_mode():
    """Test export_flow_definition with invalid mode raises error."""
    with pytest.raises(ValueError, match="mode must be 'json' or 'yaml'"):
        ci.export_flow_definition(process_group_id="test-id", mode="xml")


def test_export_flow_definition_to_stdout(fix_pg):
    """Test export_flow_definition returns flow definition when no file_path."""
    pg = fix_pg.generate()

    result = ci.export_flow_definition(process_group_id=pg.id)

    assert isinstance(result, dict)
    assert result["process_group_id"] == pg.id
    assert result["process_group_name"] == pg.component.name
    assert result["file_path"] == "stdout"
    assert result["format"] == "json"
    assert "flow_definition" in result
    assert len(result["flow_definition"]) > 0


def test_export_flow_definition_to_file(fix_pg, tmp_path):
    """Test export_flow_definition writes to file."""
    pg = fix_pg.generate()
    output_file = tmp_path / "exported_flow.json"

    result = ci.export_flow_definition(
        process_group_id=pg.id,
        file_path=str(output_file)
    )

    assert isinstance(result, dict)
    assert result["process_group_id"] == pg.id
    assert result["file_path"] == str(output_file)
    assert result["format"] == "json"
    assert "flow_definition" not in result  # Not included when writing to file
    assert output_file.exists()
    assert output_file.stat().st_size > 0


def test_export_flow_definition_yaml_format(fix_pg):
    """Test export_flow_definition with YAML format."""
    pg = fix_pg.generate()

    result = ci.export_flow_definition(process_group_id=pg.id, mode="yaml")

    assert result["format"] == "yaml"
    assert "flow_definition" in result
    # YAML should not start with { like JSON
    flow_def = result["flow_definition"]
    assert not flow_def.strip().startswith("{")


# =============================================================================
# import_flow_definition Tests
# =============================================================================


def test_import_flow_definition_missing_source():
    """Test import_flow_definition without file_path or flow_definition raises error."""
    old_path = os.environ.pop("NIFI_FLOW_FILE_PATH", None)
    old_def = os.environ.pop("NIFI_FLOW_DEFINITION", None)
    try:
        with pytest.raises(ValueError, match="Either file_path or flow_definition"):
            ci.import_flow_definition()
    finally:
        if old_path:
            os.environ["NIFI_FLOW_FILE_PATH"] = old_path
        if old_def:
            os.environ["NIFI_FLOW_DEFINITION"] = old_def


def test_import_flow_definition_both_sources():
    """Test import_flow_definition with both sources raises error."""
    with pytest.raises(ValueError, match="Provide either file_path or flow_definition"):
        ci.import_flow_definition(
            file_path="/some/path.json",
            flow_definition='{"flowContents": {}}'
        )


def test_import_flow_definition_file_not_found():
    """Test import_flow_definition with non-existent file raises error."""
    with pytest.raises(ValueError, match="Flow definition file not found"):
        ci.import_flow_definition(file_path="/non/existent/flow.json")


def test_import_flow_definition_roundtrip(fix_pg, tmp_path):
    """Test export then import creates equivalent process group."""
    import nipyapi

    # Create a PG with some content
    pg = fix_pg.generate()

    # Add a processor to make it non-empty
    nipyapi.canvas.create_processor(
        parent_pg=pg,
        processor=nipyapi.canvas.get_processor_type('GenerateFlowFile'),
        location=(100, 100),
        name="test_roundtrip_processor",
        config=nipyapi.nifi.ProcessorConfigDTO(
            scheduling_period='10s',
            auto_terminated_relationships=['success']
        )
    )

    # Export it
    export_result = ci.export_flow_definition(process_group_id=pg.id)
    flow_def = export_result["flow_definition"]

    # Import it as a new PG
    import_result = ci.import_flow_definition(flow_definition=flow_def)

    try:
        assert import_result["process_group_name"] == pg.component.name
        assert import_result["source"] == "string"

        # Verify the imported PG has the processor
        imported_pg = nipyapi.canvas.get_process_group(
            import_result["process_group_id"], "id"
        )
        processors = nipyapi.canvas.list_all_processors(imported_pg.id)
        assert len(processors) >= 1
        proc_names = [p.component.name for p in processors]
        assert "test_roundtrip_processor" in proc_names
    finally:
        # Clean up the imported PG
        try:
            imported = nipyapi.canvas.get_process_group(
                import_result["process_group_id"], "id"
            )
            nipyapi.canvas.delete_process_group(imported, force=True)
        except Exception:
            pass


def test_import_flow_definition_from_file(fix_pg, tmp_path):
    """Test import_flow_definition from a file."""
    import nipyapi

    pg = fix_pg.generate()

    # Export to file
    output_file = tmp_path / "flow_to_import.json"
    ci.export_flow_definition(
        process_group_id=pg.id,
        file_path=str(output_file)
    )

    # Import from file
    import_result = ci.import_flow_definition(
        file_path=str(output_file),
        location=(500, 500)
    )

    try:
        assert import_result["source"] == "file"
        assert import_result["process_group_name"] == pg.component.name
    finally:
        # Clean up
        try:
            imported = nipyapi.canvas.get_process_group(
                import_result["process_group_id"], "id"
            )
            nipyapi.canvas.delete_process_group(imported, force=True)
        except Exception:
            pass


# =============================================================================
# NAR Management CI Tests
# =============================================================================

# Test NAR file path - set via environment variable
TEST_NAR_PATH = os.environ.get("TEST_NAR_PATH")


def test_list_nars():
    """Test list_nars CI function."""
    result = ci.list_nars()
    assert isinstance(result, dict)
    assert "count" in result
    assert "nars" in result
    assert isinstance(result["nars"], list)


def test_upload_nar_missing_file():
    """Test upload_nar without file_path raises error."""
    old_val = os.environ.pop("NIFI_NAR_FILE_PATH", None)
    try:
        with pytest.raises(ValueError, match="file_path is required"):
            ci.upload_nar()
    finally:
        if old_val:
            os.environ["NIFI_NAR_FILE_PATH"] = old_val


def test_upload_nar_file_not_found():
    """Test upload_nar with non-existent file raises error."""
    with pytest.raises(ValueError, match="NAR file not found"):
        ci.upload_nar(file_path="/non/existent/file.nar")


def test_delete_nar_missing_args():
    """Test delete_nar without identifier or coordinate raises error."""
    # Clear relevant env vars
    old_id = os.environ.pop("NIFI_NAR_ID", None)
    old_group = os.environ.pop("NIFI_NAR_GROUP", None)
    old_artifact = os.environ.pop("NIFI_NAR_ARTIFACT", None)
    old_version = os.environ.pop("NIFI_NAR_VERSION", None)
    try:
        with pytest.raises(ValueError, match="Either identifier or"):
            ci.delete_nar()
    finally:
        if old_id:
            os.environ["NIFI_NAR_ID"] = old_id
        if old_group:
            os.environ["NIFI_NAR_GROUP"] = old_group
        if old_artifact:
            os.environ["NIFI_NAR_ARTIFACT"] = old_artifact
        if old_version:
            os.environ["NIFI_NAR_VERSION"] = old_version


def test_delete_nar_not_found():
    """Test delete_nar with non-existent coordinate raises error."""
    with pytest.raises(ValueError, match="NAR not found"):
        ci.delete_nar(
            group="non-existent-group",
            artifact="non-existent-nar",
            version="0.0.0"
        )


@pytest.mark.skipif(TEST_NAR_PATH is None, reason="TEST_NAR_PATH not set")
def test_upload_delete_nar_roundtrip():
    """Test uploading and deleting a NAR via CI functions."""
    # Upload
    upload_result = ci.upload_nar(file_path=TEST_NAR_PATH)

    assert isinstance(upload_result, dict)
    assert "identifier" in upload_result
    assert "group" in upload_result
    assert "artifact" in upload_result
    assert "version" in upload_result
    assert upload_result["state"] == "Installed"

    try:
        # Verify it appears in list
        list_result = ci.list_nars()
        assert any(
            n["identifier"] == upload_result["identifier"]
            for n in list_result["nars"]
        )
    finally:
        # Delete it
        delete_result = ci.delete_nar(identifier=upload_result["identifier"])
        assert delete_result["deleted"] == "true"

        # Verify deletion
        list_result = ci.list_nars()
        assert not any(
            n["identifier"] == upload_result["identifier"]
            for n in list_result["nars"]
        )


# =============================================================================
# Config Verification CI Tests
# =============================================================================


class TestVerifyConfigValidation:
    """Test verify_config validation logic (no NiFi required)."""

    def test_missing_process_group_id(self):
        """Test missing process_group_id raises ValueError."""
        old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
        try:
            with pytest.raises(ValueError, match="process_group_id is required"):
                ci.verify_config()
        finally:
            if old_val:
                os.environ["NIFI_PROCESS_GROUP_ID"] = old_val

    def test_process_group_id_from_env(self):
        """Test that process_group_id can be read from environment."""
        # Mock canvas functions to avoid actual NiFi calls
        mock_pg = MagicMock()
        mock_pg.component.name = "TestPG"

        with patch.dict(os.environ, {"NIFI_PROCESS_GROUP_ID": "test-pg-id"}):
            with patch("nipyapi.canvas.get_process_group", return_value=mock_pg):
                with patch("nipyapi.canvas.list_all_controllers", return_value=[]):
                    with patch("nipyapi.canvas.list_all_processors", return_value=[]):
                        with patch("nipyapi.canvas.list_all_input_ports", return_value=[]):
                            with patch("nipyapi.canvas.list_all_output_ports", return_value=[]):
                                result = ci.verify_config()
                                assert result["verified"] == "true"
                                assert result["process_group_name"] == "TestPG"


def test_verify_config_empty_pg(fix_pg):
    """Test verify_config on empty process group succeeds."""
    f_pg = fix_pg.generate()

    result = ci.verify_config(process_group_id=f_pg.id)

    assert result["verified"] == "true"
    assert result["failed_count"] == 0
    assert result["controller_results"] == []
    assert result["processor_results"] == []


def test_verify_config_with_processor(fix_pg, fix_proc):
    """Test verify_config verifies processors."""
    f_pg = fix_pg.generate()
    f_p1 = fix_proc.generate(parent_pg=f_pg)

    result = ci.verify_config(process_group_id=f_pg.id)

    assert "processor_results" in result
    assert len(result["processor_results"]) == 1
    assert result["processor_results"][0]["id"] == f_p1.id


def test_verify_config_with_controller(fix_pg, fix_cont):
    """Test verify_config verifies controller services."""
    f_pg = fix_pg.generate()
    f_c1 = fix_cont(parent_pg=f_pg)

    result = ci.verify_config(process_group_id=f_pg.id)

    assert "controller_results" in result
    assert len(result["controller_results"]) == 1
    assert result["controller_results"][0]["id"] == f_c1.id


def test_verify_config_returns_failures(fix_pg):
    """Test verify_config returns failure info when verification fails."""
    import nipyapi

    f_pg = fix_pg.generate()

    # Create a DBCPConnectionPool which will fail verification (missing config)
    dbcp_type = [t for t in nipyapi.canvas.list_all_controller_types()
                 if t.type == 'org.apache.nifi.dbcp.DBCPConnectionPool']
    if not dbcp_type:
        pytest.skip("DBCPConnectionPool not available")

    controller = nipyapi.canvas.create_controller(f_pg, dbcp_type[0], name='TestDBCP')

    try:
        # Should return result with verified=false (not raise)
        result = ci.verify_config(process_group_id=f_pg.id)
        assert result["verified"] == "false"
        assert result["failed_count"] > 0
        assert len(result["controller_results"]) == 1
        assert result["controller_results"][0]["success"] is False

    finally:
        nipyapi.canvas.delete_controller(controller)


def test_verify_config_skips_enabled_controllers(fix_pg, fix_cont):
    """Test that verify_config skips enabled controller services."""
    import nipyapi

    f_pg = fix_pg.generate()
    f_c1 = fix_cont(parent_pg=f_pg)

    # Enable the controller
    f_c1 = nipyapi.canvas.schedule_controller(f_c1, True)

    try:
        result = ci.verify_config(process_group_id=f_pg.id)

        # Controller should be skipped
        assert len(result["controller_results"]) == 1
        assert result["controller_results"][0]["skipped"] is True

    finally:
        # Cleanup: disable the controller
        nipyapi.canvas.schedule_controller(f_c1, False)


def test_verify_config_ignores_ancestor_controllers(fix_pg, fix_cont):
    """verify_config must be scoped to the provided PG — no ancestor CSes."""
    parent = fix_pg.generate()
    child = fix_pg.generate(parent_pg=parent)
    f_c_ancestor = fix_cont(parent_pg=parent)
    f_c_target = fix_cont(parent_pg=child)

    result = ci.verify_config(process_group_id=child.id)

    # Only the child's controller service should appear in the results
    result_ids = {r["id"] for r in result["controller_results"]}
    assert f_c_target.id in result_ids
    assert f_c_ancestor.id not in result_ids
    assert len(result["controller_results"]) == 1
    assert result["process_group_name"] == child.component.name


def test_verify_config_includes_descendant_controllers(fix_pg, fix_cont):
    """verify_config must recurse into descendant PGs for controllers (R5)."""
    parent = fix_pg.generate()
    child = fix_pg.generate(parent_pg=parent)
    f_c_descendant = fix_cont(parent_pg=child)

    result = ci.verify_config(process_group_id=parent.id)

    # The descendant PG's controller service must appear in the results
    result_ids = {r["id"] for r in result["controller_results"]}
    assert f_c_descendant.id in result_ids


def test_verify_config_with_invalid_port(fix_pg, fix_port):
    """Test verify_config detects invalid ports (R4)."""
    f_pg = fix_pg.generate()
    # Port with no connection — NiFi marks it invalid
    f_port = fix_port.generate(parent_pg=f_pg)

    result = ci.verify_config(process_group_id=f_pg.id)

    assert result["verified"] == "false"
    assert result["failed_count"] > 0
    assert "port_results" in result
    failed_ports = [r for r in result["port_results"] if r.get("success") is False]
    assert len(failed_ports) == 1
    assert failed_ports[0]["id"] == f_port.id
    assert len(failed_ports[0]["failures"]) > 0
    # Same failure shape as controller and processor results
    for failure in failed_ports[0]["failures"]:
        assert set(failure) == {"step", "explanation"}
        assert failure["explanation"]


def test_get_status_port_counts(fix_pg, fix_port):
    """Test get_status reports accurate port counts (R1, R2)."""
    f_pg = fix_pg.generate()
    # Stopped output port (invalid due to no connection)
    fix_port.generate(parent_pg=f_pg)

    result = ci.get_status(process_group_id=f_pg.id)

    assert result["total_output_ports"] == "1"
    assert result["invalid_output_ports"] == "1"
    assert result["total_input_ports"] == "0"
    # Processors should be accurate (not conflated with ports)
    assert result["invalid_processors"] == "0"


# =============================================================================
# Export Parameters Tests
# =============================================================================


def test_export_parameters_missing_pg_id():
    """Test export_parameters without process_group_id raises error."""
    old_val = os.environ.pop("NIFI_PROCESS_GROUP_ID", None)
    try:
        with pytest.raises(ValueError, match="process_group_id is required"):
            ci.export_parameters()
    finally:
        if old_val:
            os.environ["NIFI_PROCESS_GROUP_ID"] = old_val


def test_export_parameters_invalid_mode():
    """Test export_parameters with invalid mode raises error."""
    # Use context_id to skip PG resolution and test mode validation directly
    with pytest.raises(ValueError, match="mode must be 'json' or 'yaml'"):
        ci.export_parameters(context_id="test-id", mode="xml")


def test_export_parameters_no_context(fix_pg):
    """Test export_parameters on PG without parameter context."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="has no parameter context"):
        ci.export_parameters(process_group_id=pg.id)


def test_export_parameters_simple_json(fix_pg, fix_context):
    """Test export_parameters with simple single context (JSON format)."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="SimpleExportParam",
        value="export_test_value"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Export
    result = ci.export_parameters(process_group_id=pg.id)

    assert result["file_path"] == "stdout"
    assert result["format"] == "json"
    assert "parameters" in result
    assert int(result["parameter_count"]) >= 1

    # Parse and verify
    import json
    params = json.loads(result["parameters"])
    assert "SimpleExportParam" in params
    assert params["SimpleExportParam"] == "export_test_value"


def test_export_parameters_yaml_format(fix_pg, fix_context):
    """Test export_parameters with YAML format."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="YamlExportParam",
        value="yaml_value"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Export
    result = ci.export_parameters(process_group_id=pg.id, mode="yaml")

    assert result["format"] == "yaml"
    assert "parameters" in result

    # Verify it's valid YAML (not JSON)
    output = result["parameters"]
    assert not output.strip().startswith("{")


def test_export_parameters_to_file(fix_pg, fix_context, tmp_path):
    """Test export_parameters writes to file."""
    import nipyapi

    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="FileExportParam",
        value="file_value"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    output_file = tmp_path / "exported_params.json"
    result = ci.export_parameters(
        process_group_id=pg.id,
        file_path=str(output_file)
    )

    assert result["file_path"] == str(output_file)
    assert "parameters" not in result  # Not included when writing to file
    assert output_file.exists()

    # Verify content
    import json
    with open(output_file) as f:
        params = json.load(f)
    assert "FileExportParam" in params


def test_export_parameters_with_hierarchy(fix_inherited_context_hierarchy):
    """Test export_parameters with include_hierarchy flag."""

    fixture = fix_inherited_context_hierarchy
    pg = fixture.pg

    result = ci.export_parameters(
        process_group_id=pg.id,
        include_hierarchy=True
    )

    assert "parameters" in result

    # Parse and verify structure
    import json
    hierarchy = json.loads(result["parameters"])

    # Should have context, context_id, parameters, and inherited
    assert "context" in hierarchy
    assert "parameters" in hierarchy
    assert "inherited" in hierarchy

    # Parent param should be at top level
    assert fixture.parent_param_name in hierarchy["parameters"]

    # Child param should be in inherited
    assert len(hierarchy["inherited"]) == 1
    child_hierarchy = hierarchy["inherited"][0]
    assert fixture.child_param_name in child_hierarchy["parameters"]


def test_export_parameters_flat_with_inherited(fix_inherited_context_hierarchy):
    """Test flat export includes parameters from all contexts in hierarchy."""

    fixture = fix_inherited_context_hierarchy
    pg = fixture.pg

    # Flat export (default)
    result = ci.export_parameters(process_group_id=pg.id)

    import json
    params = json.loads(result["parameters"])

    # Both parent and child params should be in flat export
    assert fixture.parent_param_name in params
    assert fixture.child_param_name in params


# =============================================================================
# Configure Inherited Params with File Tests
# =============================================================================


def test_configure_inherited_params_from_file(fix_pg, fix_context, tmp_path):
    """Test configure_inherited_params reads parameters from file."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="FileImportParam",
        value="initial_value"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Create params file
    params_file = tmp_path / "params.json"
    import json
    with open(params_file, 'w') as f:
        json.dump({"FileImportParam": "updated_value"}, f)

    # Import from file
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters_file=str(params_file),
        dry_run=False
    )

    assert result["parameters_updated"] == "1"

    # Verify value was updated
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "FileImportParam"
    )
    assert test_param.parameter.value == "updated_value"


def test_configure_inherited_params_from_yaml_file(fix_pg, fix_context, tmp_path):
    """Test configure_inherited_params reads parameters from YAML file."""
    import nipyapi

    # Create context with a parameter
    ctx = fix_context.generate()
    param = nipyapi.parameters.prepare_parameter(
        name="YamlFileParam",
        value="before_yaml"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param)

    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Create YAML params file
    params_file = tmp_path / "params.yaml"
    params_file.write_text("YamlFileParam: after_yaml\n")

    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters_file=str(params_file)
    )

    assert result["parameters_updated"] == "1"

    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    test_param = next(
        p for p in updated_ctx.component.parameters
        if p.parameter.name == "YamlFileParam"
    )
    assert test_param.parameter.value == "after_yaml"


def test_configure_inherited_params_both_sources_error(fix_pg, fix_context, tmp_path):
    """Test providing both parameters and parameters_file raises error."""

    ctx = fix_context.generate()
    pg = fix_pg.generate()
    import nipyapi
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    params_file = tmp_path / "params.json"
    params_file.write_text('{"key": "value"}')

    with pytest.raises(ValueError, match="Provide either parameters or parameters_file"):
        ci.configure_inherited_params(
            process_group_id=pg.id,
            parameters='{"other": "value"}',
            parameters_file=str(params_file)
        )


def test_configure_inherited_params_file_not_found():
    """Test parameters_file not found raises error."""
    with pytest.raises(ValueError, match="Parameters file not found"):
        ci.configure_inherited_params(
            process_group_id="test-id",
            parameters_file="/nonexistent/params.json"
        )


# =============================================================================
# Round-trip Tests (Export -> Import)
# =============================================================================


def test_export_import_roundtrip_simple(fix_pg, fix_context, tmp_path):
    """Test exporting parameters and importing them back (simple case)."""
    import nipyapi

    # Create context with parameters
    ctx = fix_context.generate()
    param1 = nipyapi.parameters.prepare_parameter(
        name="RoundTripParam1",
        value="value1"
    )
    param2 = nipyapi.parameters.prepare_parameter(
        name="RoundTripParam2",
        value="value2"
    )
    nipyapi.parameters.upsert_parameter_to_context(ctx, param1)
    ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    nipyapi.parameters.upsert_parameter_to_context(ctx, param2)

    # Create PG and attach context
    pg = fix_pg.generate()
    nipyapi.parameters.assign_context_to_process_group(pg, ctx.id)

    # Export to file
    export_file = tmp_path / "roundtrip_params.json"
    ci.export_parameters(
        process_group_id=pg.id,
        file_path=str(export_file)
    )

    # Modify the parameters
    nipyapi.parameters.update_parameter_in_context(
        ctx.id, "RoundTripParam1", "modified_value"
    )

    # Import from file (should restore original values)
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters_file=str(export_file)
    )

    # Only the modified parameter differs from the export
    assert result["parameters_updated"] == "1"
    assert result["parameters_unchanged"] == "1"

    # Verify values were restored
    updated_ctx = nipyapi.parameters.get_parameter_context(ctx.id, "id")
    for param in updated_ctx.component.parameters:
        if param.parameter.name == "RoundTripParam1":
            assert param.parameter.value == "value1"
        elif param.parameter.name == "RoundTripParam2":
            assert param.parameter.value == "value2"


def test_export_import_roundtrip_with_inheritance(fix_inherited_context_hierarchy, tmp_path):
    """Test exporting and importing with inherited contexts."""
    import nipyapi

    fixture = fix_inherited_context_hierarchy
    pg = fixture.pg

    # Export to file
    export_file = tmp_path / "inherited_params.json"
    ci.export_parameters(
        process_group_id=pg.id,
        file_path=str(export_file)
    )

    # Read and verify export contains both params
    import json
    with open(export_file) as f:
        exported = json.load(f)
    assert fixture.parent_param_name in exported
    assert fixture.child_param_name in exported

    # Modify both params
    nipyapi.parameters.update_parameter_in_context(
        fixture.parent_ctx.id, fixture.parent_param_name, "modified_parent"
    )
    nipyapi.parameters.update_parameter_in_context(
        fixture.child_ctx.id, fixture.child_param_name, "modified_child"
    )

    # Import from file
    result = ci.configure_inherited_params(
        process_group_id=pg.id,
        parameters_file=str(export_file)
    )

    assert result["parameters_updated"] == "2"
    # Should have modified 2 contexts (parent and child)
    assert result["contexts_modified"] == "2"

    # Verify values restored to correct contexts
    parent_ctx = nipyapi.parameters.get_parameter_context(fixture.parent_ctx.id, "id")
    child_ctx = nipyapi.parameters.get_parameter_context(fixture.child_ctx.id, "id")

    parent_param = next(
        p for p in parent_ctx.component.parameters
        if p.parameter.name == fixture.parent_param_name
    )
    assert parent_param.parameter.value == "parent_value"

    child_param = next(
        p for p in child_ctx.component.parameters
        if p.parameter.name == fixture.child_param_name
    )
    assert child_param.parameter.value == "child_value"


# =============================================================================
# Azure DevOps Registry Integration Tests (require ADO_* service principal env)
# =============================================================================


def test_ado_registry_client_type_available():
    """The Azure DevOps registry client type must ship with the running NiFi.

    Proves the nifi-azure NAR is present (needs NiFi connection, not ADO creds).
    """
    import nipyapi

    types = nipyapi.versioning.list_registry_client_types()
    type_names = {t.type for t in types}
    assert nipyapi.versioning.AZURE_DEVOPS_REGISTRY_TYPE in type_names, (
        f"AzureDevOpsFlowRegistryClient not available; present types: {sorted(type_names)}"
    )


def test_ado_ensure_registry_live(fix_ado_reg_client):
    """Live: ensure_azuredevops_registry creates a valid client + controller services."""
    import nipyapi

    client = fix_ado_reg_client.generate()

    # Registry client is the ADO type
    assert client.component.type == (
        "org.apache.nifi.azure.devops.AzureDevOpsFlowRegistryClient"
    )
    props = client.component.properties
    assert props["Authentication Strategy"] == "SERVICE_PRINCIPAL"
    assert props["Organization"] == os.environ["ADO_ORG"]
    assert props["Project"] == os.environ["ADO_PROJECT"]
    assert props["Repository Name"] == os.environ["ADO_REPO"]
    # Both controller services are wired in by id
    assert props["OAuth2 Access Token Provider"]
    assert props["Web Client Service"]

    # The referenced controller services exist and are ENABLED
    cs_api = nipyapi.nifi.ControllerServicesApi()
    oauth_cs = cs_api.get_controller_service(props["OAuth2 Access Token Provider"])
    web_cs = cs_api.get_controller_service(props["Web Client Service"])
    assert oauth_cs.component.state == "ENABLED"
    assert web_cs.component.state == "ENABLED"

    # Prove real auth, not just VALID config ("Valid != access"): listing
    # buckets forces the SP OAuth2 token fetch + a live Azure DevOps API call,
    # so a successful (non-raising) call means the service principal actually
    # authenticated against the repository.
    buckets = nipyapi.versioning.list_git_registry_buckets(client.id)
    assert buckets is not None


def test_ado_ensure_registry_idempotent(fix_ado_reg_client):
    """Live: calling the helper twice with the same name reuses client + services."""
    import nipyapi

    # First call via the fixture (also registers teardown for these artifacts)
    first = fix_ado_reg_client.generate(suffix='_idem')
    first_oauth = first.component.properties["OAuth2 Access Token Provider"]
    first_web = first.component.properties["Web Client Service"]

    # Second call directly with the SAME name must find-or-update, not duplicate
    second = nipyapi.versioning.ensure_azuredevops_registry(
        name=first.component.name,
        organization=os.environ["ADO_ORG"],
        project=os.environ["ADO_PROJECT"],
        repository=os.environ["ADO_REPO"],
        tenant_id=os.environ["ADO_TENANT_ID"],
        client_id=os.environ["ADO_CLIENT_ID"],
        client_secret=os.environ["ADO_CLIENT_SECRET"],
        default_branch=os.environ.get("ADO_BRANCH", "main"),
    )

    assert second.id == first.id
    assert second.component.properties["OAuth2 Access Token Provider"] == first_oauth
    assert second.component.properties["Web Client Service"] == first_web


# =============================================================================
# apply_parameter_provider
# =============================================================================


PROVIDER_ENV_VARS = (
    "NIFI_PARAMETER_PROVIDER",
    "NIFI_PROVIDER_GROUPS",
    "NIFI_PROVIDER_PARAMETERS",
    "NIFI_PROVIDER_SENSITIVITY",
    "NIFI_PROCESS_GROUP_ID",
    "NIFI_PROVIDER_MAPPINGS",
)


def test_apply_parameter_provider_validation():
    """Missing or inconsistent arguments raise before any NiFi call."""
    with patch.dict(os.environ):
        for var in PROVIDER_ENV_VARS:
            os.environ.pop(var, None)
        with pytest.raises(ValueError, match="provider is required"):
            ci.apply_parameter_provider()
        with pytest.raises(ValueError, match="process_group_id and mappings"):
            ci.apply_parameter_provider(provider="p", process_group_id="pg")
        with pytest.raises(ValueError, match="process_group_id and mappings"):
            ci.apply_parameter_provider(provider="p", mappings='{"a": "b"}')
        with pytest.raises(ValueError, match="Invalid JSON in mappings"):
            ci.apply_parameter_provider(provider="p", process_group_id="pg", mappings="{")
        with pytest.raises(ValueError, match="exactly one group"):
            ci.apply_parameter_provider(
                provider="p", group_names='["a", "b"]', process_group_id="pg",
                mappings='{"x": "y"}')
        with pytest.raises(ValueError, match="exactly one group"):
            ci.apply_parameter_provider(provider="p", process_group_id="pg", mappings='{"x": "y"}')
        with pytest.raises(ValueError, match="process_group_id and mappings"):
            ci.apply_parameter_provider(provider="p", process_group_id="pg", mappings="{}")
        with pytest.raises(ValueError, match="mappings must be a JSON object"):
            ci.apply_parameter_provider(provider="p", process_group_id="pg", mappings='["a"]')
        with pytest.raises(ValueError, match="parameter_names must be a JSON list"):
            ci.apply_parameter_provider(provider="p", parameter_names='"a"')
        with pytest.raises(ValueError, match="Invalid JSON in group_names"):
            ci.apply_parameter_provider(provider="p", group_names="a,b")
        os.environ["NIFI_PARAMETER_PROVIDER"] = ""
        with pytest.raises(ValueError, match="provider is required"):
            ci.apply_parameter_provider()


def test_apply_parameter_provider_unknown_group(fix_param_provider):
    """An unknown group is reported as unknown, and nothing is applied."""
    provider = fix_param_provider.generate(suffix="_ci_unknown")
    with pytest.raises(ValueError, match=r"Unknown parameter groups: \['missing'\]"):
        ci.apply_parameter_provider(
            provider=provider.id, group_names='["missing"]', process_group_id="pg",
            mappings='{"x": "HOME"}')


def test_apply_parameter_provider_apply_only(fix_param_provider):
    """Applies the provider from environment settings and reports names, never values."""
    import nipyapi

    provider = fix_param_provider.generate(
        suffix="_ci", properties={"include-environment-variables": "HOME,PATH"})
    group = provider.component.properties["parameter-group-name"]
    env = {"NIFI_PARAMETER_PROVIDER": provider.id, "NIFI_PROVIDER_PARAMETERS": '["HOME"]'}
    with patch.dict(os.environ, env):
        result = ci.apply_parameter_provider()
    assert result == {"provider": provider.component.name, "groups_applied": group,
                      "parameters_applied": "HOME"}
    context = nipyapi.parameters.get_parameter_context(group, greedy=False)
    assert [item.parameter.name for item in context.component.parameters] == ["HOME"]


def test_apply_parameter_provider_connect(fix_param_provider, fix_pg, fix_context):
    """Applies, then inherits the applied context into the group's context with aliases."""
    import nipyapi

    params = nipyapi.parameters
    provider = fix_param_provider.generate(suffix="_ci_connect")
    group = provider.component.properties["parameter-group-name"]
    local = fix_context.generate(name=group + "_local")
    pg = fix_pg.generate(suffix="_ci_connect")
    params.assign_context_to_process_group(pg, local.id)
    result = ci.apply_parameter_provider(
        provider=provider.component.name, group_names=f'["{group}"]',
        process_group_id=pg.id, mappings='{"home_alias": "HOME"}')
    assert result["groups_applied"] == group
    assert result["process_group_id"] == pg.id
    assert result["parameter_context"] == local.component.name
    assert result["aliases"] == "home_alias"
    live = params.get_parameter_context(local.id, identifier_type="id")
    assert [ref.component.name for ref in live.component.inherited_parameter_contexts] == [group]
    alias = next(item.parameter for item in live.component.parameters
                 if item.parameter.name == "home_alias")
    assert alias.sensitive is True


def test_start_flow_ignores_ancestor_services(fix_nested_services, monkeypatch):
    """Starting a flow waits on its own services, not a disabled ancestor's."""
    import nipyapi
    inner, ancestor_cs, own_cs = fix_nested_services.generate(ancestor_enabled=False)
    nipyapi.canvas.schedule_controller(own_cs, False, refresh=True)
    monkeypatch.setattr(nipyapi.config, 'long_max_wait', 5)

    assert ci.start_flow(process_group_id=inner.id)["started"] == "true"
    assert nipyapi.canvas.get_controller(own_cs.id, 'id').component.state == 'ENABLED'
    assert nipyapi.canvas.get_controller(ancestor_cs.id, 'id').component.state == 'DISABLED'
    nipyapi.canvas.schedule_process_group(inner.id, False)


def test_stop_flow_disable_ignores_ancestor_services(fix_nested_services, monkeypatch):
    """Stopping a flow with disable waits on its own services, not an enabled ancestor's."""
    import nipyapi
    inner, ancestor_cs, own_cs = fix_nested_services.generate(ancestor_enabled=True)
    monkeypatch.setattr(nipyapi.config, 'long_max_wait', 5)
    try:
        result = ci.stop_flow(process_group_id=inner.id, disable_controllers=True)
        assert result["stopped"] == "true"
        assert nipyapi.canvas.get_controller(own_cs.id, 'id').component.state == 'DISABLED'
        assert nipyapi.canvas.get_controller(ancestor_cs.id, 'id').component.state == 'ENABLED'
    finally:
        nipyapi.canvas.schedule_controller(ancestor_cs, False, refresh=True)


def test_cleanup_ignores_ancestor_services(fix_nested_services, monkeypatch, caplog):
    """Cleanup disables and deletes the flow without waiting on an enabled ancestor service."""
    import nipyapi
    inner, ancestor_cs, _own_cs = fix_nested_services.generate(ancestor_enabled=True)
    monkeypatch.setattr(nipyapi.config, 'long_max_wait', 5)
    try:
        with caplog.at_level('WARNING', logger='nipyapi.ci.cleanup'):
            assert ci.cleanup(process_group_id=inner.id)["deleted"] == "true"
        assert "Could not disable all controllers" not in caplog.text
        assert nipyapi.canvas.get_controller(ancestor_cs.id, 'id').component.state == 'ENABLED'
    finally:
        nipyapi.canvas.schedule_controller(ancestor_cs, False, refresh=True)


def test_get_status_counts_own_services_only(fix_nested_services):
    """A flow's status counts its own and descendant services, not an ancestor's."""
    inner, _ancestor_cs, _own_cs = fix_nested_services.generate(ancestor_enabled=False)

    result = ci.get_status(process_group_id=inner.id)

    assert result["total_controllers"] == "1"
    assert result["enabled_controllers"] == "1"


def test_get_status_components_off_by_default(fix_pg):
    """get_status reports counts only unless components are asked for."""
    result = ci.get_status(process_group_id=fix_pg.generate().id)

    assert "processors" not in result
    assert "controllers" not in result


def test_get_status_include_components(fix_pg, fix_proc, fix_cont):
    """With include_components, each processor and service is listed with its status."""
    import nipyapi
    pg = fix_pg.generate()
    proc = fix_proc.generate(parent_pg=pg)
    cont = fix_cont(parent_pg=pg)

    result = ci.get_status(process_group_id=pg.id, include_components="true")

    [p] = result["processors"]
    assert p["id"] == proc.id
    assert p["name"] == proc.component.name
    assert p["type"] == proc.component.type
    assert p["status"] == nipyapi.canvas.get_processor(proc.id, 'id').status.run_status
    assert p["validation_status"] == proc.component.validation_status
    assert isinstance(p["validation_errors"], list)
    [c] = result["controllers"]
    assert c["id"] == cont.id
    assert c["status"] == "DISABLED"
    assert len(result["processors"]) == int(result["total_processors"])
    assert len(result["controllers"]) == int(result["total_controllers"])
