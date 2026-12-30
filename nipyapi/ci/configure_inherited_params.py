"""Configure parameters across inherited parameter contexts."""

import logging
import os
from typing import Any, Dict, Optional, Union

import nipyapi

log = logging.getLogger(__name__)


# pylint: disable=too-many-locals,too-many-branches
def configure_inherited_params(
    process_group_id: Optional[str] = None,
    parameters: Optional[Union[str, Dict[str, Any]]] = None,
    parameters_file: Optional[str] = None,
    dry_run: bool = False,
    allow_override: bool = False,
) -> dict:
    """
    Configure parameters in their owning contexts within an inheritance hierarchy.

    This function determines which parameter context owns each parameter and
    updates it in its owner, the context NiFi resolves it from, so the change
    is not hidden by a new parameter in the process group's own context.
    Parameters already at the desired value are left alone; sensitive values
    cannot be read back, so they are always written. All changes to a context
    are sent as one update. If any parameter is not found, nothing is written.

    Args:
        process_group_id: ID of the process group. Env: NIFI_PROCESS_GROUP_ID
        parameters: JSON string or dict of parameter name -> value pairs.
                   Env: NIFI_PARAMETERS
        parameters_file: Path to JSON or YAML file with parameter name -> value pairs.
                        Env: NIFI_PARAMETERS_FILE
        dry_run: If True, return the plan without making changes.
                Env: NIFI_DRY_RUN (default: false)
        allow_override: If True, create parameters at top level even if they
                       exist in inherited contexts. Env: NIFI_ALLOW_OVERRIDE (default: false)

    Returns:
        dict with keys: dry_run, plan, parameters_updated, parameters_unchanged,
        contexts_modified, warnings, and errors.

    Raises:
        ValueError: Missing required parameters or invalid JSON

    Example::

        # From inline JSON
        nipyapi ci configure_inherited_params \\
            --process_group_id abc123 \\
            --parameters '{"PostgreSQL Username": "myuser"}'

        # From file
        nipyapi ci configure_inherited_params \\
            --process_group_id abc123 \\
            --parameters_file params.yaml

        # Dry run
        nipyapi ci configure_inherited_params \\
            --process_group_id abc123 \\
            --parameters_file params.json \\
            --dry_run
    """
    # Get from environment if not provided
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    parameters = parameters or os.environ.get("NIFI_PARAMETERS")
    parameters_file = parameters_file or os.environ.get("NIFI_PARAMETERS_FILE")

    # Parse boolean parameters using parse_bool (handles CLI --flag=false as string "false")
    # Environment variables can override CLI defaults
    dry_run = nipyapi.utils.parse_bool(dry_run, default=False)
    env_dry_run = nipyapi.utils.getenv_bool("NIFI_DRY_RUN", default=None)
    if env_dry_run is not None:
        dry_run = env_dry_run

    allow_override = nipyapi.utils.parse_bool(allow_override, default=False)
    env_allow_override = nipyapi.utils.getenv_bool("NIFI_ALLOW_OVERRIDE", default=None)
    if env_allow_override is not None:
        allow_override = env_allow_override

    if not process_group_id:
        raise ValueError("process_group_id is required (or set NIFI_PROCESS_GROUP_ID)")

    # Handle parameters from file or direct input
    if parameters_file and parameters:
        raise ValueError("Provide either parameters or parameters_file, not both")

    if parameters_file:
        if not os.path.exists(parameters_file):
            raise ValueError(f"Parameters file not found: {parameters_file}")
        log.info("Loading parameters from file: %s", parameters_file)
        content = nipyapi.utils.fs_read(parameters_file)
        parameters = nipyapi.utils.load(content) or {}
    elif not parameters:
        raise ValueError(
            "parameters or parameters_file is required "
            "(or set NIFI_PARAMETERS or NIFI_PARAMETERS_FILE)"
        )

    parameters = nipyapi.utils.parse_json(parameters, "parameters", dict)

    log.info(
        "Configuring %d parameter(s) on %s (dry_run=%s)",
        len(parameters),
        process_group_id,
        dry_run,
    )

    # Get process group and its parameter context
    pg = nipyapi.canvas.get_process_group(process_group_id, identifier_type="id")
    if pg is None:
        raise ValueError(f"Process group not found: {process_group_id}")

    if not pg.component.parameter_context:
        raise ValueError(
            f"Process group '{pg.component.name}' has no parameter context. "
            "Attach a parameter context before configuring parameters."
        )

    ctx_id = pg.component.parameter_context.id

    owner_values, target_values = parameters, {}
    if allow_override:
        known = nipyapi.parameters.get_parameter_ownership_map(ctx_id)
        owner_values = {k: v for k, v in parameters.items() if k in known}
        target_values = {k: v for k, v in parameters.items() if k not in known}

    plan = nipyapi.parameters.plan_parameter_changes(
        ctx_id, owner_values=owner_values, target_values=target_values
    )
    changed = [e for e in plan["entries"] if e["action"] != "UNCHANGED"]

    modified = []
    if not dry_run and not plan["errors"]:
        modified = nipyapi.parameters.apply_parameter_changes(plan)

    written = not dry_run and not plan["errors"]
    result = {
        "dry_run": str(dry_run).lower(),
        "parameters_updated": str(len(changed)) if written else "0",
        "parameters_unchanged": str(len(plan["entries"]) - len(changed)),
        "contexts_modified": str(len(modified)),
        "plan": " | ".join(f"{e['parameter']}→{e['context']}" for e in changed),
    }

    if plan["warnings"]:
        result["warnings"] = " | ".join(plan["warnings"])
    if plan["errors"]:
        result["errors"] = " | ".join(
            e + (". Use --allow_override to create it." if "not found" in e else "")
            for e in plan["errors"]
        )

    return result
