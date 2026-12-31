.. highlight:: shell

=============
CI Operations
=============

The ``nipyapi.ci`` module provides high-level operations designed for CI/CD pipelines. These functions wrap nipyapi operations with environment variable support, sensible defaults, and simplified interfaces.

Overview
========

CI operations are designed for automation scenarios:

- **Environment variable support**: All parameters can be set via environment variables
- **Sensible defaults**: Minimal configuration required for common use cases
- **Structured output**: Returns plain dicts suitable for CI artifact formats
- **Error handling**: Raises exceptions with clear error messages
- **Exit code support**: Operations that fail include an ``error`` key, causing the CLI to exit with code 1

Error Field Convention
----------------------

CI functions follow a standard convention for indicating operational failures:

- **Success**: Return a dict without ``error`` or ``errors`` keys
- **Failure**: Include an ``error`` (string) or ``errors`` (string) key with a description

This enables scripts to rely on exit codes:

.. code-block:: bash

    # Exit code will be 1 if verification fails
    if nipyapi ci verify_config --process_group_id "$PG_ID"; then
        nipyapi ci start_flow --process_group_id "$PG_ID"
    else
        echo "Verification failed"
        exit 1
    fi

When writing custom CI functions, follow this convention:

.. code-block:: python

    def my_ci_operation(...) -> dict:
        # On success - no error key
        if success:
            return {"status": "complete", "count": 5}

        # On failure - include error key
        return {"status": "failed", "error": "Operation failed: reason"}

Quick Start
===========

.. code-block:: console

    # 1. Configure NiFi connection
    export NIFI_API_ENDPOINT="https://nifi.example.com/nifi-api"
    export NIFI_BEARER_TOKEN="your-jwt-token"

    # 2. Set up registry client
    export GH_REGISTRY_TOKEN="ghp_xxxx"
    nipyapi ci ensure_registry --repo owner/repo

    # 3. Deploy a flow
    nipyapi ci deploy_flow --bucket connectors --flow postgresql

    # 4. Start the flow
    nipyapi ci start_flow --process_group_id $PROCESS_GROUP_ID

Available Operations
====================

ensure_registry
---------------

Create or update a Git Flow Registry Client (GitHub, GitLab, or Azure DevOps).

.. code-block:: console

    nipyapi ci ensure_registry \
        --token TOKEN \
        --repo owner/repo \
        --client_name "MyRegistryClient" \
        --provider github \
        --default_branch main

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--token``                    Personal Access Token                         ``GH_REGISTRY_TOKEN`` or ``GL_REGISTRY_TOKEN``
``--repo``                     Repository in owner/repo format               ``NIFI_REGISTRY_REPO``
``--client_name``              Registry client name                          ``NIFI_REGISTRY_CLIENT_NAME``
``--provider``                 Git provider (github/gitlab/azuredevops)      ``NIFI_REGISTRY_PROVIDER``
``--api_url``                  API URL override                              ``NIFI_REGISTRY_API_URL``
``--default_branch``           Default branch (default: main)                ``NIFI_REGISTRY_BRANCH``
``--repository_path``          Path within repository                        ``NIFI_REPOSITORY_PATH``
=============================  ============================================  ================================

**Returns:** ``registry_client_id``, ``registry_client_name``

**Azure DevOps:**

Azure DevOps authenticates with a **service principal** (OAuth2 client credentials), not a
personal access token. Provide the service-principal credentials and repository coordinates
as arguments or via ``NIFI_ADO_*`` environment variables:

.. code-block:: console

    nipyapi ci ensure_registry \
        --provider azuredevops \
        --organization myorg \
        --project myproject \
        --repository nifi-flows \
        --tenant_id $NIFI_ADO_TENANT_ID \
        --client_id $NIFI_ADO_CLIENT_ID \
        --client_secret $NIFI_ADO_CLIENT_SECRET \
        --default_branch main

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--provider``                 Set to ``azuredevops``                        ``NIFI_REGISTRY_PROVIDER``
``--organization``             Azure DevOps organization                     ``NIFI_ADO_ORG``
``--project``                  Azure DevOps project                          ``NIFI_ADO_PROJECT``
``--repository``               Azure DevOps repository name                  ``NIFI_ADO_REPO``
``--tenant_id``                Entra (Azure AD) tenant id                    ``NIFI_ADO_TENANT_ID``
``--client_id``                Service principal client id                   ``NIFI_ADO_CLIENT_ID``
``--client_secret``            Service principal client secret               ``NIFI_ADO_CLIENT_SECRET``
``--default_branch``           Default branch (default: main)                ``NIFI_REGISTRY_BRANCH``
``--repository_path``          Path within repository                        ``NIFI_REPOSITORY_PATH``
=============================  ============================================  ================================

Provisioning an Azure DevOps registry client also creates the supporting management
controller services (a web client service and an OAuth2 token provider) that NiFi
needs to authenticate to Azure DevOps.

deploy_flow
-----------

Deploy a flow from a Git-based registry to the NiFi canvas.

.. code-block:: console

    nipyapi ci deploy_flow \
        --registry_client_id REGISTRY_ID \
        --bucket connectors \
        --flow postgresql \
        --branch main \
        --version v1.0.0

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--registry_client_id``       ID of the registry client                     ``NIFI_REGISTRY_CLIENT_ID``
``--bucket``                   Bucket (folder) containing the flow           ``NIFI_BUCKET``
``--flow``                     Flow name (filename without .json)            ``NIFI_FLOW``
``--parent_id``                Parent Process Group ID (default: root)       ``NIFI_PARENT_ID``
``--branch``                   Branch to deploy from                         ``NIFI_FLOW_BRANCH``
``--version``                  Version (commit SHA, tag, branch)             ``NIFI_TARGET_VERSION``
``--location``                 (x, y) tuple for canvas placement             ``NIFI_LOCATION_X``, ``NIFI_LOCATION_Y``
=============================  ============================================  ================================

**Returns:** ``process_group_id``, ``process_group_name``, ``deployed_version``

start_flow
----------

Start a process group (enable controllers, start processors).

.. code-block:: console

    nipyapi ci start_flow --process_group_id PG_ID

**Parameters:**

=============================  ==================================================  ================================
Parameter                      Description                                         Environment Variable
=============================  ==================================================  ================================
``--process_group_id``         ID of the process group                             ``NIFI_PROCESS_GROUP_ID``
``--enable_controllers``       Enable controller services first (default: True)    (none)
=============================  ==================================================  ================================

**Returns:** ``started``, ``process_group_name``

stop_flow
---------

Stop a process group (stop processors, optionally disable controllers).

.. code-block:: console

    nipyapi ci stop_flow --process_group_id PG_ID
    nipyapi ci stop_flow --process_group_id PG_ID --disable_controllers

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
``--disable_controllers``      Also disable controller services              ``NIFI_DISABLE_CONTROLLERS``
=============================  ============================================  ================================

**Returns:** ``stopped``, ``process_group_name``, ``controllers_disabled``

get_status
----------

Get comprehensive status information for a process group.

.. code-block:: console

    nipyapi ci get_status --process_group_id PG_ID
    nipyapi ci get_status  # Uses root process group

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group (default: root)       ``NIFI_PROCESS_GROUP_ID``
=============================  ============================================  ================================

**Returns:** Comprehensive status including:

- ``process_group_id``, ``process_group_name``, ``state``, ``is_root``
- Processor counts: ``total_processors``, ``running_processors``, ``stopped_processors``, ``invalid_processors``, ``disabled_processors``
- Input port counts: ``total_input_ports``, ``running_input_ports``, ``stopped_input_ports``, ``invalid_input_ports``
- Output port counts: ``total_output_ports``, ``running_output_ports``, ``stopped_output_ports``, ``invalid_output_ports``
- Controller counts: ``total_controllers``, ``enabled_controllers``, ``disabled_controllers``
- Queue stats: ``queued_flowfiles``, ``queued_bytes``, ``active_threads``
- Version control: ``versioned``, ``version_id``, ``flow_id``, ``version_state``, ``modified``
- Parameter context: ``has_parameter_context``, ``parameter_context_id``, ``parameter_count``
- Bulletins: ``bulletin_warnings``, ``bulletin_errors``, ``bulletin_messages``

configure_params
----------------

Configure parameters in a process group's own parameter context.

Values are written in the process group's own context, so they take precedence over any inherited
definition of the same name. Parameters keep their sensitivity and description, a new parameter is
sensitive when an inherited one of the same name is, and ``null`` clears a value. Values already set
are not rewritten; sensitive values cannot be read back, so they are always written.

.. code-block:: console

    nipyapi ci configure_params \
        --process_group_id PG_ID \
        --parameters '{"db_host": "localhost", "db_port": "5432"}'

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
``--parameters``               JSON string of parameter name-value pairs     ``NIFI_PARAMETERS``
=============================  ============================================  ================================

**Returns:** ``parameters_updated``, ``parameters_count``, ``parameters_unchanged``, ``context_name``

**Note:** This function writes only to the directly attached parameter context, overriding inherited
values. To change a value where it is defined, use ``configure_inherited_params`` instead.

configure_inherited_params
--------------------------

Configure parameters across an inheritance hierarchy, routing each parameter to its owning context.

This function is **inheritance-aware**: it determines which parameter context owns each parameter
and updates it in its owner, the context NiFi resolves it from. Values already set are not
rewritten, sensitive values are always written, and each context gets one update. If any parameter
is not found, nothing is written. It also supports dry-run mode to preview changes before applying
them.

.. code-block:: console

    # Dry run first (always recommended)
    nipyapi ci configure_inherited_params \
        --process_group_id PG_ID \
        --parameters '{"Source Username": "myuser", "Snowflake Warehouse": "my_wh"}' \
        --dry_run

    # Execute after confirming the plan
    nipyapi ci configure_inherited_params \
        --process_group_id PG_ID \
        --parameters '{"Source Username": "myuser", "Snowflake Warehouse": "my_wh"}'

**Parameters:**

=============================  ====================================================  ================================
Parameter                      Description                                           Environment Variable
=============================  ====================================================  ================================
``--process_group_id``         ID of the process group                               ``NIFI_PROCESS_GROUP_ID``
``--parameters``               JSON string of parameter name-value pairs             ``NIFI_PARAMETERS``
``--dry_run``                  Preview changes without applying (default: false)     ``NIFI_DRY_RUN``
``--allow_override``           Create parameters at top level if not found           ``NIFI_ALLOW_OVERRIDE``
=============================  ====================================================  ================================

**Returns:**

- ``dry_run``: Whether this was a dry run
- ``plan``: The parameters to write and their contexts (e.g., ``Param1→Context1 | Param2→Context2``)
- ``parameters_updated``: Count of parameters updated (0 if dry run or on errors)
- ``parameters_unchanged``: Count of parameters already at the desired value
- ``contexts_modified``: Count of contexts modified (0 if dry run or on errors)
- ``warnings``: Any warnings (e.g., asset replacement)
- ``errors``: Any errors (e.g., parameter not found)

**When to use this vs configure_params:**

- Use ``configure_params`` to set values for one process group only, overriding inherited ones
- Use ``configure_inherited_params`` to change values where they are defined, including in
  inherited parameter contexts (common with connectors that separate source, destination, and
  flow-specific parameters)

apply_parameters
----------------

Bring a parameter context and its inheritance to a declared state in one step: inherit
contexts, upload and bind assets, and write values where each belongs.

The target is the context given by ``--context_id``, or the one bound to
``--process_group_id``. In order, it:

1. Appends ``--inherited_contexts`` (names or IDs) after the contexts the target already
   inherits; no update is sent when all are already inherited.
2. Uploads each asset to the context that defines its parameter, reusing an asset with the same
   name and content, as ``upload_asset`` does. An asset for a parameter that neither the target
   nor its inherited contexts define is a plan error, and no asset is uploaded. So is an asset for a
   parameter that a parameter provider supplies, which NiFi does not let users set.
3. Plans the writes: ``--parameters`` are written where each parameter is defined, which may be
   an inherited context shared with other flows; ``--overrides`` are written in the target,
   overriding any inherited definition; asset parameters are bound to their asset.
4. Writes the plan, one update per context.

Inherited contexts and assets are written before the plan is checked. If the plan has errors,
such as a parameter no context defines, no parameter values are written and ``errors`` is
returned. Values already set are not rewritten; sensitive values cannot be read back, so they
are always written. With ``--dry_run`` nothing is written: asset files are still read or
downloaded to compare their content, and the plan is made against the current inheritance.

.. code-block:: console

    nipyapi ci apply_parameters \
        --process_group_id PG_ID \
        --inherited_contexts '["Shared Source"]' \
        --parameters '{"Source Username": "myuser"}' \
        --overrides '{"Batch Size": "500"}' \
        --assets '[{"parameter": "JDBC Driver", "url": "https://example.com/driver.jar"}]' \
        --dry_run

**Parameters:**

=============================  ====================================================  ================================
Parameter                      Description                                           Environment Variable
=============================  ====================================================  ================================
``--process_group_id``         Process group whose context is the target             ``NIFI_PROCESS_GROUP_ID``
``--context_id``               Parameter context ID (alternative to the group)       ``NIFI_PARAMETER_CONTEXT_ID``
``--parameters``               JSON object: values written where defined             ``NIFI_PARAMETERS``
``--overrides``                JSON object: values written in the target             ``NIFI_PARAMETER_OVERRIDES``
``--assets``                   JSON list: ``parameter``, ``file_path`` or ``url``,   ``NIFI_PARAMETER_ASSETS``
                               optional ``name``
``--inherited_contexts``       JSON list of context names or IDs to inherit          ``NIFI_INHERITED_CONTEXTS``
``--dry_run``                  Report without writing (default: false)               ``NIFI_DRY_RUN``
=============================  ====================================================  ================================

**Returns:**

- ``dry_run``, ``context_id``, ``context_name``: the run and its target context
- ``inherited_added``: names of the contexts appended
- ``assets``: one entry per asset with ``parameter``, ``name``, ``uploaded``, ``asset_id`` and
  ``context``
- ``plan``: one entry per parameter with ``action`` (``UNCHANGED``, ``UPDATE``, ``BIND``,
  ``CREATE`` or ``OVERRIDE``), ``parameter``, ``context_id``, ``context_name``, ``inherited``,
  ``overrides`` and ``detail``. Values are never returned.
- ``parameters_updated``, ``parameters_unchanged``, ``contexts_modified``: counts (0 written if
  dry run or on errors)
- ``warnings``, ``errors``: present when there are any

change_flow_version
-------------------

Change the version of a deployed flow.

.. code-block:: console

    nipyapi ci change_flow_version --process_group_id PG_ID --target_version v2.0.0
    nipyapi ci change_flow_version --process_group_id PG_ID  # Changes to latest

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
``--target_version``           Version (commit SHA, tag, branch)             ``NIFI_TARGET_VERSION``
``--branch``                   Branch to use                                 ``NIFI_FLOW_BRANCH``
``--token``                    Git token for resolving tags                  ``GH_REGISTRY_TOKEN`` or ``GL_REGISTRY_TOKEN``
``--repo``                     Repository in owner/repo format               ``NIFI_REGISTRY_REPO``
``--provider``                 Git provider (github/gitlab)                  ``NIFI_REGISTRY_PROVIDER``
=============================  ============================================  ================================

**Returns:** ``previous_version``, ``new_version``, ``version_state``

commit_flow
-----------

Commit a flow to version control. For new flows, starts version control by
saving the initial version. For existing versioned flows, saves a new version.

.. code-block:: console

    # Initial commit (requires registry and bucket)
    nipyapi ci commit_flow --process_group_id PG_ID --registry_client MyRegistry --bucket flows --comment "Initial commit"

    # Subsequent commit (uses existing version control info)
    nipyapi ci commit_flow --process_group_id PG_ID --comment "Updated parameters"

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
``--comment``                  Commit message                                ``NIFI_COMMIT_COMMENT``
``--registry_client``          Registry client name (initial commit only)    ``NIFI_REGISTRY_CLIENT``
``--bucket``                   Bucket/folder name (initial commit only)      ``NIFI_BUCKET``
``--flow_name``                Flow name in registry (defaults to PG name)   ``NIFI_FLOW_NAME``
``--force``                    Use FORCE_COMMIT for conflicts
=============================  ============================================  ================================

**Returns:** ``flow_id``, ``version``, ``state``, ``initial_commit``

detach_flow
-----------

Detach a flow from version control. This removes version control from a
process group, allowing it to be re-versioned to a different registry.

Use this as the first step in forking a read-only flow to your own repository.

.. code-block:: console

    # Fork workflow: detach from read-only, save to your own registry
    nipyapi ci detach_flow --process_group_id PG_ID
    nipyapi ci commit_flow --process_group_id PG_ID --registry_client MyRepo --bucket flows

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
=============================  ============================================  ================================

**Returns:** ``detached``, ``process_group_name``, ``previous_registry``, ``previous_flow_id``, ``previous_bucket``

get_flow_diff
-------------

Get local (uncommitted) modifications to a versioned flow.

Use this before upgrading to capture changes that need to be re-applied after upgrade.

.. code-block:: console

    nipyapi ci get_flow_diff --process_group_id PG_ID

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the versioned process group             ``NIFI_PROCESS_GROUP_ID``
=============================  ============================================  ================================

**Returns:**

- ``process_group_id``, ``process_group_name``: Process group identification
- ``flow_id``: Flow ID in registry
- ``current_version``: Currently committed version
- ``state``: Version control state (LOCALLY_MODIFIED, UP_TO_DATE, etc.)
- ``modification_count``: Number of modified components
- ``modifications``: List of modifications, each containing:
  - ``component_id``, ``component_name``, ``component_type``
  - ``changes``: List of changes with ``type`` and ``description``

get_flow_versions
-----------------

Get version history for a versioned flow.

.. code-block:: console

    nipyapi ci get_flow_versions --process_group_id PG_ID

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the versioned process group             ``NIFI_PROCESS_GROUP_ID``
=============================  ============================================  ================================

**Returns:**

- ``flow_id``: Flow identifier in registry
- ``bucket_id``: Bucket containing the flow
- ``registry_id``: Registry client ID
- ``current_version``: Currently deployed version
- ``state``: Version control state
- ``version_count``: Number of versions
- ``versions``: List of version metadata (version, author, comments, timestamp, branch)

revert_flow
-----------

Revert uncommitted local changes to a flow.

.. code-block:: console

    nipyapi ci revert_flow --process_group_id PG_ID

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         ID of the process group                       ``NIFI_PROCESS_GROUP_ID``
=============================  ============================================  ================================

**Returns:** ``reverted``, ``process_group_name``, ``version``

cleanup
-------

Stop and optionally delete a process group.

.. code-block:: console

    # Just stop (safest)
    nipyapi ci cleanup --process_group_id PG_ID --stop_only

    # Stop and delete process group
    nipyapi ci cleanup --process_group_id PG_ID

    # Full cleanup including parameter context
    nipyapi ci cleanup --process_group_id PG_ID --delete_parameter_context --force

    # Also delete the contexts this group used, once nothing else uses them
    nipyapi ci cleanup --process_group_id PG_ID --delete_orphaned_contexts

``--delete_orphaned_contexts`` considers the contexts bound to the process group and its
descendant groups, and the contexts they inherit. After the group is deleted it removes
those that are no longer bound and that no other context inherits, deleting inheriting
contexts first. Contexts unrelated to the group are never deleted.

**Parameters:**

================================  ==========================================  ====================================
Parameter                         Description                                 Environment Variable
================================  ==========================================  ====================================
``--process_group_id``            ID of the process group                     ``NIFI_PROCESS_GROUP_ID``
``--stop_only``                   Only stop, don't delete                     ``NIFI_STOP_ONLY``
``--force``                       Force deletion with queued FlowFiles        ``NIFI_FORCE_DELETE``
``--delete_parameter_context``    Also delete the parameter context           ``NIFI_DELETE_PARAMETER_CONTEXT``
``--delete_orphaned_contexts``    Also delete the group's unused contexts     ``NIFI_DELETE_ORPHANED_CONTEXTS``
``--disable_controllers``         Disable controllers (default: true)         ``NIFI_DISABLE_CONTROLLERS``
================================  ==========================================  ====================================

**Returns:** ``stopped``, ``deleted``, ``process_group_name``, ``parameter_context_deleted``,
``orphaned_contexts_deleted``

list_flows
------------

List version control state for all process groups under a parent.

This function scans process groups and reports their version control status, making it
easy to identify which flows need updates, have local modifications, or are out of sync.

.. code-block:: console

    # List immediate child process groups from root
    nipyapi ci list_flows

    # List all process groups recursively
    nipyapi ci list_flows --descendants

    # List process groups under a specific parent
    nipyapi ci list_flows --process_group_id PG_ID

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--process_group_id``         Parent PG to search from (default: root)      ``NIFI_PROCESS_GROUP_ID``
``--descendants``              Include all nested PGs recursively            ``NIFI_INCLUDE_DESCENDANTS``
=============================  ============================================  ================================

**Returns:**

- ``parent_id``, ``parent_name``: The parent process group searched from
- ``total_count``: Total number of process groups found
- ``versioned_count``: Number of version-controlled process groups
- ``stale_count``: Number with available updates
- ``modified_count``: Number with local modifications
- ``process_groups``: List of dicts with version info for each PG:
  - ``id``, ``name``: Process group identification
  - ``versioned``: Whether under version control
  - ``current_version``: Current version (or empty)
  - ``state``: Version state (UP_TO_DATE, STALE, LOCALLY_MODIFIED, etc.)
  - ``modified``: Whether local changes exist
  - ``flow_name``, ``bucket_name``: Registry flow info
  - ``registry_id``, ``bucket_id``, ``flow_id``: Registry identifiers (empty if not versioned)
  - ``running_count``, ``stopped_count``: Component run counts

purge_flowfiles
---------------

Purge queued FlowFiles from a process group.

.. code-block:: console

    nipyapi ci purge_flowfiles --process_group_id PG_ID

**Returns:** ``purged``, ``process_group_name``

upload_asset
------------

Upload an asset file to a process group's parameter context, optionally binding a parameter to it.

An asset already in the context with the same name and its content is reused. With
``--param_name``, the asset is uploaded to and bound in the context that defines the parameter, and
the binding is skipped when already in place. URL downloads must use http or https, and are bounded
by ``config.long_max_wait`` and ``config.asset_download_max_bytes``.

.. code-block:: console

    nipyapi ci upload_asset --process_group_id PG_ID --file_path /path/to/asset.jar

**Returns:** ``uploaded``, ``asset_id``, ``asset_name``, ``asset_digest``, ``context_id``,
``context_name``, ``parameter_updated``

apply_parameter_provider
------------------------

Fetch and apply a parameter provider, and optionally connect the applied context to a
process group. When connecting, the process group's bound context inherits the applied
context, and each mapping becomes a local sensitive parameter that references the
provider parameter.

.. code-block:: console

    # Apply one parameter from a provider group
    nipyapi ci apply_parameter_provider \
        --provider "Snowflake Secrets" \
        --group_names '["MY_DB.MY_SCHEMA"]' \
        --parameter_names '["DB_PASSWORD"]'

    # Apply and connect to the parameter context of a flow
    nipyapi ci apply_parameter_provider \
        --provider "Snowflake Secrets" \
        --group_names '["MY_DB.MY_SCHEMA"]' \
        --process_group_id PG_ID \
        --mappings '{"Database Password": "DB_PASSWORD"}'

NiFi applies exactly the parameters named: on a synchronized context, a parameter left
out of a later apply is removed from the context.

**Parameters:**

=============================  ============================================  ================================
Parameter                      Description                                   Environment Variable
=============================  ============================================  ================================
``--provider``                 Parameter provider name or ID                 ``NIFI_PARAMETER_PROVIDER``
``--group_names``              Groups to apply (JSON list)                   ``NIFI_PROVIDER_GROUPS``
``--parameter_names``          Parameters to apply (JSON list; default all)  ``NIFI_PROVIDER_PARAMETERS``
``--sensitivity``              Default sensitivity (default: SENSITIVE)      ``NIFI_PROVIDER_SENSITIVITY``
``--process_group_id``         Group to connect (needs ``--mappings``)       ``NIFI_PROCESS_GROUP_ID``
``--mappings``                 JSON object: local name to provider name      ``NIFI_PROVIDER_MAPPINGS``
=============================  ============================================  ================================

Connecting needs exactly one group in ``--group_names``.

**Returns:** ``provider``, ``groups_applied``, ``parameters_applied``, and when connected
``process_group_id``, ``parameter_context``, ``aliases``. Parameter values are never returned.

resolve_git_ref
---------------

Resolve a git reference (tag, branch, or partial SHA) to a full commit SHA.

This utility function is used internally by ``change_flow_version`` and ``deploy_flow``, but can
also be called directly when you need to resolve a git ref before passing it to other operations.

.. code-block:: console

    # Resolve a tag to SHA
    nipyapi ci resolve_git_ref --ref v1.0.0 --repo owner/repo --token $GH_TOKEN

    # Resolve a branch to SHA
    nipyapi ci resolve_git_ref --ref main --repo owner/repo --token $GH_TOKEN --provider github

    # Already a SHA - returns as-is (no API call needed)
    nipyapi ci resolve_git_ref --ref abc123def456

**Parameters:**

==================  ================================================  ========================================
Parameter           Description                                       Environment Variable
==================  ================================================  ========================================
``--ref``           Tag name, branch name, or commit SHA              (none)
``--repo``          Repository in owner/repo format                   ``NIFI_REGISTRY_REPO``
``--token``         Personal access token for API access              ``GH_REGISTRY_TOKEN`` / ``GL_REGISTRY_TOKEN``
``--provider``      Git provider: github/gitlab (default: github)     ``NIFI_REGISTRY_PROVIDER``
==================  ================================================  ========================================

**Returns:** The resolved commit SHA, or None if ref was empty.

**Notes:**

- If the ref already looks like a SHA (7-40 hex characters), it's returned as-is without an API call
- Useful for CI/CD pipelines that need to pin to exact commits
- Called automatically by ``change_flow_version`` when you pass a tag or branch name

Environment Variable Reference
==============================

Connection
----------

=============================  ============================================
Variable                       Description
=============================  ============================================
``NIFI_API_ENDPOINT``          NiFi API URL
``NIFI_BEARER_TOKEN``          JWT bearer token
``NIFI_USERNAME``              Basic auth username
``NIFI_PASSWORD``              Basic auth password
``NIFI_VERIFY_SSL``            SSL verification (default: true)
=============================  ============================================

Registry
--------

=============================  ============================================
Variable                       Description
=============================  ============================================
``GH_REGISTRY_TOKEN``          GitHub Personal Access Token
``GL_REGISTRY_TOKEN``          GitLab Personal Access Token
``NIFI_REGISTRY_REPO``         Repository in owner/repo format
``NIFI_REGISTRY_CLIENT_ID``    Registry client ID
``NIFI_REGISTRY_CLIENT_NAME``  Registry client name
``NIFI_REGISTRY_PROVIDER``     Git provider (github/gitlab/azuredevops)
``NIFI_REGISTRY_API_URL``      API URL override
``NIFI_REGISTRY_BRANCH``       Default branch
``NIFI_REPOSITORY_PATH``       Path within repository
``NIFI_ADO_ORG``               Azure DevOps organization
``NIFI_ADO_PROJECT``           Azure DevOps project
``NIFI_ADO_REPO``              Azure DevOps repository name
``NIFI_ADO_TENANT_ID``         Azure DevOps (Entra) tenant id
``NIFI_ADO_CLIENT_ID``         Azure DevOps service principal client id
``NIFI_ADO_CLIENT_SECRET``     Azure DevOps service principal secret
=============================  ============================================

Flow Operations
---------------

=============================  ============================================
Variable                       Description
=============================  ============================================
``NIFI_PROCESS_GROUP_ID``      Process group ID
``NIFI_PARENT_ID``             Parent process group ID
``NIFI_BUCKET``                Bucket (folder) name
``NIFI_FLOW``                  Flow name
``NIFI_FLOW_BRANCH``           Branch for deployment
``NIFI_TARGET_VERSION``        Target version (SHA, tag, branch)
``NIFI_LOCATION_X``            Canvas X coordinate
``NIFI_LOCATION_Y``            Canvas Y coordinate
``NIFI_PARAMETERS``            JSON parameter values
=============================  ============================================

Cleanup
-------

===================================  ============================================
Variable                             Description
===================================  ============================================
``NIFI_STOP_ONLY``                   Only stop, don't delete (true/false)
``NIFI_FORCE_DELETE``                Force deletion (true/false)
``NIFI_DELETE_PARAMETER_CONTEXT``    Delete parameter context (true/false)
``NIFI_DISABLE_CONTROLLERS``         Disable controllers (true/false)
===================================  ============================================

Complete Workflow Example
=========================

Shell Script
------------

.. code-block:: bash

    #!/bin/bash
    set -e

    # Configuration
    export NIFI_API_ENDPOINT="https://nifi.example.com/nifi-api"
    export NIFI_BEARER_TOKEN="$NIFI_TOKEN"
    export GH_REGISTRY_TOKEN="$GITHUB_TOKEN"

    # 1. Ensure registry client exists
    RESULT=$(nipyapi ci ensure_registry --repo myorg/nifi-flows)
    REGISTRY_ID=$(echo "$RESULT" | jq -r '.registry_client_id')
    echo "Registry client: $REGISTRY_ID"

    # 2. Deploy the flow
    RESULT=$(nipyapi ci deploy_flow \
        --registry_client_id "$REGISTRY_ID" \
        --bucket connectors \
        --flow postgresql \
        --version "$FLOW_VERSION")
    PG_ID=$(echo "$RESULT" | jq -r '.process_group_id')
    echo "Deployed process group: $PG_ID"

    # 3. Configure parameters
    nipyapi ci configure_params \
        --process_group_id "$PG_ID" \
        --parameters '{"db_host": "'"$DB_HOST"'", "db_password": "'"$DB_PASSWORD"'"}'

    # 4. Start the flow
    nipyapi ci start_flow --process_group_id "$PG_ID"

    # 5. Verify status
    nipyapi ci get_status --process_group_id "$PG_ID"

GitHub Actions
--------------

For GitHub Actions integration, use the `nipyapi-actions <https://github.com/Chaffelson/nipyapi-actions>`_ repository which provides reusable actions:

.. code-block:: yaml

    jobs:
      deploy:
        runs-on: ubuntu-latest
        steps:
          - name: Deploy NiFi Flow
            uses: Chaffelson/nipyapi-actions@main
            with:
              operation: deploy-flow
              nifi-api-endpoint: ${{ secrets.NIFI_API_ENDPOINT }}
              nifi-token: ${{ secrets.NIFI_TOKEN }}
              registry-token: ${{ secrets.GH_REGISTRY_TOKEN }}
              registry-repo: ${{ github.repository }}
              bucket: connectors
              flow: postgresql

GitLab CI
---------

For GitLab CI, include the fragments template:

.. code-block:: yaml

    include:
      - remote: 'https://raw.githubusercontent.com/Chaffelson/nipyapi-actions/main/templates/fragments.yml'

    variables:
      NIFI_API_ENDPOINT: "https://nifi.example.com/nifi-api"
      NIFI_REGISTRY_REPO: "mygroup/nifi-flows"
      NIFI_BUCKET: "connectors"
      NIFI_FLOW: "postgresql"

    deploy:
      image: python:3.11
      before_script:
        - !reference [.nipyapi, setup]
      script:
        - !reference [.nipyapi, ensure-registry]
        - !reference [.nipyapi, deploy-flow]
        - !reference [.nipyapi, start-flow]

Azure Pipelines
---------------

For Azure Pipelines, the CLI auto-detects the environment (via ``TF_BUILD``) and emits
``##vso[task.setvariable]`` logging commands, so operation outputs become pipeline
variables referenceable in later steps. See the `nipyapi-actions
<https://github.com/Chaffelson/nipyapi-actions>`_ repository for a complete pipeline
and reusable step template.

.. code-block:: yaml

    variables:
      - group: nipyapi-ado        # NIFI_API_ENDPOINT, NIFI_ADO_* credentials, etc.

    steps:
      - script: pip install "nipyapi[cli]"
        displayName: Install nipyapi
      - script: |
          nipyapi ci ensure_registry --provider azuredevops
          nipyapi ci deploy_flow --bucket connectors --flow postgresql
          nipyapi ci start_flow --process_group_id $(process-group-id)
        displayName: Deploy NiFi flow

Python Usage
============

CI functions can also be used directly in Python:

.. code-block:: python

    import os
    import nipyapi

    # Configure connection
    nipyapi.profiles.switch('production')

    # Or use environment variables
    os.environ['GH_REGISTRY_TOKEN'] = 'ghp_xxxx'

    # Ensure registry client
    result = nipyapi.ci.ensure_registry(
        repo='myorg/nifi-flows',
        client_name='MyRegistryClient'
    )
    registry_id = result['registry_client_id']

    # Deploy flow
    result = nipyapi.ci.deploy_flow(
        registry_client_id=registry_id,
        bucket='connectors',
        flow='postgresql'
    )
    pg_id = result['process_group_id']

    # Start flow
    nipyapi.ci.start_flow(process_group_id=pg_id)

    # Get status
    status = nipyapi.ci.get_status(process_group_id=pg_id)
    print(f"State: {status['state']}, Running: {status['running_processors']}")

Cross-References
================

**For CLI usage:** See :doc:`cli`

**For profile configuration:** See :doc:`profiles`

**For version control details:** See :doc:`nipyapi-docs/core_modules/versioning`

**For GitHub Actions:** See `nipyapi-actions <https://github.com/Chaffelson/nipyapi-actions>`_
