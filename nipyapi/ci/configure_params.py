"""
configure_params - set parameter values on a process group.
"""

import logging
import os
from typing import Any, Dict, Optional, Union

import nipyapi

from ._parameter_plan import apply_changes, plan_changes

log = logging.getLogger(__name__)


def configure_params(
    process_group_id: Optional[str] = None,
    parameters: Optional[Union[str, Dict[str, Any]]] = None,
) -> dict:
    """
    Configure parameters on a process group's own parameter context.

    Values are written in the process group's own context, so they take
    precedence over any inherited definition of the same name. Use
    ``configure_inherited_params`` to write to the context that defines each
    parameter instead.

    Parameters already at the desired value are left alone; sensitive values
    cannot be read back, so they are always written. Written parameters keep
    their sensitivity and description, a new parameter is sensitive if an
    inherited one of the same name is, and None clears a value. All changes
    are sent as one update.

    Args:
        process_group_id: ID of the process group. Env: NIFI_PROCESS_GROUP_ID
        parameters: JSON string or dict of parameter name -> value pairs.
                   Env: NIFI_PARAMETERS

    Returns:
        dict with parameters_updated, parameters_count, parameters_unchanged,
        context_name

    Raises:
        ValueError: Missing required parameters or invalid JSON
    """
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    parameters = parameters or os.environ.get("NIFI_PARAMETERS")

    if not process_group_id:
        raise ValueError("process_group_id is required (or set NIFI_PROCESS_GROUP_ID)")
    if not parameters:
        raise ValueError("parameters is required (or set NIFI_PARAMETERS)")

    parameters = nipyapi.utils.parse_json(parameters, "parameters", dict)

    log.info("Configuring %d parameter(s) on %s", len(parameters), process_group_id)

    pg = nipyapi.canvas.get_process_group(process_group_id, identifier_type="id")
    if not pg:
        raise ValueError(f"Process group not found: {process_group_id}")

    if not pg.component.parameter_context:
        raise ValueError(
            f"Process group '{pg.component.name}' has no parameter context. "
            "Attach a parameter context before configuring parameters."
        )

    plan = plan_changes(
        pg.component.parameter_context.id,
        target_values={k: None if v is None else str(v) for k, v in parameters.items()},
    )
    apply_changes(plan)

    updated = [e["parameter"] for e in plan["entries"] if e["action"] != "UNCHANGED"]
    log.info("Updated %d parameter(s): %s", len(updated), ", ".join(updated))

    return {
        "parameters_updated": ",".join(updated),
        "parameters_count": str(len(updated)),
        "parameters_unchanged": str(len(plan["entries"]) - len(updated)),
        "context_name": plan["context_name"],
    }
