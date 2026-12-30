"""Tests for `nipyapi` versioning package - NiFi-only tests.

These tests work with NiFi alone and do not require a NiFi Registry service.
They cover registry client management (NiFi API), Git-based registry clients
(GitHub, GitLab), and process group export/import functionality.

Registry-specific tests are in test_versioning_registry.py.
"""

import pytest
from tests import conftest
import nipyapi
from nipyapi import nifi, versioning, canvas


def test_list_registry_clients():
    r = versioning.list_registry_clients()
    assert isinstance(r, nifi.FlowRegistryClientsEntity)


def test_get_registry_client():
    # This test requires at least one registry client to exist
    # Create a temporary one for testing
    client_name = conftest.test_registry_client_name + '_get_test'

    # Clean up any existing
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client (doesn't require Registry service)
    created = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test client for get test',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    # Test get by name
    r1 = versioning.get_registry_client(client_name)
    assert isinstance(r1, nifi.FlowRegistryClientEntity)
    assert r1.component.name == client_name

    # Test get by id
    r2 = versioning.get_registry_client(r1.id, 'id')
    assert r2.id == r1.id

    # Test invalid identifier type
    with pytest.raises(ValueError):
        _ = versioning.get_registry_client('', 'NotIDorName')

    # Clean up
    versioning.delete_registry_client(created)


def test_get_registry_client_greedy():
    """Test get_registry_client with greedy parameter."""
    # Create two clients with similar names
    base_name = conftest.test_registry_client_name + '_greedy'
    client1_name = base_name + '_one'
    client2_name = base_name + '_two'

    # Clean up any existing
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if base_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create two GitHub clients
    client1 = versioning.create_registry_client(
        name=client1_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Greedy test client 1',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo-1',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )
    client2 = versioning.create_registry_client(
        name=client2_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Greedy test client 2',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo-2',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Greedy search (default) should return list for partial match
        result = versioning.get_registry_client(base_name, greedy=True)
        assert isinstance(result, list), "Greedy search should return list for partial match"
        assert len(result) == 2, f"Expected 2 matches, got {len(result)}"

        # Non-greedy search should return None for partial match
        result = versioning.get_registry_client(base_name, greedy=False)
        assert result is None, "Non-greedy search should return None for partial match"

        # Non-greedy exact match should work
        result = versioning.get_registry_client(client1_name, greedy=False)
        assert isinstance(result, nifi.FlowRegistryClientEntity)
        assert result.component.name == client1_name

        # Greedy exact match should also work (returns single object)
        result = versioning.get_registry_client(client1_name, greedy=True)
        assert isinstance(result, nifi.FlowRegistryClientEntity)
        assert result.component.name == client1_name

    finally:
        # Clean up
        versioning.delete_registry_client(client1)
        versioning.delete_registry_client(client2)


def test_update_flow_ver():
    # This function is tested in test_complex_template_versioning
    pass


def test_list_flow_versions():
    # TODO: Implement test
    pass


def test_create_registry_client_with_properties():
    """Test create_registry_client with properties parameter for Git-based registries."""
    client_name = conftest.test_registry_client_name + '_github_properties'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create GitHub client with properties in one call
    result = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test GitHub client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    assert isinstance(result, nifi.FlowRegistryClientEntity)
    assert result.component.name == client_name
    assert result.component.type == 'org.apache.nifi.github.GitHubFlowRegistryClient'
    assert result.component.properties['Repository Owner'] == 'test-owner'
    assert result.component.properties['Repository Name'] == 'test-repo'
    assert result.component.properties['Default Branch'] == 'main'

    # Clean up
    versioning.delete_registry_client(result)


def test_update_registry_client():
    """Test update_registry_client updates properties on existing client."""
    client_name = conftest.test_registry_client_name + '_update_test'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create initial client
    initial = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Initial description',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    assert initial.component.properties['Default Branch'] == 'main'

    # Update the branch property
    updated = versioning.update_registry_client(
        initial,
        properties={'Default Branch': 'feature-branch'}
    )

    assert isinstance(updated, nifi.FlowRegistryClientEntity)
    assert updated.component.properties['Default Branch'] == 'feature-branch'
    # Other properties should be preserved
    assert updated.component.properties['Repository Owner'] == 'test-owner'
    assert updated.component.properties['Repository Name'] == 'test-repo'

    # Clean up
    versioning.delete_registry_client(updated)


def test_ensure_registry_client_updates_existing():
    """Test ensure_registry_client updates existing client when properties provided."""
    client_name = conftest.test_registry_client_name + '_ensure_update'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create initial client via ensure
    initial = versioning.ensure_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    assert initial.component.properties['Default Branch'] == 'main'

    # Call ensure again with different properties - should update
    updated = versioning.ensure_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        properties={
            'Default Branch': 'develop'
        }
    )

    assert updated.component.properties['Default Branch'] == 'develop'
    # Client ID should be the same (updated, not recreated)
    assert updated.id == initial.id

    # The same properties again write nothing
    again = versioning.ensure_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        properties={'Default Branch': 'develop'}
    )
    assert again.revision.version == updated.revision.version

    # Clean up
    versioning.delete_registry_client(updated)


def test_export_process_group_definition(fix_pg, fix_proc):
    """Test export_process_group_definition function"""
    # Create a process group with a processor inside it
    pg = fix_pg.generate()
    proc = fix_proc.generate(parent_pg=pg)

    # Test export to string (JSON)
    json_export = versioning.export_process_group_definition(pg, mode='json')
    assert isinstance(json_export, str)
    assert len(json_export) > 0
    assert '"flowContents"' in json_export

    # Verify it contains the processor
    assert proc.component.name in json_export

    # Test export to string (YAML)
    yaml_export = versioning.export_process_group_definition(pg, mode='yaml')
    assert isinstance(yaml_export, str)
    assert len(yaml_export) > 0
    # YAML should have different format
    assert yaml_export != json_export

    # Test invalid mode
    with pytest.raises(AssertionError):
        versioning.export_process_group_definition(pg, mode='xml')

    # Test invalid process_group type
    with pytest.raises(AssertionError):
        versioning.export_process_group_definition("not a pg", mode='json')


def test_import_process_group_definition(fix_pg, fix_proc):
    """Test import_process_group_definition function"""
    # Create a process group with a processor inside it
    pg = fix_pg.generate()
    proc = fix_proc.generate(parent_pg=pg)

    # Export it first
    flow_json = versioning.export_process_group_definition(pg, mode='json')
    assert len(flow_json) > 0

    # Import to a new location
    root_pg = canvas.get_process_group(canvas.get_root_pg_id(), 'id')
    imported_pg = versioning.import_process_group_definition(
        parent_pg=root_pg,
        flow_definition=flow_json,
        position=(1000, 1000)
    )

    # Verify the import
    assert isinstance(imported_pg, nifi.ProcessGroupEntity)
    assert imported_pg.component.position.x == 1000.0
    assert imported_pg.component.position.y == 1000.0

    # Verify it contains processors
    processors = [p for p in canvas.list_all_processors()
                  if p.component.parent_group_id == imported_pg.id]
    assert len(processors) > 0

    # Cleanup
    canvas.schedule_process_group(imported_pg.id, scheduled=False)
    canvas.delete_process_group(imported_pg, force=True)


# =============================================================================
# Git-based Registry Functions Tests
# =============================================================================


def test_list_git_registry_buckets():
    """Test list_git_registry_buckets returns expected structure."""
    client_name = conftest.test_registry_client_name + '_git_buckets'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client (with NONE auth for structure testing)
    client = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test Git registry client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Test the function call works (may fail to connect, but API call should work)
        try:
            result = versioning.list_git_registry_buckets(client.id)
            # If we get here, check the structure
            assert hasattr(result, 'buckets')
        except ValueError as e:
            # Expected to fail with NONE auth or service unavailable - that's OK for structure test
            err = str(e).lower()
            assert 'unauthorized' in err or 'bad credentials' in err \
                or 'not found' in err or 'service unavailable' in err
    finally:
        versioning.delete_registry_client(client)


def test_ensure_registry_client_exact_name_git(fix_reg_client):
    """A Git client whose name only starts with the requested name is not updated."""
    longer = fix_reg_client.generate('_prod_old')
    r = versioning.ensure_registry_client(
        name=conftest.test_registry_client_name + '_prod',
        reg_type=conftest.test_github_registry_client_type,
        properties=dict(conftest.test_github_registry_client_properties),
    )
    assert r.id != longer.id


def test_ensure_registry_client_exact_name_registry(fix_reg_client):
    """A NiFi Registry client whose name only starts with the requested name is not recreated."""
    longer = fix_reg_client.generate('_reg_old', reg_type=None, uri=conftest.test_registry_client_uri)
    versioning.ensure_registry_client(
        name=conftest.test_registry_client_name + '_reg', uri=conftest.test_another_registry_client_uri)
    assert versioning.get_registry_client(longer.id, identifier_type='id').id == longer.id


def test_ensure_registry_client_type_mismatch(fix_reg_client):
    """An existing client of another type raises and is not deleted."""
    existing = fix_reg_client.generate('_typed')
    with pytest.raises(ValueError, match='has type'):
        versioning.ensure_registry_client(
            name=existing.component.name, uri=conftest.test_registry_client_uri)
    assert versioning.get_registry_client(existing.id, identifier_type='id').id == existing.id


def test_list_git_registry_flows():
    """Test list_git_registry_flows returns expected structure."""
    client_name = conftest.test_registry_client_name + '_git_flows'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client
    client = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test Git registry client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Test the function call works
        try:
            result = versioning.list_git_registry_flows(client.id, 'test-bucket')
            assert hasattr(result, 'versioned_flows')
        except ValueError as e:
            # Expected to fail with NONE auth or service unavailable
            err = str(e).lower()
            assert 'unauthorized' in err or 'bad credentials' in err \
                or 'not found' in err or 'service unavailable' in err
    finally:
        versioning.delete_registry_client(client)


def test_get_git_registry_bucket_not_found():
    """Test get_git_registry_bucket returns None when bucket not found."""
    client_name = conftest.test_registry_client_name + '_git_get_bucket'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client
    client = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test Git registry client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Test the function - may fail to connect with NONE auth
        result = versioning.get_git_registry_bucket(
            client.id, 'nonexistent-bucket', greedy=False
        )
        assert result is None
    except ValueError:
        # Expected to fail with NONE auth
        pass
    finally:
        versioning.delete_registry_client(client)


def test_get_git_registry_flow_not_found():
    """Test get_git_registry_flow returns None when flow not found."""
    client_name = conftest.test_registry_client_name + '_git_get_flow'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client
    client = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test Git registry client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Test the function with greedy=False for exact match
        try:
            result = versioning.get_git_registry_flow(
                client.id, 'test-bucket', 'nonexistent-flow', greedy=False
            )
            assert result is None
        except ValueError:
            # Expected to fail with NONE auth
            pass
    finally:
        versioning.delete_registry_client(client)


def test_list_git_registry_flow_versions():
    """Test list_git_registry_flow_versions calls list_flow_versions correctly."""
    client_name = conftest.test_registry_client_name + '_git_versions'

    # Clean up any existing client
    existing_clients = versioning.list_registry_clients().registries
    for client in existing_clients:
        if client_name in client.component.name:
            versioning.delete_registry_client(client)

    # Create a GitHub client
    client = versioning.create_registry_client(
        name=client_name,
        reg_type='org.apache.nifi.github.GitHubFlowRegistryClient',
        description='Test Git registry client',
        properties={
            'GitHub API URL': 'https://api.github.com/',
            'Repository Owner': 'test-owner',
            'Repository Name': 'test-repo',
            'Authentication Type': 'NONE',
            'Default Branch': 'main'
        }
    )

    try:
        # Test the function
        try:
            result = versioning.list_git_registry_flow_versions(
                client.id, 'test-bucket', 'test-flow'
            )
            assert hasattr(result, 'versioned_flow_snapshot_metadata_set')
        except ValueError:
            # Expected to fail with NONE auth
            pass
    finally:
        versioning.delete_registry_client(client)


# =============================================================================
# update_git_flow_ver Tests
# =============================================================================
# These tests require a GitHub PAT via GH_REGISTRY_TOKEN environment variable.
# They use fixtures from conftest.py: fix_git_reg_client, fix_deployed_git_flow
# Test fixtures are in the nipyapi-actions repository (tests/flows/nipyapi_test_cicd_demo).


def test_update_git_flow_ver_specific_version(fix_deployed_git_flow):
    """Test changing to a specific version by SHA."""
    vci = versioning.get_version_info(fix_deployed_git_flow.pg)
    initial_version = vci.version_control_information.version

    # Switch to the other version
    v1_version = conftest.get_git_registry_version_v1()
    target = v1_version \
        if initial_version == fix_deployed_git_flow.latest_version \
        else fix_deployed_git_flow.latest_version

    result = versioning.update_git_flow_ver(fix_deployed_git_flow.pg, target)

    assert result is not None
    new_vci = versioning.get_version_info(fix_deployed_git_flow.pg)
    assert new_vci.version_control_information.version == target


def test_update_git_flow_ver_to_latest(fix_deployed_git_flow):
    """Test changing to latest version (None target)."""
    # Ensure flow is in a clean state first
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    vci = versioning.get_version_info(pg)
    state = vci.version_control_information.state

    # If there are local modifications, revert first
    if 'LOCALLY_MODIFIED' in state:
        versioning.revert_flow_ver(pg, wait=True)
        pg = canvas.get_process_group(pg.id, 'id')

    # First ensure we're not at latest by switching to v1
    v1_version = conftest.get_git_registry_version_v1()
    versioning.update_git_flow_ver(pg, v1_version)
    pg = canvas.get_process_group(pg.id, 'id')

    # Verify we're now at v1
    vci_at_v1 = versioning.get_version_info(pg)
    assert vci_at_v1.version_control_information.version == v1_version

    # Now change to latest (None = latest)
    result = versioning.update_git_flow_ver(pg, None)

    # Verify we're at latest version (from fixture's runtime lookup)
    new_vci = versioning.get_version_info(pg)
    assert new_vci.version_control_information.version == fix_deployed_git_flow.latest_version
    assert new_vci.version_control_information.state == 'UP_TO_DATE'


def test_update_git_flow_ver_same_version_noop(fix_deployed_git_flow):
    """Test that changing to current version is a no-op."""
    vci = versioning.get_version_info(fix_deployed_git_flow.pg)
    current_version = vci.version_control_information.version

    result = versioning.update_git_flow_ver(fix_deployed_git_flow.pg, current_version)

    # Should return VCI (not update request) indicating no-op
    assert isinstance(result, nifi.VersionControlInformationEntity)


def test_update_git_flow_ver_invalid_version(fix_deployed_git_flow):
    """Test that invalid version raises ValueError."""
    with pytest.raises(ValueError) as exc_info:
        versioning.update_git_flow_ver(
            fix_deployed_git_flow.pg, 'invalid-sha-not-exists'
        )

    assert 'not found' in str(exc_info.value).lower()
    assert 'Available versions' in str(exc_info.value)


def test_update_git_flow_ver_unversioned_pg(fix_pg):
    """Test that unversioned process group raises ValueError."""
    test_pg = fix_pg.generate(suffix='_git_unversioned')

    with pytest.raises(ValueError) as exc_info:
        versioning.update_git_flow_ver(test_pg)

    assert 'not under version control' in str(exc_info.value).lower()


def test_update_git_flow_ver_revert_local_changes(fix_deployed_git_flow):
    """revert_local_changes reverts only when the version changes; a current flow keeps its changes."""
    pg = fix_deployed_git_flow.pg
    proc_type = canvas.get_processor_type('GenerateFlowFile')
    canvas.create_processor(
        parent_pg=pg, processor=proc_type, location=(100, 100), name=conftest.test_basename + '_local_mod'
    )
    vci = versioning.get_version_info(pg).version_control_information
    assert 'LOCALLY_MODIFIED' in vci.state

    # Already at the target: no revert, the local change stays
    versioning.update_git_flow_ver(pg, vci.version, revert_local_changes=True)
    assert 'LOCALLY_MODIFIED' in versioning.get_version_info(pg).version_control_information.state

    # A different target: reverted, then changed
    v1_version = conftest.get_git_registry_version_v1()
    target = v1_version if vci.version == fix_deployed_git_flow.latest_version \
        else fix_deployed_git_flow.latest_version
    versioning.update_git_flow_ver(pg, target, revert_local_changes=True)
    after = versioning.get_version_info(pg).version_control_information
    assert after.version == target
    assert 'LOCALLY_MODIFIED' not in after.state


def test_update_git_flow_ver_locally_modified_requires_revert(fix_deployed_git_flow):
    """Test that version change requires revert when PG has local modifications.

    NiFi enforces that local changes must be reverted before switching versions.
    This test verifies that behavior and shows the proper workflow.
    """
    # Add a processor to create local modifications
    proc_type = canvas.get_processor_type('GenerateFlowFile')
    canvas.create_processor(
        parent_pg=fix_deployed_git_flow.pg,
        processor=proc_type,
        location=(100, 100),
        name=conftest.test_basename + '_local_mod'
    )

    # Verify state is LOCALLY_MODIFIED (or LOCALLY_MODIFIED_AND_STALE if also stale)
    vci = versioning.get_version_info(fix_deployed_git_flow.pg)
    assert 'LOCALLY_MODIFIED' in vci.version_control_information.state

    # Determine target version
    current_version = vci.version_control_information.version
    v1_version = conftest.get_git_registry_version_v1()
    target = v1_version \
        if current_version == fix_deployed_git_flow.latest_version \
        else fix_deployed_git_flow.latest_version

    # Attempt to change version - should fail due to local modifications
    with pytest.raises(ValueError) as exc_info:
        versioning.update_git_flow_ver(fix_deployed_git_flow.pg, target)

    assert 'modified' in str(exc_info.value).lower()
    assert 'revert' in str(exc_info.value).lower()

    # Now revert and try again - should work
    # Use wait=True to ensure revert completes before proceeding
    revert_result = versioning.revert_flow_ver(fix_deployed_git_flow.pg, wait=True)
    assert isinstance(revert_result, nifi.VersionControlInformationEntity)
    # After revert, state is UP_TO_DATE or STALE (depending on version vs latest)
    assert revert_result.version_control_information.state in ('UP_TO_DATE', 'STALE')

    # Get fresh PG reference after revert completes
    refreshed_pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')

    # Version change should now work
    result = versioning.update_git_flow_ver(refreshed_pg, target)

    # Verify version changed (state will be STALE if switched to older version,
    # or UP_TO_DATE if switched to latest - both are valid post-update states)
    final_pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    new_vci = versioning.get_version_info(final_pg)
    assert new_vci.version_control_information.version == target
    assert new_vci.version_control_information.state in ('UP_TO_DATE', 'STALE')


# =============================================================================
# revert_flow_ver Tests (with wait parameter)
# =============================================================================


def test_revert_flow_ver_wait_true(fix_deployed_git_flow):
    """Test revert_flow_ver with wait=True returns final state."""
    # Make a local modification
    proc_type = canvas.get_processor_type('GenerateFlowFile')
    canvas.create_processor(
        parent_pg=fix_deployed_git_flow.pg,
        processor=proc_type,
        location=(150, 150),
        name=conftest.test_basename + '_revert_test'
    )

    # Verify state is LOCALLY_MODIFIED (or LOCALLY_MODIFIED_AND_STALE if also stale)
    vci = versioning.get_version_info(fix_deployed_git_flow.pg)
    assert 'LOCALLY_MODIFIED' in vci.version_control_information.state

    # Revert with wait=True
    result = versioning.revert_flow_ver(fix_deployed_git_flow.pg, wait=True)

    # Should return VCI with local modifications cleared
    # State will be UP_TO_DATE if at latest version, or STALE if newer version exists
    assert isinstance(result, nifi.VersionControlInformationEntity)
    assert result.version_control_information.state in ('UP_TO_DATE', 'STALE')


def test_revert_flow_ver_wait_false(fix_deployed_git_flow):
    """Test revert_flow_ver with wait=False returns request entity immediately."""
    # Make a local modification
    proc_type = canvas.get_processor_type('GenerateFlowFile')
    canvas.create_processor(
        parent_pg=fix_deployed_git_flow.pg,
        processor=proc_type,
        location=(150, 150),
        name=conftest.test_basename + '_revert_nowait'
    )

    # Revert with wait=False (default)
    result = versioning.revert_flow_ver(fix_deployed_git_flow.pg, wait=False)

    # Should return the request entity (async)
    assert isinstance(result, nifi.VersionedFlowUpdateRequestEntity)
    assert result.request is not None

    # Wait for async revert to complete before test ends to avoid
    # race conditions with fixture cleanup and subsequent tests
    def _revert_complete():
        vci = versioning.get_version_info(fix_deployed_git_flow.pg)
        return vci.version_control_information.state != 'LOCALLY_MODIFIED'

    nipyapi.utils.wait_to_complete(_revert_complete)


def test_revert_flow_ver_wait_true_then_update_on_unmodified_flow(fix_deployed_git_flow):
    """A version change straight after waiting for a no-op revert uses a current revision."""
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    vci = versioning.get_version_info(pg)
    assert 'LOCALLY_MODIFIED' not in vci.version_control_information.state
    current_version = vci.version_control_information.version
    v1_version = conftest.get_git_registry_version_v1()
    target = v1_version \
        if current_version == fix_deployed_git_flow.latest_version \
        else fix_deployed_git_flow.latest_version

    versioning.revert_flow_ver(pg, wait=True)
    result = versioning.update_git_flow_ver(pg.id, target, identifier_type='id')

    assert result.request.complete


def test_revert_flow_ver_already_up_to_date(fix_deployed_git_flow):
    """Test revert on flow that's already clean (no local modifications)."""
    # Get fresh PG to avoid revision conflicts
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    vci = versioning.get_version_info(pg)
    state = vci.version_control_information.state

    # If there are local modifications, revert first to get to clean state
    if 'LOCALLY_MODIFIED' in state:
        versioning.revert_flow_ver(pg, wait=True)
        # Get fresh PG after revert
        pg = canvas.get_process_group(pg.id, 'id')
        vci = versioning.get_version_info(pg)

    # Verify we're in a clean state (UP_TO_DATE or STALE, but not locally modified)
    assert 'LOCALLY_MODIFIED' not in vci.version_control_information.state

    # Get fresh PG reference before calling revert
    pg = canvas.get_process_group(pg.id, 'id')

    # Revert should still work (effectively a no-op on clean flow)
    result = versioning.revert_flow_ver(pg, wait=True)

    # Should return VCI still in a clean state
    assert isinstance(result, nifi.VersionControlInformationEntity)
    assert 'LOCALLY_MODIFIED' not in result.version_control_information.state


# =============================================================================
# save_git_flow_ver Tests (Git-specific version control helper)
# =============================================================================


def test_save_git_flow_ver_missing_registry(fix_pg):
    """Test save_git_flow_ver requires registry_client for initial commit."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="registry_client is required"):
        versioning.save_git_flow_ver(pg)


def test_save_git_flow_ver_missing_bucket(fix_pg):
    """Test save_git_flow_ver requires bucket for initial commit."""
    pg = fix_pg.generate()

    # Use a fake registry client name - the bucket check comes before validation
    with pytest.raises(ValueError, match="bucket is required"):
        versioning.save_git_flow_ver(pg, registry_client="fake-client")


def test_save_git_flow_ver_subsequent_no_changes(fix_deployed_git_flow):
    """Test save_git_flow_ver on UP_TO_DATE flow returns current VCI."""
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    vci = versioning.get_version_info(pg)

    # Clean up any modifications first
    if 'LOCALLY_MODIFIED' in vci.version_control_information.state:
        versioning.revert_flow_ver(pg, wait=True)
        pg = canvas.get_process_group(pg.id, 'id')

    result = versioning.save_git_flow_ver(pg)

    # Should return VCI (not error) since no changes to commit
    assert isinstance(result, nifi.VersionControlInformationEntity)


def test_save_git_flow_ver_accepts_string_pg_id(fix_deployed_git_flow):
    """Test save_git_flow_ver accepts process group ID as string."""
    pg_id = fix_deployed_git_flow.pg.id

    # This should not raise - it should accept string and look up PG
    result = versioning.save_git_flow_ver(pg_id)

    assert isinstance(result, nifi.VersionControlInformationEntity)


# =============================================================================
# get_local_modifications Tests
# =============================================================================


def test_get_local_modifications_not_versioned(fix_pg):
    """Test get_local_modifications raises error for non-versioned PG."""
    pg = fix_pg.generate()

    with pytest.raises(ValueError, match="not under version control"):
        versioning.get_local_modifications(pg)


def test_get_local_modifications_accepts_string_id(fix_deployed_git_flow):
    """Test get_local_modifications accepts process group ID as string."""
    pg_id = fix_deployed_git_flow.pg.id

    # This should not raise - it should accept string and look up PG
    result = versioning.get_local_modifications(pg_id)

    assert hasattr(result, 'component_differences')


def test_get_local_modifications_clean_flow(fix_deployed_git_flow):
    """Test get_local_modifications on clean flow returns empty list."""
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')
    vci = versioning.get_version_info(pg)

    # Clean up any modifications first
    if 'LOCALLY_MODIFIED' in vci.version_control_information.state:
        versioning.revert_flow_ver(pg, wait=True)
        pg = canvas.get_process_group(pg.id, 'id')

    result = versioning.get_local_modifications(pg)

    assert hasattr(result, 'component_differences')
    # Clean flow should have no differences
    assert len(result.component_differences) == 0


def test_get_local_modifications_with_changes(fix_deployed_git_flow):
    """Test get_local_modifications detects local changes."""
    pg = canvas.get_process_group(fix_deployed_git_flow.pg.id, 'id')

    # Make a local modification - update a processor's scheduling
    processors = canvas.list_all_processors(pg.id)
    if not processors:
        pytest.skip("No processors in test flow")

    proc = processors[0]

    # Modify the processor
    canvas.update_processor(
        proc,
        nifi.ProcessorConfigDTO(
            scheduling_period="888 sec"
        )
    )

    try:
        result = versioning.get_local_modifications(pg)

        assert hasattr(result, 'component_differences')
        assert len(result.component_differences) >= 1

        # Check the structure of the differences
        diff = result.component_differences[0]
        assert hasattr(diff, 'component_id')
        assert hasattr(diff, 'component_name')
        assert hasattr(diff, 'component_type')
        assert hasattr(diff, 'differences')
    finally:
        # Revert the modification
        versioning.revert_flow_ver(pg, wait=True)


# ============================================================================
# Parameter Context Handling Strategy Tests
# ============================================================================
# These tests use the nipyapi_test_param_inheritance flow from nipyapi-actions.
# They test the parameter_context_handling option for Git-based registries.


def test_deploy_git_flow_parameter_context_keep_existing(fix_deployed_git_flow_shared):
    """Test deploying flow with KEEP_EXISTING reuses existing parameter contexts."""
    client = fix_deployed_git_flow_shared.client
    root_id = canvas.get_root_pg_id()

    # First deployment - creates the parameter contexts
    pg1 = versioning.deploy_git_registry_flow(
        registry_client_id=client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_param_inheritance',
        parent_id=root_id,
        location=(100, 100),
    )
    assert pg1 is not None
    assert pg1.component.name == 'nipyapi_test_param_inheritance'

    # Get the parameter context IDs from first deployment
    ctx1 = pg1.component.parameter_context
    assert ctx1 is not None
    parent_ctx_id_1 = ctx1.id

    # Delete the process group but leave the parameter contexts
    canvas.delete_process_group(pg1, force=True)

    # Second deployment with KEEP_EXISTING - should reuse existing contexts
    pg2 = versioning.deploy_git_registry_flow(
        registry_client_id=client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_param_inheritance',
        parent_id=root_id,
        location=(200, 100),
        parameter_context_handling='KEEP_EXISTING',
    )
    assert pg2 is not None

    # The parameter context should be the same (reused)
    ctx2 = pg2.component.parameter_context
    assert ctx2 is not None
    parent_ctx_id_2 = ctx2.id
    assert parent_ctx_id_2 == parent_ctx_id_1, "KEEP_EXISTING should reuse the same context"

    # Verify context names are unchanged (no numbered suffix)
    assert ctx2.component.name == 'nipyapi_test_param_parent'

    # Cleanup: delete pg2 and contexts
    canvas.delete_process_group(pg2, force=True)
    _cleanup_param_inheritance_contexts()


def _cleanup_param_inheritance_contexts():
    """Clean up parameter contexts created by param inheritance tests.

    Deletes in multiple passes to handle inheritance order.
    """
    # Multiple passes to handle parent->child dependencies
    for _ in range(3):
        for ctx in nipyapi.parameters.list_all_parameter_contexts():
            if 'nipyapi_test_param' in ctx.component.name:
                try:
                    nipyapi.parameters.delete_parameter_context(ctx)
                except Exception:
                    pass  # May fail due to inheritance order, retry next pass


def test_deploy_git_flow_parameter_context_replace(fix_deployed_git_flow_shared):
    """Test deploying flow with REPLACE creates new numbered parameter contexts."""
    client = fix_deployed_git_flow_shared.client
    root_id = canvas.get_root_pg_id()

    # First deployment - creates the parameter contexts
    pg1 = versioning.deploy_git_registry_flow(
        registry_client_id=client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_param_inheritance',
        parent_id=root_id,
        location=(100, 200),
    )
    assert pg1 is not None

    # Get the parameter context from first deployment
    ctx1 = pg1.component.parameter_context
    assert ctx1 is not None
    parent_ctx_name_1 = ctx1.component.name
    parent_ctx_id_1 = ctx1.id

    # Don't delete the PG - deploy a second copy with REPLACE
    pg2 = versioning.deploy_git_registry_flow(
        registry_client_id=client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_param_inheritance',
        parent_id=root_id,
        location=(200, 200),
        parameter_context_handling='REPLACE',
    )
    assert pg2 is not None

    # The parameter context should be NEW (not reused)
    ctx2 = pg2.component.parameter_context
    assert ctx2 is not None
    parent_ctx_id_2 = ctx2.id
    assert parent_ctx_id_2 != parent_ctx_id_1, "REPLACE should create a new context"

    # The context name should have a numbered suffix
    parent_ctx_name_2 = ctx2.component.name
    assert parent_ctx_name_2 != parent_ctx_name_1, "REPLACE should create numbered context"
    assert 'nipyapi_test_param_parent' in parent_ctx_name_2

    # Cleanup: delete both PGs and contexts
    canvas.delete_process_group(pg1, force=True)
    canvas.delete_process_group(pg2, force=True)
    _cleanup_param_inheritance_contexts()


def test_deploy_git_flow_parameter_context_inheritance_preserved(fix_deployed_git_flow_shared):
    """Test that parameter context inheritance is preserved on deploy."""
    client = fix_deployed_git_flow_shared.client
    root_id = canvas.get_root_pg_id()

    # Deploy the flow
    pg = versioning.deploy_git_registry_flow(
        registry_client_id=client.id,
        bucket_id='flows',
        flow_id='nipyapi_test_param_inheritance',
        parent_id=root_id,
        location=(100, 300),
    )
    assert pg is not None

    # Get the parent parameter context
    parent_ctx = pg.component.parameter_context
    assert parent_ctx is not None
    assert parent_ctx.component.name == 'nipyapi_test_param_parent'

    # Fetch full context to check inheritance
    full_parent_ctx = nipyapi.parameters.get_parameter_context(parent_ctx.id, 'id')
    assert full_parent_ctx is not None

    # Verify inheritance is set up
    inherited = full_parent_ctx.component.inherited_parameter_contexts
    assert inherited is not None
    assert len(inherited) == 1
    assert inherited[0].component.name == 'nipyapi_test_param_child'

    # Verify the child context has its parameter
    child_ctx = nipyapi.parameters.get_parameter_context(inherited[0].id, 'id')
    child_params = {p.parameter.name: p.parameter.value for p in child_ctx.component.parameters}
    assert 'child_param' in child_params
    assert child_params['child_param'] == 'child_value'

    # Verify the parent context has its parameter
    parent_params = {p.parameter.name: p.parameter.value
                     for p in full_parent_ctx.component.parameters}
    assert 'parent_param' in parent_params
    assert parent_params['parent_param'] == 'parent_value'

    # Cleanup: delete PG and contexts
    canvas.delete_process_group(pg, force=True)
    _cleanup_param_inheritance_contexts()


def test_deploy_git_registry_flow_with_name(fix_deployed_git_flow_shared):
    """The deployed group takes the requested name instead of the flow's."""
    shared = fix_deployed_git_flow_shared
    pg_name = conftest.test_basename + '_deploy_named'
    pg = versioning.deploy_git_registry_flow(
        registry_client_id=shared.client.id,
        bucket_id=shared.bucket_id,
        flow_id=shared.flow_id,
        parent_id=canvas.get_root_pg_id(),
        location=(600, 600),
        name=pg_name,
    )
    try:
        assert pg.component.name == pg_name
    finally:
        canvas.delete_process_group(pg, force=True)


def test_verify_registry_client(fix_git_reg_client):
    """Returns NiFi's verification step results for the client."""
    client = fix_git_reg_client.generate('_verify')
    results = versioning.verify_registry_client(client.component.name)
    assert results
    assert all(isinstance(r, nifi.ConfigVerificationResultDTO) for r in results)


def test_update_registry_client_sends_only_requested(fix_reg_client, monkeypatch):
    """Only the requested properties are sent, never the read-back set.

    A sensitive value reads back masked, so resending the read-back set would
    store the mask as the secret. A token and its mask both read back as
    '********', so a spy records the sent keys and calls the real method.
    """
    client = fix_reg_client.generate('_update_only')
    sent = []
    real_update = nifi.ControllerApi.update_flow_registry_client

    def spy(self, body, id, **kwargs):  # pylint: disable=redefined-builtin
        sent.append(set(body.component.properties))
        return real_update(self, body, id, **kwargs)

    monkeypatch.setattr(nifi.ControllerApi, 'update_flow_registry_client', spy)
    versioning.update_registry_client(client, properties={'Default Branch': 'develop'})
    assert sent == [{'Default Branch'}]


def test_update_registry_client_keeps_token(fix_git_reg_client):
    """A client with a token still reaches its repository after another property is updated."""
    client = fix_git_reg_client.generate('_update_token')
    versioning.update_registry_client(client, properties={'Default Branch': 'main'})
    assert versioning.list_git_registry_buckets(client.id)
