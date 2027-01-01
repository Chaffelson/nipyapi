=======
History
=======

1.10.0 (unreleased)
-------------------

| Parameter provider lifecycle helpers, bulk purge, idempotent controller and registry client helpers, NAR coordinate checks

No positional argument, default, or required parameter of an existing function has changed; new arguments are optional and keep the previous behaviour. The changes below can still affect a script.

**Breaking Changes**

Check scripts that use these: the same call can now fail, or return something different.

- **purge_connection**: returns the completed ``DropRequestDTO`` instead of ``True``, and a failed drop raises ``ValueError``. ``delete_connection(purge=True)``, ``delete_process_group(force=True)`` and ``ci.purge_flowfiles`` call it and raise the same way; the output of ``ci.purge_flowfiles`` is unchanged.
- **purge_process_group**: returns a list of completed ``DropRequestDTO``, one per connection, instead of ``[{connection_id: 'True'}]``. Each request's ``uri`` names its connection.
- **delete_process_group(force=True)**: a refusal after the force steps raises ``ValueError`` with NiFi's message, as the first attempt does, instead of ``ApiException``.
- **ensure_management_controller**: an existing service of another type raises ``ValueError``; previously the properties were applied to it. Several installed versions of the type with no ``bundle`` raise ``ValueError`` instead of ``AssertionError``.
- **ensure_registry_client**: matches the name exactly; previously a partial match was accepted and the first match used, so a call that relied on a partial match now creates a new client. ``reg_type`` defaults to NiFi Registry, so ensuring an existing Git client needs ``reg_type`` (``ci.ensure_registry`` always passes it). Several clients with the name, or an existing client of another type, raise ``ValueError`` and nothing is changed. REST errors during the lookup raise; previously they were swallowed and a create was attempted.
- **ci.configure_params**: values already set are not rewritten, so ``parameters_updated`` and ``parameters_count`` cover only the parameters written; the others are in the new key ``parameters_unchanged``. Sensitive values cannot be read back, so they are always written.
- **ci.configure_inherited_params**: if any parameter is not found, nothing is written and ``parameters_updated`` is ``"0"``; previously the error was reported and the other parameters were still written. ``plan`` lists only the parameters to write and no longer includes values; new key ``parameters_unchanged``.
- **ci.upload_asset**: only http and https URLs are downloaded, up to ``config.asset_download_max_bytes`` (256 MB), with ``config.long_max_wait`` as the timeout. With ``param_name``, the asset is uploaded to and bound in the context that defines the parameter, which may be inherited, and ``context_id`` and ``context_name`` name that context rather than the one passed.

**Corrected Behaviour**

Bug fixes whose results differ. The previous result was wrong, but a script may have relied on it.

- **ci.configure_params**: forced every parameter to non-sensitive, so overriding a sensitive inherited parameter created a plain-text copy and updating a sensitive parameter failed; and turned ``None`` into the string ``"None"``, so a value could not be cleared. Parameters now keep their sensitivity and description, a new parameter is sensitive when an inherited one of the same name is, and ``None`` clears a value.
- **get_parameter_ownership_map**: when a name was defined in a context and in a context it inherits, the map named the last inherited definition as the owner. It now names the definition NiFi resolves the value from: the context itself, then inherited contexts in order. Callers that write to the owning context could otherwise update a shared inherited context.
- **ci.get_status**: the controller counts included services inherited from ancestor groups, so a flow counted its parent's services as its own. It now counts the group's own and descendant services, as ``ci.verify_config`` does.
- **clear_all_bulletins**: clearing a group's bulletins also cleared the bulletins of services in its ancestor groups. It now clears only the group's own and descendant services.
- **delete_process_group(force=True)**, **ci.start_flow**, **ci.stop_flow(disable_controllers=True)**, **ci.cleanup**: waited on every service the group can see, including those inherited from ancestor groups, which their requests do not change. An ancestor service in the other state, such as a shared root service, made them time out (``cleanup`` waited the full timeout and logged a warning). They now wait only on the group's own and descendant services.
- **revert_flow_ver**: with ``wait=True`` it returned as soon as the version state was no longer locally modified. A group with no local changes reads ``UP_TO_DATE`` from the start, so it returned while NiFi was still applying the revert, and a version change made straight after failed with a stale revision. It now waits for the revert request to complete.
- **update_registry_client**: sent every property it read back, so an update that did not resend the token stored NiFi's masked ``********`` as the token, and a working GitHub client then failed with ``401``. It now sends only the requested properties. ``ci.ensure_registry`` resends the token and was not affected.

**Behaviour Changes**

The same calls give the same results; these change how the work is done.

- **ensure_management_controller**: an unchanged service is not disabled and re-enabled, and an enabled one is not re-enabled. A requested sensitive property reads back masked and cannot be compared, so a call that passes one still rewrites the service.
- **ensure_registry_client**: an existing Git client is updated only when a requested property or the description would change; a requested sensitive property always counts as a change.
- **schedule_processor** and **schedule_controller**: no run-status request is sent when the refreshed component is already in the target state (for a service, also when it is enabling or disabling towards it); the call still waits for the state, so a stopping processor's threads are still awaited. ``RUN_ONCE`` is always sent, and ``schedule_controller`` with its default ``refresh=False`` still sends, as the given entity may be stale.
- **ci.configure_params**, **ci.configure_inherited_params**: plan their writes first, send one update per context, and skip values already set. Values are no longer logged at debug level.
- **ci.upload_asset**: an asset already in the context with the same name and the same content (its SHA-256 digest matches) is used instead of uploaded again; new key ``uploaded`` says whether the call uploaded. Changed content under the same name is uploaded, and NiFi replaces the asset's content under the same ID and restarts the components that reference it. With ``param_name``, the binding keeps the parameter's sensitivity and description and is skipped when already in place.
- **Longer waits**: ``purge_connection``, ``delete_controller``, ``schedule_controller``, ``schedule_all_controllers`` and stopping in ``schedule_process_group`` wait up to ``config.long_max_wait`` (previously ``config.short_max_wait`` or a fixed 15 or 30 seconds), so ``delete_process_group(force=True)`` and ``purge_process_group(stop=True)`` no longer fail when a processor is mid-task for a few seconds. A call that times out takes longer to do so. ``purge_connection`` deletes its finished drop request.
- **Timeout messages**: ``schedule_process_group`` names the processors still running threads, and ``schedule_all_controllers`` the controller services not yet in the target state.
- **ensure_controller**, **ensure_management_controller**: look up the existing service through ``get_controller`` / ``get_management_controller`` with ``strict="ambiguous"``. Several services with the name still raise ``ValueError``; the message is now the shared "Ambiguous: ..." one.
- **delete_process_group**: ``force`` is no longer marked experimental.

**New Features**

- **ci.apply_parameters**: brings a parameter context, given directly or through a process group, to a declared state in one step. It appends ``inherited_contexts`` after those already inherited, uploads each of ``assets`` to the context that defines its parameter (reusing one with the same name and content, as ``ci.upload_asset`` does), then writes ``parameters`` in the context each is defined in (the target or an inherited context) and ``overrides`` in the target itself, creating a parameter there or overriding an inherited one, one update per context. Each plan entry reports its action (``UNCHANGED``, ``UPDATE``, ``BIND``, ``CREATE`` or ``OVERRIDE``) and a ``detail`` sentence stating where it is written and what else it affects. Values already set are skipped; inherited contexts and assets are written first, and unknown parameter names, a name written twice to one context, an asset for a parameter no context defines, or an asset for a sensitive parameter (which NiFi refuses) are returned as errors with no values written; an asset for an undefined parameter is not uploaded. An asset for a parameter a parameter provider supplies is refused before upload, here and in ``ci.upload_asset``. ``dry_run`` writes nothing. Env: ``NIFI_PARAMETERS``, ``NIFI_PARAMETER_OVERRIDES``, ``NIFI_PARAMETER_ASSETS``, ``NIFI_INHERITED_CONTEXTS``, ``NIFI_DRY_RUN``.
- **parameters.ensure_parameter_context**: get or create a parameter context by exact name. An existing context is returned unchanged.
- **Parameter providers**: new ``create_parameter_provider``, ``ensure_parameter_provider``, ``delete_parameter_provider`` and ``verify_parameter_provider``. ``ensure_parameter_provider`` matches the name exactly, writes only on change, and takes an ``allow_dynamic`` flag to set properties the provider type does not define. ``delete_parameter_provider`` defaults to an exact match, and with ``delete_contexts=True`` deletes the provider's contexts first, inheritors first, refusing while anything else uses one; new ``detach_inheritors`` argument (default ``False``) first removes the provided contexts from every other context's inheritance.
- **set_inherited_parameter_contexts**: new ``append`` and ``remove`` modes; a context's own parameters take precedence, then inherited contexts in order. New ``skip_unchanged`` argument (default ``False``): an update that would leave the inheritance as it is (same contexts, same order) is not submitted and the call returns ``None``. A parameter context update stops and restarts the components that use the context, so reconciling no longer restarts them when nothing changed.
- **get_parameter_ownership_map** and **get_parameter_context_hierarchy**: each parameter now reports ``asset_id``, and ``provided``, which is true when a parameter provider supplies it and NiFi does not let users set it.
- **parameters.ensure_asset**: returns a context's asset with a given name and content, uploading the content only when the context has no asset with that name and SHA-256 digest; ``uploaded`` says whether it uploaded.
- **utils.read_bytes**: reads a local file or downloads an http or https URL, within ``config.long_max_wait`` and ``config.asset_download_max_bytes``; errors name only the last part of the URL path.
- **ensure_controller**: gets or creates a process-group controller service by exact name, writing only on change. Both controller ensures take a ``bundle`` to choose between installed versions of a type, and an ``allow_dynamic`` flag to set properties the type does not define.
- **canvas.get_controller, canvas.get_management_controller, canvas.get_process_group**: new ``strict`` argument (default ``False``), taking the same values as ``utils.resolve_entity``: ``True`` raises when nothing or several match, ``"missing"`` only when nothing matches, ``"ambiguous"`` only when several match. ``get_controller`` also takes ``parent_pg``, ``descendants`` and ``include_ancestors`` to search one group's services, and ``get_process_group`` takes ``parent_pg`` and ``descendants`` to search one group's direct children. ``parent_pg`` accepts a ProcessGroupEntity, a UUID, an exact name that matches one group, or ``"root"``. Defaults search the whole canvas, as before.
- **canvas.list_all_process_groups**: new ``descendants`` argument (default ``True``). ``False`` returns only the groups directly inside ``pg_id``, in one call.
- **schedule_all_controllers**: new ``include_ancestors`` argument (default ``True``, unchanged behaviour). NiFi's bulk request changes only the services in the Process Group and its descendants; pass ``False`` so the wait and the strict check consider only those, rather than also waiting on services inherited from ancestor groups.
- **purge_process_group(bulk=True)**: drops FlowFiles from every connection in the group and its child groups with one request, returned as a one-item list.
- **versioning.update_git_flow_ver**: new ``revert_local_changes`` argument (default ``False``). When the version will change and the flow is locally modified, local changes are reverted first, which NiFi requires; a flow already at the target keeps its local changes. ``ci.change_flow_version`` passes it through (env ``NIFI_REVERT_LOCAL_CHANGES``).
- **deploy_git_registry_flow**: new ``name`` argument names the deployed process group.
- **verify_registry_client**: runs NiFi's verification for a flow registry client and returns the step results.
- **extensions.read_nar_coordinate** and **extensions.get_installed_nar**: read a NAR's Maven coordinate from its manifest, and return the installed NAR matching a NAR file's coordinate and SHA-256 digest, or ``None``. ``upload_nar`` has a new ``skip_existing`` argument that returns that installed NAR instead of uploading again.
- **ci.upload_nar**: new ``skip_existing`` argument (env ``NIFI_NAR_SKIP_EXISTING``), and the new ``uploaded`` key says whether the call installed the NAR, so a pipeline sharing a runtime can remove only the NARs it installed.
- **ci.start_flow**: new ``strict`` argument (env ``NIFI_START_STRICT``, default ``False``) raises when a controller service does not enable, before any processor is started.
- **ci.get_status**: new ``include_components`` argument (env ``NIFI_INCLUDE_COMPONENTS``) adds ``processors`` and ``controllers``, one dict per component with ``id``, ``name``, ``type``, ``status`` (processor run status or service state), ``validation_status`` and ``validation_errors``. They are the components behind the counts, so callers can filter for the ones they need.
- **ci.list_flows**: each process group now reports ``registry_id``, ``bucket_id``, ``flow_id``, ``running_count`` and ``stopped_count``.
- **profiles.switch**: accepts a dict of profile keys in place of a profile name, for example ``{"nifi_url": url, "nifi_bearer_token": token}``, so a process can connect to several instances in turn without a profiles file or environment variables. The dict is used as given: environment variables and the NiFi CLI properties file are not applied, and URLs are not changed apart from a trailing slash. An unknown key raises ``ValueError``. The dict is not logged, and ``switch`` returns ``None`` as the profile name.
- **utils.resolve_entity**: ``strict`` also takes ``"missing"`` or ``"ambiguous"`` to raise for only that case. ``"ambiguous"`` suits lookups where the entity may be absent but must be unique: no match returns ``None`` and several matches raise. ``True`` and ``False`` are unchanged.
- **utils.wait_for_validation**: waits until a component's ``validation_status`` is no longer ``VALIDATING``.
- **utils.needs_property_write**: reports whether writing the requested properties would change a component; a requested sensitive property always counts.
- **utils.wait_for_request**: new ``request_attr`` and ``complete_attr`` arguments name the request and completion fields.

**Bug Fixes**

- **purge_connection**: the failure path raised ``AttributeError`` instead of ``ValueError``, and finished drop requests were left on the server.
- **ensure_registry_client**: the partial name match could update a differently named client such as ``prod_old``, or delete it when a NiFi Registry URI differed. See Breaking Changes.
- **clear_process_group_bulletins**: NiFi's "nothing to clear" refusal was accepted only as ``400``; a cluster can report it with another 4xx status, which raised instead of returning ``None``. The docs no longer tie stale revisions and state conflicts to specific statuses.
- **ci.upload_asset**: URL downloads had no timeout or size limit, and any scheme ``urllib`` supports, including ``file://``, was fetched. The URL, which can carry credentials or tokens, was logged at INFO and included in download errors; logs and errors now name the file and, for a refused download, the HTTP status. See Breaking Changes.
- **get_bulletin_board docstring**: the warning level is ``WARNING``, not ``WARN``.
- **verify_controller / verify_processor docstrings**: verification runs the type's own steps after property validation, and some of them connect to external systems. The docstrings said it never did.

1.9.0 (2026-12-04)
-------------------

| NiFi 2.13.0 support, Python 3.11+ required, include-only parameter provider apply, scoped orphan context cleanup

**Behaviour Changes**

- **ci.cleanup(delete_orphaned_contexts=True)**: now deletes only the parameter contexts the deleted process group used: those bound to it or to its descendant groups, and the contexts they inherit, once nothing else uses them. Previously it deleted every unbound parameter context on the instance, including contexts unrelated to the group. A group with no parameter context now deletes no contexts. A context that another context still inherits is kept.
- **list_orphaned_contexts**: the list is now in deletion order. Each context comes before every context it inherits, and otherwise contexts are ordered by name. Which contexts are listed is unchanged; NiFi already reports a context inherited by a bound context as bound.

**New Features**

- **apply_parameter_provider / fetch_and_apply_parameter_provider**: new ``parameter_names`` argument applies only the named parameters from each selected group. NiFi applies exactly the parameters sent, so on a synchronized context a parameter left out of a later apply is removed. Unknown names, an empty list, and a selected group that stages none of the names raise ``ValueError`` before anything is applied.
- **nipyapi ci apply_parameter_provider**: new CI command that fetches and applies a parameter provider, optionally limited to named groups and parameters, and can connect the applied context to a process group with ``connect_parameter_provider_group`` aliases.
- **utils.parse_json()**: parses a CLI or environment argument given as JSON and checks its type. ``nipyapi ci configure_params``, ``configure_inherited_params`` and ``apply_parameter_provider`` use it. The error messages of ``configure_params`` and ``configure_inherited_params`` are unchanged.

**Bug Fixes**

- **ci.cleanup(delete_orphaned_contexts=True)**: a context inherited by another orphaned context could be attempted first, rejected by NiFi with ``409 Conflict``, logged as a warning and left behind. Contexts are now deleted inheritors first.

**Breaking Changes**

- **Python 3.9 and 3.10 are no longer supported.** Both have reached end of life upstream. NiPyAPI now requires Python 3.11 or later and is tested on 3.11 to 3.15. Users on 3.9 or 3.10 should stay on NiPyAPI 1.8.x.
- Raised the minimum ``urllib3`` to 2.8.0 and ``requests`` to 2.33.0, the first releases that fix their open security advisories.

**Supported Versions**

- Bumped the supported and tested NiFi/Registry version from 2.12.0 to 2.13.0 and regenerated the NiFi and Registry API clients against the 2.13.0 OpenAPI specification. New operations are getting and exporting a process group inside a connector's managed flow, and stopping the source components of a process group.
- Three generated models are removed because the 2.13.0 specification no longer defines them: ``nipyapi.nifi.models.StreamingOutput``, ``nipyapi.registry.models.Link`` and ``nipyapi.registry.models.UriBuilder``. Registry link fields now use typed link models such as ``BucketLink``. No ``nipyapi`` helper used the removed models; code that imports them directly needs updating.

**Infrastructure**

- Raised the minimum ``certifi`` to 2026.10.19 so installs pick up a current CA bundle, and updated the development lockfile (``virtualenv`` 21.14.9).
- Generated client files no longer carry the OpenAPI spec version in their header, so a NiFi version bump only changes the files whose API changed. The version is still reported by the generated ``configuration.py``.

1.8.1 (2026-10-24)
-------------------

| Bug fixes for stateless process groups in parameter provider fetch/apply and for ``verify_config`` port results

**Bug Fixes**

- **AffectedComponentEntity**: Added ``STATELESS_GROUP`` to the ``reference_type`` allowed values (`#419 <https://github.com/Chaffelson/nipyapi/issues/419>`_). NiFi returns it for components in stateless process groups, but the NiFi 2.12.0 OpenAPI spec omits it from the entity (`NIFI-16464 <https://issues.apache.org/jira/browse/NIFI-16464>`_), so fetching or applying a parameter provider on a flow with stateless groups raised ``ValueError`` during deserialization. A spec augmentation mirrors the ``AffectedComponentDTO`` enum into the entity until the client is regenerated from a NiFi release that includes the upstream fix.
- **verify_config()**: Port failures in ``port_results`` now use the same ``{"step", "explanation"}`` shape as controller and processor failures (`#418 <https://github.com/Chaffelson/nipyapi/issues/418>`_). Previously each port failure was a plain string. Callers that read the port strings directly should read ``explanation`` instead.

1.8.0 (2026-10-22)
-------------------

| NiFi 2.12.0 support, parameter provider helpers and behaviour fixes

**Behaviour Changes**

This is a minor release: no public function was removed or had its signature changed, but the following existing functions now behave differently. Review callers of ``get_process_group`` in particular.

- **get_process_group** (high-traffic): a lookup by an ID that does not exist now returns ``None`` instead of raising ``ValueError("Unable to locate group ...")``. Code that caught ``ValueError`` to detect a missing group should check for ``None`` instead. Other API errors still raise ``ValueError``, and lookups by name are unchanged. The ``nipyapi.ci`` commands report a missing group as ``Process group not found: <id>``. See Bug Fixes.
- **Parameter context updates**: ``update_parameter_context``, and the helpers that call it (``rename_parameter_context``, ``upsert_parameter_to_context``, ``delete_parameter_from_context`` and ``update_parameter_in_context``), now raise ``ValueError`` when the update request completes with a ``failureReason``. Previously the failure was ignored and the re-read context was returned as if the update had succeeded.
- **verify_controller and verify_processor**: a verification request that completes with a ``failureReason`` now raises ``ValueError``. A timeout or interruption no longer sends a DELETE that would cancel the server-side request, and an error deleting a completed request now propagates instead of being logged and ignored. Individual ``FAILED`` verification results are still returned as data.
- **ensure_management_controller**: now matches controller-level services only, and raises ``ValueError`` if several share the requested name. Previously a process-group service with the same name could be found and reconfigured. See Bug Fixes.
- **ParameterGroupConfigurationEntity**: ``parameter_sensitivities`` now validates its values rather than its keys and accepts ``None``, so parameter provider responses deserialize. See Bug Fixes.

Wait timings, return types of existing functions and behaviour against supported NiFi 2.x servers are otherwise unchanged.

**Deprecations**

- **Python 3.9**: support is deprecated and will be removed in an upcoming release. Python 3.9 reached end of life in October 2025, and ``actions/setup-python`` publishes no Python 3.9 build for the Ubuntu 26.04 runner image, so CI is pinned to ``ubuntu-24.04`` for this release. 1.8.0 is still tested on Python 3.9; plan to move to Python 3.10 or later.

**Supported Versions**

- Bumped the supported and tested NiFi/Registry version from 2.10.0 to 2.12.0 and regenerated the NiFi and Registry API clients against the 2.12.0 OpenAPI specification. The change to the generated surface is additive: no API methods or models were removed or renamed. New operations include connector migration and backlog requests, processor backlog requests, and versioned flow rebase.
- The seeded test flows in the companion ``nipyapi-actions`` repository were updated to NiFi 2.12.0 component bundles. A flow saved on an older NiFi version reports an environmental "Component Bundle Changed" local modification when deployed to a newer one.

**Bug Fixes**

- **get_process_group**: a lookup by an ID that does not exist raised ``ValueError`` ("Unable to locate group ...") instead of returning ``None`` as its 404 handler intends, unlike ``get_processor`` and ``get_parameter_context``. It now returns ``None``; other API errors still raise ``ValueError``. The ``nipyapi.ci`` commands already handled ``None``, so their missing-group error is now ``Process group not found: <id>``.
- **ensure_management_controller**: the lookup by name also matched process-group services, so an existing process-group service with the same name could be reconfigured and enabled instead of a controller-level one being created. It now matches controller-level services only, and raises ``ValueError`` if several share the name.
- **Parameter provider models**: ``ParameterGroupConfigurationEntity.parameter_sensitivities`` validated its map keys (parameter names) against the ``SENSITIVE``/``NON_SENSITIVE`` enum instead of its values, so parameter provider fetch and apply responses could not be deserialized. Values are now validated, and ``None`` (staged on the first fetch of a new group) is accepted.

**Parameter Providers and Contexts**

- Added provider discovery, type lookup, property updates, fetch, apply, and combined fetch/apply helpers to ``nipyapi.parameters``. Apply retains staged sensitivity and ``synchronized`` choices unless overridden, and defaults unset choices to sensitive and synchronized, matching NiFi. Unknown parameter names in ``sensitivities`` raise ``ValueError``, and an apply with no synchronized groups logs a warning. The combined helper accepts the same override arguments.
- Added ordered context inheritance updates, process-group bound-context lookup, and local sensitive aliases to parameters in provider-created contexts. Connecting keeps an already inherited source in place unless a higher-precedence context shadows a mapped name, rejects non-sensitive source parameters, and keeps descriptions of overwritten aliases. New asynchronous helpers return the completed request DTO, including affected components. Existing context-update return types are unchanged.
- Standardized provider apply, context update and processor/controller verification on ``utils.wait_for_request``: completed requests are deleted, including failed ones, and an unfinished request is never cancelled implicitly. If a request fails and its cleanup also fails, the request failure is raised. See Behaviour Changes.
- Added ``canvas.list_all_management_controllers()`` and ``canvas.get_management_controller()`` for controller-level services without process-group-scoped results.

**Maintenance**

- Corrected the ``canvas.get_controller()`` docstring: ``bool_response=True`` returns ``False`` only when the API call fails (for example a missing ID); a name with no match returns ``None``. Behaviour is unchanged.
- Build targets no longer delete test certificates or coverage reports: ``make dist``, ``wheel``, ``sdist`` and ``install`` now clean only build output, and ``make check-dist`` and ``make test-dist`` reuse an existing build rather than rebuilding it. Certificates are removed only by the new ``make clean-certs`` or by ``make clean-all``.
- CI: the job that runs ``make test-dist`` now checks out full history and tags, so the test wheel carries the real version instead of the ``0.0.1.dev1+unknown`` that setuptools-scm falls back to in a shallow clone. ``make test-dist`` now fails on such a fallback version. The workflow actions move to their current Node 24 releases (checkout v7, setup-python v7, codecov v7, setup-buildx v4), and jobs are pinned to ``ubuntu-24.04``, because setup-python publishes no Python 3.9 build for the Ubuntu 26.04 image that ``ubuntu-latest`` is moving to. The workflow now limits its ``GITHUB_TOKEN`` to read-only repository contents.

- Removed version guards and branches for NiFi releases older than 2.0, which nipyapi 1.x does not support. Parameter functions no longer make an extra ``/flow/about`` request on each call. ``canvas.list_all_processors``, ``canvas.list_all_controllers`` and ``nifi_registry.save_flow_ver`` now always use the 2.x API path they already took on supported servers.

**Generated Clients**

- **Configuration.client_side_validation**: New flag (default ``True``) on the NiFi and Registry ``Configuration`` objects. Setting it to ``False`` disables enum validation in generated models, for use against servers that return values the generated enums do not list yet.

1.7.0 (2026-07-18)
-------------------

| NiFi 2.10.0 support and Azure DevOps Flow Registry Client integration

**Supported Versions**

- Bumped the supported and tested NiFi/Registry version from 2.7.2 to 2.10.0 and regenerated the NiFi and Registry API clients against the 2.10.0 OpenAPI specification. New Connectors API operations introduced ``operationId`` collisions in the generated clients; the affected hand-written call sites were updated accordingly (for example ``get_flow1``, ``create_asset1``, ``get_assets1``, and the renumbered ``update_run_status`` variants).

**Registry Client**

- **ensure_azuredevops_registry()**: New ``nipyapi.versioning`` function to create or update an Azure DevOps Flow Registry Client. Unlike GitHub and GitLab (which use a personal access token), Azure DevOps authenticates with a service principal via OAuth2 client credentials, so the client is provisioned with the supporting management controller services.

**Canvas Module**

- **create_management_controller()** / **ensure_management_controller()**: New functions for controller-level (management) Controller Services — the kind referenced by Flow Registry Clients, which live at the Controller Settings level rather than inside a Process Group. ``ensure_management_controller`` is idempotent by name and validates supplied properties against the service's property descriptors.

**CI Module**

- **ensure_registry()**: Now accepts ``provider=azuredevops`` in addition to ``github`` and ``gitlab``. Azure DevOps organization, project, repository, and service-principal credentials are read from arguments or the corresponding ``NIFI_ADO_*`` environment variables.

**CLI**

- **Azure Pipelines output**: The CLI now auto-detects Azure Pipelines (via the ``TF_BUILD`` environment variable) and emits ``##vso[task.setvariable]`` logging commands so operation results round-trip as pipeline output variables. Can be forced with ``NIFI_OUTPUT_FORMAT=azurepipelines``.

**Documentation**

- Added Azure DevOps / Azure Pipelines coverage to the CI operations guide (``docs/ci.rst``), the CLI output-format reference (``docs/cli.rst``), and the project README. See the companion ``nipyapi-actions`` repository for a complete Azure Pipelines example.

1.6.0 (2026-06-21)
-------------------

| Port status visibility and consistent component recursion for CI functions

**Bug Fixes**

- **get_status()**: Processor counts (``running_processors``, ``invalid_processors``, etc.) are now derived from actual processor enumeration rather than the Process Group's aggregate component counts. Previously these counts included all component types (ports, etc.), so invalid output ports were mis-reported as invalid processors.
- **verify_config()**: Controller service verification now recurses into descendant Process Groups (``descendants=True``), consistent with processor and port verification. Ancestor-inherited services remain excluded. Previously controllers in child PGs were not verified, so a broken controller in a sub-flow could pass CI.

**CI Module**

- **get_status()**: Now reports input and output port counts: ``total_input_ports``, ``running_input_ports``, ``stopped_input_ports``, ``invalid_input_ports`` and the equivalent ``_output_ports`` fields. Invalid ports (e.g. an output port with no outgoing connection) are a real operational problem that was previously invisible to status checks. These are additive fields; existing output is unchanged.
- **verify_config()**: New ``verify_ports`` parameter (default ``True``) adds input/output port validation. Ports with validation errors now appear in a new ``port_results`` key and cause verification to fail.

**Canvas Module**

- **list_invalid_ports()**: New function, parallel to ``list_invalid_processors``, returning input/output ports with validation errors across a Process Group and its descendants.

**Documentation**

- **Release process**: Reworked the developer release guide (``docs/devnotes.rst``) into separate Patch and Full release workflows, following a "tag locally, build, verify, then push" principle to avoid force pushes when a built distribution is wrong.

1.5.1 (2026-06-02)
-------------------

| Bug fixes for controller service verification scope and NiFi 2.x reference type handling

**Bug Fixes**

- **verify_config()**: Controller service verification is now scoped strictly to the target Process Group. Previously, controller services inherited from ancestor/parent PGs (up to root) were included in verification results because NiFi's REST API returns ancestor services by default. A broken controller on root or a sibling flow could cause CI verification to fail for an unrelated child flow.
- **ControllerServiceReferencingComponentDTO**: Added ``ParameterProvider`` and ``FlowAnalysisRule`` to the ``reference_type`` allowed values. NiFi 2.x returns these types when a ParameterProvider or FlowAnalysisRule references a ControllerService, which previously caused a ``ValueError`` during deserialization.

**Canvas Module**

- **list_all_controllers()**: Added ``include_ancestors`` keyword argument (default ``True`` to preserve existing behaviour). Pass ``include_ancestors=False`` to exclude controller services inherited from parent/ancestor Process Groups.

1.5.0 (2026-01-25)
-------------------

| Property configuration helpers and multi-asset parameter support

**Canvas Module**

- **prepare_processor_config()**: New helper to validate property keys against processor descriptors before setting. Prevents accidental creation of dynamic properties by requiring explicit ``allow_dynamic=True`` for non-static properties.
- **prepare_controller_config()**: Same validation for controller services - validates property keys exist in descriptors before setting.
- **update_controller()**: Added error recovery when ``auto_disable=True`` - if update fails after disabling, attempts to re-enable controller before raising exception.
- **Deterministic error messages**: Property validation errors now use sorted keys for consistent, diff-friendly output.

**Parameters Module**

- **prepare_parameter_with_asset()**: Enhanced to support multiple assets via new ``assets`` parameter. Pass a list of asset dicts to link multiple files (e.g., JMS client JARs) to a single parameter. Backwards compatible - existing single-asset usage unchanged.

**CLI Improvements**

- **PAGER handling**: CLI now only sets ``PAGER=cat`` when help is requested or in non-interactive/CI environments, preserving user's pager preference for normal interactive use.

1.4.1 (2026-01-20)
-------------------

| Bug fix for verify_config processor scope

**Bug Fixes**

- **verify_config()**: Now correctly checks processors in child process groups, not just the immediate process group.

1.4.0 (2026-01-15)
-------------------

| CLI exit codes, bulletins descendants, batch parameter updates, and throughput stats

**CLI Improvements**

- **Standardized error exit codes**: CLI now exits with code 1 when result contains ``error`` or ``errors`` key, enabling scripts to reliably detect operational failures (not just exceptions)
- **Error field convention**: CI functions now include ``error`` key for failures - documented convention for custom CI functions

**Bulletins Module**

- **get_bulletin_board()**: New ``descendants=True`` parameter to include bulletins from child process groups (default behavior matches processor/controller scope)

**Canvas Module**

- **list_all_controllers()**: Added ``greedy`` and ``identifier_type`` parameters for flexible process group resolution - now accepts ID, name, or ProcessGroupEntity

**CI Module Enhancements**

- **get_status()**: Added throughput stats (``flowfiles_in/out``, ``bytes_in/out``, ``bytes_read/written``) and fixed bulletin collection to use descendants
- **configure_inherited_params()**: Batched parameter updates to reduce cycle overhead - all parameters per context now updated in single API call instead of one-by-one
- **cleanup()**: Changed ``message`` key to ``error`` for failure responses (CLI exit code support)
- **verify_config()**: Added ``error`` key with failed component names when verification fails

**Parameters Module**

- **prepare_parameter()**: Clarified value semantics - omitting ``value`` preserves existing, ``value=None`` explicitly unsets, ``value=""`` sets empty string
- **list_orphaned_contexts()**: New function to find parameter contexts not bound to any process groups
- **rename_parameter_context()**: New function to rename a parameter context

**Layout Module**

- **PORT_QUEUE_BOX_WIDTH**: New constant (240px) documenting port-to-port connection queue box width

**Bug Fixes**

- Fixed parameter value removal to correctly handle ``value=None`` vs omitted value
- Fixed bulletin board to include controller service bulletins via group_id regex pattern

**Documentation**

- CLI error handling guide with exit code convention
- CI error field convention for function authors

1.3.0 (2026-01-08)
-------------------

| Entity resolution and scheduling improvements - Consistent API patterns across canvas, versioning, and parameters modules

**Entity Resolution** (``nipyapi.utils``)

- **resolve_entity()**: New utility for consistent entity resolution - accepts object, ID, or name across 31 refactored functions
- **resolve_schedule_state()**: Standardized bool/string to state normalization for scheduling functions
- **parse_bool()**: Extracted utility for CLI boolean parameter handling (fixes ``--flag=false`` being truthy)

**Canvas Module Enhancements**

- **Port scheduling**: New ``get_port()`` and ``schedule_port()`` functions for input/output port management
- **String state scheduling**: ``schedule_controller()`` and ``schedule_all_controllers()`` now accept string states ('ENABLED', 'DISABLED') in addition to bool
- **INVALID controller fix**: ``schedule_all_controllers()`` now correctly skips INVALID controllers when enabling, avoiding 30-second timeouts
- **create_controller()**: Fixed to set component name in initial creation request (was returning stale object)
- **Flexible entity input**: 17 canvas functions now accept object, ID, or name via ``resolve_entity()``
- **get_controller()**: Added ``greedy`` parameter for name matching control
- **Optional location**: ``create_process_group()`` and ``create_funnel()`` no longer require location parameter

**Versioning Module Enhancements**

- **Flexible entity input**: 9 versioning functions now accept object, ID, or name via ``resolve_entity()``

**Parameters Module Enhancements**

- **Flexible entity input**: 5 parameters functions now accept object, ID, or name via ``resolve_entity()``

**Deprecations**

- Removed deprecated ``get_variable_registry()`` and ``update_variable_registry()`` (use parameter contexts)

**Breaking Changes**

- Invalid ``scheduled`` values now raise ``ValueError`` instead of ``AssertionError`` (more appropriate exception type)

**Infrastructure**

- Consolidated ``_run_verification_request()`` helper for controller verification pattern
- Added ``PortEntity`` to ``config.py`` registered_filters for ``filter_obj`` support
- Updated contributing guide with CLI boolean parameter handling examples

1.2.0 (2025-12-31)
-------------------

| CLI and CI/CD automation release - Command-line interface for shell scripting and pipeline integration (tested against NiFi 2.7.2)

**Command-Line Interface**

- **Optional CLI install** (``pip install nipyapi[cli]``): Shell access to all nipyapi modules via Google Fire
- JSON output by default with automatic CI platform detection (GitHub Actions, GitLab CI)
- Profile selection via ``--profile`` flag or environment variables
- ``--version`` flag and verbosity controls (``-v``, ``-vv``, ``-vvv``)

**CI Operations Module** (``nipyapi.ci``)

- **26 automation-focused commands** for flow deployment pipelines:
    - ``verify_config``, ``ensure_registry``, ``deploy_flow``, ``start_flow``, ``stop_flow``
    - ``list_flows``, ``list_registry_flows``, ``get_status``, ``get_flow_versions``
    - ``commit_flow``, ``detach_flow``, ``get_flow_diff``, ``revert_flow``, ``change_flow_version``
    - ``configure_params``, ``configure_inherited_params``, ``export_parameters``, ``upload_asset``
    - ``export_flow_definition``, ``import_flow_definition``, ``cleanup``, ``purge_flowfiles``
    - ``list_nars``, ``upload_nar``, ``delete_nar``, ``resolve_git_ref``

**New Modules**

- **nipyapi.bulletins**: Bulletin retrieval with filtering; ``clear_all_bulletins`` for NiFi 2.7.0+
- **nipyapi.extensions**: NAR management, Python processor lifecycle, bundle version switching
- **nipyapi.layout**: Canvas positioning with ``below()``, ``fork()``, automatic flow layout, grid alignment
- **nipyapi.nifi_registry**: NiFi Registry operations extracted from versioning module

**Canvas Module Enhancements**

- FlowFile inspection: ``list_flowfiles``, ``get_flowfile_details``, ``get_flowfile_content``, ``peek_flowfiles``
- Component state: ``get_processor_state``, ``clear_processor_state``, ``get_controller_state``, ``clear_controller_state``
- ``schedule_processor`` now supports ``RUN_ONCE`` and ``DISABLED`` states
- ``schedule_all_controllers`` now waits for target state
- ``get_processor_docs``, ``get_controller_service_docs`` for processor discovery
- ``get_flow_components`` returns connected subgraph for flow analysis

**Parameters Module Enhancements**

- ``get_parameter_context_hierarchy`` with ``include_bindings`` and ``include_parameters`` options

**Utilities Enhancements**

- ``fs_write`` supports ``binary=True`` for raw byte content
- ``is_uuid`` for UUID format detection
- ``format_timestamp`` for NiFi-compatible timestamps

**Documentation**

- CLI reference (``docs/cli.rst``)
- CI operations guide with examples (``docs/ci.rst``)
- NAR management guide (``docs/extensions.rst``)

**Infrastructure**

- Updated NiFi and Registry API clients to 2.7.2
- New NiFi 2.7.2 API features: bulletin stack traces, listen ports, clear bulletins
- Simplified ``revert_flow_ver()`` using VCI process_group_revision

1.1.0 (2025-12-04)
-------------------

| GitHub CI/CD Integration - Native support for NiFi's GitHub Flow Registry Client

**GitHub Flow Registry Support**

- **Git-specific versioning helpers**: New functions to work with NiFi's native GitHub Flow Registry Client
    - ``list_git_registry_buckets``: List buckets (folders) in a Git-backed registry
    - ``get_git_registry_bucket``: Get a specific bucket by name
    - ``list_git_registry_flows``: List flows in a bucket
    - ``get_git_registry_flow``: Get a specific flow by name
    - ``list_git_registry_flow_versions``: List all versions (commits) of a flow
    - ``deploy_git_registry_flow``: Deploy a versioned flow from GitHub to the NiFi canvas
    - ``update_git_flow_ver``: Change version of an already-deployed Git-registry flow
- **Registry client management**: ``ensure_registry_client`` and ``update_registry_client`` for idempotent registry configuration
- **Enhanced revert**: ``revert_flow_ver`` now accepts ``wait=True`` parameter for synchronous operation

**Profile System Enhancements**

- **"env" profile for CI/CD**: New special profile name that configures nipyapi entirely from environment variables
    - No profiles file required - ideal for GitHub Actions, containers, and CI/CD pipelines
    - Uses ``nipyapi.profiles.switch('env')`` to activate
    - All standard environment variable mappings (``NIFI_API_ENDPOINT``, ``NIFI_USERNAME``, etc.) apply

**Controller Service Management**

- **Bulk controller service operations**: ``schedule_all_controllers(pg_id, scheduled)`` to enable/disable all controller services in a process group
    - Uses NiFi's native bulk activation API
    - Handles all descendant controller services automatically
    - Simplifies flow start/stop operations in CI/CD workflows

**Bug Fixes**

- Fixed ``test_create_controller`` leaving orphaned ADLS controller services after test runs
- Improved test cleanup fixtures for better isolation
- Fixed version sorting in ``deploy_git_registry_flow`` to correctly identify latest version

**Infrastructure**

- Updated ``pylintrc`` for pylint 3.x compatibility
- Increased module line limit for versioning.py to accommodate new functions
- Added comprehensive test fixtures for Git registry integration testing

**Related Projects**

- **nipyapi-actions**: Companion GitHub Action for NiFi CI/CD workflows (https://github.com/Chaffelson/nipyapi-actions)

1.0.1 (2025-11-10)
-------------------

| Infrastructure and documentation fixes for post-1.0 release.

**Infrastructure Fixes**

- **ReadTheDocs configuration**: Fixed ``.readthedocs.yaml`` to properly install package with ``docs`` extras, ensuring ``setuptools-scm`` is available for dynamic version detection. Stable docs now display correct version instead of 0.19.
- **Pylint 3.x compatibility**: Updated ``pylintrc`` with ``ignore-paths`` regex patterns to properly exclude generated code directories (``nipyapi/nifi/``, ``nipyapi/registry/``, ``_version.py``) in CI environments using pylint 3.x.
- **CI workflow optimization**: Reordered GitHub Actions steps to upload coverage reports before ``make test-dist`` runs, preventing ``make clean`` from deleting ``coverage.xml`` before codecov upload.

**Documentation Updates**

- **Branch references**: Updated all documentation links from ``NiFi2x`` development branch to ``main`` default branch (README badges, contribution guide links, Sphinx source code references).
- **LICENSE**: Added full Apache 2.0 license text to repository root.
- **Development workflow**: Added ``.cursor/`` to ``.gitignore`` for IDE-specific files.

**Notes**

- No functional changes to the nipyapi client library.
- All changes are infrastructure, tooling, and documentation improvements.

1.0.0 (2025-09-28)
-------------------

| Major migration to Apache NiFi/Registry 2.x (tested against 2.5.0). Drops 1.x support on main.

**Breaking Changes - Action Required**

- **Function renaming**: Upstream API specification changes result in operation IDs now using suffixed names (e.g., ``update_run_status1``) and some other functions are also renamed
- **Authentication and configuration overhaul**: Significant changes to align with modern API standards and upstream API changes
- **Users must review and update authentication patterns** - legacy configuration methods will be different

**Profile Management System**

- **Extensible file format** (YAML/JSON) with **environment variable overrides** and **sane defaults** - familiar workflow like AWS CLI
- Intelligent authentication method detection: OIDC, mTLS, and Basic authentication based on available configuration parameters
- Built-in profiles for common deployment patterns: ``single-user``, ``secure-ldap``, ``secure-mtls``, ``secure-oidc``
- 15+ configurable parameters (URLs, credentials, certificates, SSL settings) with ``NIPYAPI_PROFILE`` environment variable
- Profile switching with ``nipyapi.profiles.switch()`` configures endpoints, authentication, and SSL settings in single function call

**Automated Development Workflow**

- **Comprehensive Makefile targets** for all key development and release processes
- **End-to-end automation**: entire client generation and testing sequence from test certificates to final integration tests
- **GitHub Actions CI** with full Docker NiFi integration tests and coverage reporting
- Smart certificate regeneration and optimized rebuild flows to avoid unnecessary infrastructure cycling

**Quick Start and Migration Tools**

- **Sandbox Docker environment** for testing different authentication mechanisms with ``make sandbox`` target
- **FDLC example retained** and modernized to demonstrate proper multi-environment workflows (single-user dev, secure-ldap prod)
- **Comprehensive migration guide** (``docs/migration.rst``) for upgrading from NiPyAPI 0.x/NiFi 1.x to 1.x/2.x

**Core Technical Improvements**

- **Documentation system rebuild**: Complete Sphinx overhaul with individual pages for all Core client, NiFi APIs and Registry APIs - with a flat API structure with optimal navigation
- **Test coverage expansion**: Comprehensive test suite with profile-driven automation rather than manual reconfiguration
- **Pre-commit checks**: Automated code quality with trailing whitespace, debug statements, flake8, and pylint hooks
- **Modern dependency management**: Migrated to ``python -m build``, replaced ruamel.yaml with PyYAML, explicit urllib3/certifi/requests inclusion
- **Enhanced documentation**: Direct GitHub source code links with line-level precision, standardized docstrings throughout generated clients
- **Profile-driven testing**: Deprecated complex tox regression suite in favor of spec-driven single version testing
- **Legacy pruning**: Removed Python 2.7 and NiFi 1.x references, deprecated template-era dependencies (lxml, xmltodict)
- **Codecov migration**: Switched from Coveralls with pytest-cov integration and build process automation
- **Enhanced convenience functions**: Improved ``set_endpoint`` and various ``ensure_*`` object functions
- **Certificate handling improvements**: Resolved user complexity with automatic CA certificate setup and validation
- **Extensive authentication documentation**: OIDC setup instructions, Safari keychain guidance, development vs production practices
- **API augmentation system**: Client build-time patching for upstream API issues (currently: enum handling and missing security schemes)

0.22.0 (2025-03-25)
--------------------

| Updated low level clients for NiFi & Registry 1.28.1 release
| Updates to supported Python versions, handing Template deprecation in NiFi-2.x, and Windows development support
| Add support for mTLS for Nifi and Registry

0.21.0 (2024-07-14)
-------------------

| Updated client for NiFi & Registry 1.27.0 release

* Fix API model generator by @michaelarnauts in https://github.com/Chaffelson/nipyapi/pull/356
* issue-360: handle -9 error messages better by @ottobackwards in https://github.com/Chaffelson/nipyapi/pull/361
* Handle plain text response types so json values are correctly returned by @michaelarnauts in https://github.com/Chaffelson/nipyapi/pull/358
* update clients to 1.27.0 by @Chaffelson in https://github.com/Chaffelson/nipyapi/pull/365
* Simplified the use of setattr in recurse_flow, flatten, and list_all_by_kind methods in nipyapi/canvas.py.
* Added support for key_password in the Configuration class and its usage in nipyapi/nifi/rest.py and nipyapi/registry/rest.py.
* Fixed the method to retrieve HTTP headers in nipyapi/nifi/rest.py and nipyapi/registry/rest.py.
* Fixed issue #326 where the latest flow version was not being deployed by default
* Updated pylintrc to match more modern python standards
* Fixes nipyapi.nifi.ProcessGroupsApi.upload_process_group_with_http_info() incomplete #310
* VersionedReportingTask added with appropriate functions
* Move docker requirement to extras to avoid dependency install during standard usage
* Set latest python3 version to 3.12
* Deprecate usage of py.test in favour of newer pytest.
* Update readme

0.20.0 (2024-04-14)
-------------------

| Updated client for NiFi & Registry 1.23.2 release

* Fix ruamel.yaml finally deprecating safe_loader
* Hexoplon added ReportingTaskEntity to registered filters
* ottobackwards fixed the root logger being setup by the libary
* Generally updated test setup and several updated libraries complaining since last release

0.19.1 (2022-08-08)
-------------------

| Updated client for NiFi & Registry 1.17.0 release

* Update docker resources to the latest 1.17 container image
* Fix issue in docker volume mounts where certificates were not readable in new versions of Docker
* Fix issue in test_get_processor_type where new Twitter processor broke existing logic assumptions
* Update readme to note issues with Python 3.10 and removing reference to python 3.5 testing

0.19.0 (2022-05-13)
-------------------

| Updated client for NiFi & Registry 1.16.0 release

* Modify utils.check_version to accept a default version to check against, and remove nested error when version check fails as it is overzealous
* Update test file paths in test_utils in case someone runs tests as root which actually can write to fake devices and therefore break the tests
* Added pylint exclusions for known but unimportant complaints
* Added workaround for NiFi 9470 by providing default inherited_parameter_contexts per advice from Chris Sampson in NiPyAPI Issue #305
* Updated NiFi and Registry versions in Docker compose configs to use latest 1.16.1 builds


0.18.0 (2021-11-29)
-------------------

| Updated client for NiFi & Registry 1.15.0 release

* Moved testing to secured single user by default for NiFi
* Consolidated clients to the 1.15.0 release version for both NiFi and Registry
* Updated logic to support changed working modes in tests
* Corrected minor functional issues for 1.15 in login handling, SSL certs, Parameter Updates and Testing
* Backwards compatibility and Regression tested as requiring no breaking changes

0.17.1 (2021-10-21)
-------------------

| Added gzip as default request header (PR from rsaggino)
| Update ruamel.yaml to 0.17.16
| Update file read/write to explicitly handle encoding, default to UTF8, configurable in nipyapi.config
| Linting and style changes to update to Python 3.9 standards, except where it would break backwards compatibility to Python 2.7
| Test support for Amazon Linux 2, mostly better error handling for filesystem responses

0.17.0 (2021-10-13)
-------------------

| Updated NiFi version and client to 1.13.2
| Updated NiFi-Registry version and client to 0.8.0

* Note that these are the last versions where NiFi and NiFi-Registry are separate codebases

0.16.3 (2021-10-11)
-------------------

| Removed force reset of configuration.password and configuration.username to empty string. This was not increasing security, and was causing unexpected errors for users connecting to multiple services in a single script.
| Add greedy control to versioning.get_registry_bucket and versioning.get_flow_in_bucket to avoid undesirable partial string match.

* Update readme to reflect switch from 'master' branch naming to 'main'.
* Update tox to pin testing to Python 3.8, as Python 3.9 is producing unexpected and unrelated SSL failures
* Minor lint formatting improvements

0.16.2 (2021-02-10)
-------------------

| NOTE: If you are using secured Registry, this release will enforce access controls for the swagger interface which is used to determine which version of Registry is connected in order to correctly provide features - you may have to update your authorizations

* Update requirements.txt to unpin future and lxml
* Update lxml to 4.6.2 or newer to resolve vulnerability
* Pin watchdog to <1.0.0 per their docs to maintain Python2.7 compatibility
* Revert 0.14.3 changes to Authentication handling which introduced basicAuth support but resulted in some NiFi connections appearing incorrectly as Anonymous
* Added simpler basicAuth control to force it via a config switch without changing tokenAuth and other Authorization header behavior during normal usage
* nipyapi.config.global_force_basic_auth is now available for use for this purpose
* Secured Registry users will now require the authorization policy to retrieve the swagger so we may use it to validate which version of
* Registry is in use for feature enablement
* Moved all Security controls in config.py to a common area at the foot of the file
* Removed auth_type from security.service_login as it is now redundant
* Added controls to handle certificate checking behavior which has become more strict in recently versions of Python3, ssl_verify and check_hostname are now handled
* security.set_service_auth_token now has an explicit flag for ssl host checking as well
* Fix oversight where improved model serialisation logic was not correctly applied to Registry
* Removed unusused parameter refresh from parameters.update_parameter_context
* Reduced unecessary complexity in utils.dump with no change in functionality
* Updated client gen mustache templates to reflect refactored security and api client code
* Minor linting and docstring and codestyle improvements
* Set pyUp to ignore Watchdog as it must stay between versions to statisfy py2 and py3 compatibility
* If Client is not instantiated, optimistically instantiate for version checking
* add socks proxy support


0.15.0 (2020-11-06)
-------------------

| Updated NiFi client and helpers to 1.12.1, Registry client to 0.7.0
| Release to include new fixes and features in baseline, work continues on improving different Authentication methods


* Added new Parameter contexts API to docs
* Resolved bug where funnel position did not honour requested location (thanks @geocali)
* Fixed issue where users expected exact search by default but some functions were silently using greedy search (thanks @razdob15)
* Change deploy_template to use floats for deployment instead of int (thanks @bgeisberger)
* Fixed creation of empty user groups (thanks @razdob15)

0.14.0 (2019-11-06)
-------------------

| Updated NiFi client and helpers to 1.10.0


0.13.3 (2019-10-09)
-------------------

| Updated NiFi-Registry client for 0.5.0
| Several Issues closed as bugfixes
| Many canvas operations sped-up through refactoring of recursive code to fast iterators


0.13.0 (2019-04-22)
-------------------

| Updated NiFi client for 1.9.1
| Major rework of security.py to handle TLS and BasicAuth scenarios
| Major rework for test_security.py to cover Issues and common use cases
| Update 'set_endpoint' to easily handle TLS and BasicAuth scenarios if https is set

* Add default BasicAuth params to config
* Add default 'safe chars' to config for URL encoding bypass where '/' is in a string
* Add 'bypass_slash_encoding' to utils.py to simplify conditionally allowing '/' in a string
* Update Docker compose files for Secure and tox-full environments to latest NiFi versions
* Add global test controls to top of conftest for default, security, and regression test modes
* Add fixtures to conftest for user and usergroup testing in secure scenarios
* Update fixtures to better handle mixed secure and insecure test environments


0.12.0 (2018-12-20)
-------------------

| Updated NiFi client for 1.8.0
| Updated NiFi-Registry client for 0.3.0
| Added Controller Service Management (experimental)
| Added Connections Management (experimental)
| New Project Logo! Kindly provided by KDoran
| Fixed several bugs around how the special root Process Group is handled when listing all Project Groups for various methods

* Various backwards compatibility improvements for handling calls going back to NiFi-1.1.2
* Various speedups for NiFi-1.7+ using descendants functionality to recurse the canvas
* Ability for various methods to specify a Process Group to use as the parent instead of always using root
* Better username/password handling in security.py and config.py
* Support for global ssl_verify squashing in config.py
* Added swagger for 1.8.0 to project resources against potential future validation requirements
* Added versioned deployment convenience functions for finding sensitive and invalid processors, should make it easier to update properties when importing to a new canvas
* Added summary options to several calls to return simple objects suitable for quick processing rather than full objects that need to be parsed
* Added utils.infer_object_label_from_class to make it easier to create connections between objects
* Updated compound methods like delete_process_group to also handle connections and controllers elegantly if requested
* Various codestyle and testing improvements



0.11.0 (2018-10-12)
-------------------

| Added steps to fdlc demo to show sensitive and invalid processor testing and behavior during deployment
| Added list_sensitive_processors and list_invalid_processors to nipyapi.canvas
| Added simple caching capability for certain calls to nipyapi.config
| Added placeholder tests for new functionality against next refactoring and integration run
| Missing assertion test in get_process_group_status
| deprecated use of tests_require setup.py as current best-practice
| Update ruamel.yaml to support Python 3.7 with passing tests
| Added test for docker image already present to avoid excessive downloading
| Added option to recurse from a given pg_id, rather than always from root, to several canvas functions
| Added default verify_ssl and ssl error squashing to config for user convenience
| Added filter option to specify whether exact or greedy matching should be used, still greedy by default
| Added hard logout when changing endpoint to ensure tokens are refreshed
| Updated tests
| updating travis to build all branches
| Fix travis for Python 3.7 testing support
| Fix edge case in delete process group where templates stop the revision from being refreshed
| Fixed test case to decode string correctly in old python versions
| Fixed race condition in test where not all processors started before test executes
| bugfix for missing status value in Processor DTO
| Updating pylint to ignore import errors on standard packages
| added logging to docker image control
| Bump version: 0.10.3 → 0.11.0
| Install requirements reset

0.10.3 (2018-08-28)
-------------------

| Minor bugfix for versioning/deploy_flow_version to resolve additional edge case for version number type


0.10.2 (2018-08-27)
-------------------

| BugFix for Issue #66 in security/get_access_policy_for_resource where NiFi Api is not expecting a resource_id to be submitted

0.10.1 (2018-08-21)
-------------------

| Minor bugfix for versioning/deploy_flow_version where version number should be a str instead of int


0.10.0 (2018-08-03)
-------------------

| Updated NiFi client for 1.7.1 release
| Updated NiFi-Registry client for 0.2.0 release

**Key Changes**

* Reworked NiFi-Registry pytest setup to support multiple versions
* Changed schedule_processor to use component. rather than status. tests as they are more reliable
* Swtiched Docker configs to use explicit versions instead of latest for more consistent behavior across environents

**Version Changes**

* Deprecated testing against NiFi-1.5.0 due to host headers issue - recommend users to upgrade to at least NiFi-1.6.0
* Deprecated testing against NiFi-1.4.0 as superfluous
* Added testing for NiFi-1.7.1 and NiFi-Registry-0.2.0


0.9.1 (2018-05-18)
------------------

| Updated Demos for 0.9 release

**New Features**

* Added a new demo for Flow Development LifeCycle which illustrates the steps a user might automate to promote Versioned Flows between NiFi environments
* Check out nipyapi.demo.fdlc to see more details

0.9.0 (2018-05-16)
------------------

| Updated NiFi client to 1.6.0 release

**Potentially Breaking Changes**

*Users should check the updated documentation and ensure their tests pass as expected*

* Several NiFi client API calls were inconsistently CamelCase'd and have been renamed in the upstream NiFi release, I have honoured those changes in this release. If you use them please check your function names if you get an error

**New Features**

* Added functionality to Deploy a versioned flow to the canvas. This was an oversight from the 0.8.0 release. Function is creatively named ./versioning/deploy_flow_version

**Other Notes**

* Updated the Issue Template to also ask how urgent the problem is so we can priortise work
* Where possible we have switched to using the Apache maintained Docker containers rather than our own, there should be no impact to this unless you were relying on some edge part of our test compose files


0.8.0 (2018-03-06)
------------------

| Introducing Secured environment support, vastly expanded Versioning support including import/export.
| Fixed Templates, better documentation, more demos, and NiFi version backtesting.

**Potentially Breaking Changes**

*Users should check the updated documentation and ensure their tests pass as expected*

* Import/Export of Flow Versions was reworked significantly and renamed to correct bugs and remove coding complications and be generally more obvious in its behavior
* Template upload/download reworked significantly to remove direct reliance on requests and correct bugs in some environments
* Reworked many list/get functions to be more standardised as we stabilise the approaches to certain tasks. This should not change again in future
* Standardised bad user submission on AssertionError, bad API submission errors on ValueError, and general API errors on ApiException. This standard should flow forwards
* Switched ruamel.yaml from >15 to <15 as advised in the project documentation, as >15 is not considered production ready

**Known Issues**

* Python2 environments with older versions of openssl may run into errors like 'SSLV3_ALERT_HANDSHAKE_FAILURE' when working in secured environments. This is not a NiPyApi bug, it's a problem with py2/openssl which is fixed by either upgrading openssl or moving to Python3 like you know you should

**New Features**

* Added support for working with secured NiFi environments, contributed by KevDoran
    * Added demo compatibility between secured_connection and console to produce a rich secured and version-controlled demo environment
    * Added many secured environment convenience functions to security.py
    * Integrated tokenAuth support throughout the low-level clients
* Added simple Docker deployment support in utils module for test, demo, and development
* Standardised all documentation on more readable docstrings and rst templates across the entire codebase
* Significantly expanded versioning support, users should consult the refreshed documentation
* Added experimental support for cleaning queues, process_groups, and setting scheduling of various components
* Many calls now have an auto-refresh before action option to simplify applying changes
* Implemented short and long wait controls for relevant functions to allow more deterministic changes
* Implemented generic object-list-filtering-for-a-string-in-a-field for many response get/list types
* Standardised many responses to conform to a common response contract: None for none, object for single, and list-of-objects for many
* Implemented import/export to json/yaml in versioning
* Added regression/backtesting for many functions going back through major release versions to NiFi-1.1.2. More details will be obvious from reading tests/conftest.py
* Test suites now more reliably clean up after themselves when executed on long-running environments
* Apparently logging is popular, so standard Python logging is now included

**Other notes**

* Various low-level SDK bugfixes corrected in the swagger spec and updated in the provided client
* Enhanced Template and Flow Versioning to handle significantly more complex flows
* Significantly enhanced testing fixtures
* Refactored several common functions to utils.py, and moved several common configurations to config.py
* versioning.get_flow will now export the raw Registry object for convenience when serialising flows
* Significantly improved Py2/Py3 compatibility handling, and import management within the package
* Removed docs dependency on M2R by converting everything over to reStructuredText

0.7.0 (2018-01-30)
------------------

* Updated project to support NiFi-1.5.0 and NiFi-Registry-0.1.0
* Merged api clients into main codebase, deprecated external client requirement
* Created centralised project configuration and test configuration
* Updated automated test environment to consistent docker for local and Travis
* Removed procedurally generated boilerplate stub tests to improve readability
* Moved pytest fixtures into conftest and expanded dramatically
* Added limited support for processor and process group scheduling
* Added support for all common Nifi-Registry calls
* Added a demo package to provide an interactive test and demo console
* Significant readme, contribution, and other documentation refresh
* Expanded CRUD support for most processor, process group and related tasks


0.6.1 (2018-01-04)
------------------

* Added requested functions to find and list Processors on the canvas
* Fixed list all process groups to include the root special case properly


0.6.0 (2017-12-31)
------------------

* Refactored many functions to use native NiFi datatypes instead of generics
* Standardised several call names for consistency
* Updated examples
* Created additional tests and enhanced existing to capture several exceptions


0.5.1 (2017-12-07)
------------------

* Added template import/export with working xml parsing and tests
* Added a ton of testing and validation steps
* Cleared many todos out of code by either implementing or moving to todo doc


0.5.0 (2017-12-06)
------------------

* migrated swagger_client to separate repo to allow independent versions
* refactored wrapper Classes to simpler functions instead
* cleaned up documentation and project administrivia to support the split

0.4.0 (2017-10-29)
------------------

* Added wrapper functions for many common Template commands (templates.py)
* Added new functions for common Process Groups commands (canvas.py)
* Significant test framework enhancements for wrapper functions
* Many coding style cleanups in preparation for filling out test suite
* Added linting
* Cleaned up docs layout and placement within project
* Integrated with TravisCI
* Dropped Python2.6 testing (wasn't listed as supported anyway)
* Updated examples and Readme to be more informative

0.3.2 (2017-09-04)
------------------

* Fixed bug where tox failing locally due to coveralls expecting travis
* Fixed bug where TravisCI failing due to incorrectly set install requirements
* Fixed bug where swagger_client not importing as expected


0.3.1 (2017-09-04)
------------------

* Fixed imports and requirements for wheel install from PyPi

0.3.0 (2017-09-04)
------------------

* Created basic wrapper structure for future development
* Added simple usage functions to complete todo task
* Added devnotes, updated usage, and various sundry other documentation cleanups
* Split tests into subfolders for better management and clarity
* Added Coveralls and License Badge
* Removed broken venv that ended up in project directory, added similar to ignore file
* Changed default URL in the configuration to default docker url and port on localhost

0.2.1 (2017-08-26)
------------------

* Fixed up removal of leftover swagger client dependencies

0.2.0 (2017-08-25)
------------------

* Merge the nifi swagger client into this repo as a sub package
    * Restructured tests into package subfolders
    * Consolidate package configuration
    * Setup package import structure
    * Updated usage instructions
    * Integrate documentation

0.1.2 (2017-08-24)
------------------

* Created basic integration with nifi-python-swagger-client

0.1.1 (2017-08-24)
------------------

* Cleaned up base project and integrations ready for code migration

0.1.0 (2017-08-24)
------------------

* First release on PyPI.
