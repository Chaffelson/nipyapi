# pylint: disable=broad-exception-caught
"""
get_status - get comprehensive status for a process group.
"""

import logging
import os
from typing import Optional

import nipyapi

log = logging.getLogger(__name__)


def _component_detail(entity, status):
    """id, name, type, status and validation of a processor or controller service."""
    component = entity.component
    return {
        "id": entity.id,
        "name": component.name,
        "type": component.type,
        "status": status,
        "validation_status": component.validation_status or "",
        "validation_errors": list(component.validation_errors or []),
    }


def get_status(  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    process_group_id: Optional[str] = None,
    include_components: Optional[bool] = None,
) -> dict:
    """
    Get comprehensive status information for a process group.

    Processors, ports and controller services are counted for the process
    group and its descendants. Controller services inherited from ancestor
    groups are not counted, as they belong to another flow.

    Args:
        process_group_id: ID of the process group. Env: NIFI_PROCESS_GROUP_ID.
                         If not provided, defaults to root process group.
        include_components: Also list each processor and controller service
            with its status and validation. Env: NIFI_INCLUDE_COMPONENTS
            (default: false)

    Returns:
        dict with status information including:
        - process_group_id, process_group_name, state, is_root
        - Processor counts (total, running, stopped, invalid, disabled)
        - Port counts (total, running, stopped, invalid for input and output)
        - Controller counts (total, enabled, disabled)
        - Version control info (versioned, version_id, version_state, etc.)
        - Parameter context info
        - Bulletin counts (warnings/errors)
        - With include_components: ``processors`` and ``controllers``, lists
          of dicts with id, name, type, status (processor run status or
          controller state), validation_status and validation_errors
    Example::

        # Get status of specific process group
        nipyapi ci get_status --process_group_id PG_ID

        # Get status of entire canvas (root process group)
        nipyapi ci get_status

        # Include each processor and controller service
        nipyapi ci get_status --process_group_id PG_ID --include_components

        # Programmatic: names of processors that are not running
        status = nipyapi.ci.get_status(pg_id, include_components=True)
        idle = [p["name"] for p in status["processors"] if p["status"] != "Running"]
    """
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    if include_components is None:
        include_components = nipyapi.utils.getenv_bool("NIFI_INCLUDE_COMPONENTS", default=False)
    else:
        include_components = nipyapi.utils.parse_bool(include_components, default=False)

    # Default to root process group if not specified (safe for read-only operation)
    is_root = False
    if not process_group_id:
        process_group_id = nipyapi.canvas.get_root_pg_id()
        is_root = True
        log.info("No process_group_id specified, using root process group")

    log.info("Getting status for: %s", process_group_id)

    # Get process group with full status
    pg = nipyapi.canvas.get_process_group_status(process_group_id, detail="all")
    if not pg:
        raise ValueError(f"Process group not found: {process_group_id}")

    pg_name = pg.component.name
    log.debug("Found process group: %s", pg_name)

    result = {
        "process_group_id": process_group_id,
        "process_group_name": pg_name,
        "is_root": str(is_root).lower(),
    }

    # Processor counts (enumerated for accuracy — pg.*_count includes all component types)
    processors = nipyapi.canvas.list_all_processors(process_group_id)

    def _proc_status(p):
        return (p.status.run_status or "").upper() if p.status else ""

    proc_running = sum(1 for p in processors if _proc_status(p) == "RUNNING")
    proc_stopped = sum(1 for p in processors if _proc_status(p) == "STOPPED")
    proc_invalid = sum(1 for p in processors if _proc_status(p) == "INVALID")
    proc_disabled = sum(1 for p in processors if _proc_status(p) == "DISABLED")

    # State reflects processor activity only (processor-centric: ports and
    # controllers do not influence the PG state field)
    if proc_running > 0:
        state = "RUNNING"
    elif proc_stopped > 0:
        state = "STOPPED"
    else:
        state = "EMPTY"

    result["state"] = state
    result["total_processors"] = str(len(processors))
    result["running_processors"] = str(proc_running)
    result["stopped_processors"] = str(proc_stopped)
    result["invalid_processors"] = str(proc_invalid)
    result["disabled_processors"] = str(proc_disabled)

    log.debug("State: %s (%d running, %d stopped)", state, proc_running, proc_stopped)

    # Port counts (enumerated from all descendant PGs)
    input_ports = nipyapi.canvas.list_all_input_ports(process_group_id)
    output_ports = nipyapi.canvas.list_all_output_ports(process_group_id)

    def _port_run_status(p):
        return (p.status.run_status or "").upper() if p.status else ""

    result["total_input_ports"] = str(len(input_ports))
    result["running_input_ports"] = str(
        sum(1 for p in input_ports if _port_run_status(p) == "RUNNING")
    )
    result["stopped_input_ports"] = str(
        sum(1 for p in input_ports if _port_run_status(p) == "STOPPED")
    )
    result["invalid_input_ports"] = str(
        sum(1 for p in input_ports if _port_run_status(p) == "INVALID")
    )

    result["total_output_ports"] = str(len(output_ports))
    result["running_output_ports"] = str(
        sum(1 for p in output_ports if _port_run_status(p) == "RUNNING")
    )
    result["stopped_output_ports"] = str(
        sum(1 for p in output_ports if _port_run_status(p) == "STOPPED")
    )
    result["invalid_output_ports"] = str(
        sum(1 for p in output_ports if _port_run_status(p) == "INVALID")
    )

    # Queue stats, active threads, and throughput
    if pg.status and pg.status.aggregate_snapshot:
        agg = pg.status.aggregate_snapshot
        result["queued_flowfiles"] = str(agg.flow_files_queued or 0)
        result["queued_bytes"] = str(agg.bytes_queued or 0)
        result["active_threads"] = str(agg.active_thread_count or 0)
        # Throughput stats (cumulative over stats retention period, typically 5 min)
        result["flowfiles_in"] = str(agg.flow_files_in or 0)
        result["flowfiles_out"] = str(agg.flow_files_out or 0)
        result["bytes_in"] = str(agg.bytes_in or 0)
        result["bytes_out"] = str(agg.bytes_out or 0)
        result["bytes_read"] = str(agg.bytes_read or 0)
        result["bytes_written"] = str(agg.bytes_written or 0)

    # Controller services owned by this PG and its descendants
    controllers = (
        nipyapi.canvas.list_all_controllers(
            process_group_id, descendants=True, include_ancestors=False
        )
        or []
    )
    result["total_controllers"] = str(len(controllers))
    result["enabled_controllers"] = str(
        sum(1 for c in controllers if c.component.state == "ENABLED")
    )
    result["disabled_controllers"] = str(
        sum(1 for c in controllers if c.component.state == "DISABLED")
    )

    if include_components:
        result["processors"] = [
            _component_detail(p, p.status.run_status if p.status else "") for p in processors
        ]
        result["controllers"] = [_component_detail(c, c.component.state) for c in controllers]

    # Version control info
    vci = pg.component.version_control_information
    if vci:
        result["versioned"] = "true"
        result["version_id"] = vci.version or ""
        result["flow_id"] = vci.flow_id or ""
        result["flow_name"] = vci.flow_name or ""
        result["bucket_id"] = vci.bucket_id or ""
        result["bucket_name"] = vci.bucket_name or ""
        result["registry_id"] = vci.registry_id or ""
        result["version_state"] = vci.state or ""
        result["modified"] = str(vci.state not in ["UP_TO_DATE", "SYNC_FAILURE"]).lower()
        log.debug("Version: %s (%s)", vci.version, vci.state)
    else:
        result["versioned"] = "false"
        result["modified"] = "false"

    # Parameter context
    pc_ref = pg.component.parameter_context
    if pc_ref and pc_ref.id:
        result["has_parameter_context"] = "true"
        result["parameter_context_id"] = pc_ref.id
        pc_name = pc_ref.component.name if pc_ref.component else ""
        result["parameter_context_name"] = pc_name
        try:
            pc = nipyapi.parameters.get_parameter_context(pc_ref.id)
            result["parameter_count"] = str(len(pc.component.parameters or []))
        except Exception:
            result["parameter_count"] = "0"
    else:
        result["has_parameter_context"] = "false"
        result["parameter_count"] = "0"

    # Bulletins (warnings/errors)
    # Collect bulletins from this PG and all descendants (matching processor/controller behavior)
    try:
        bulletins = nipyapi.bulletins.get_bulletin_board(pg_id=process_group_id, descendants=True)
        if bulletins:
            warning_count = sum(1 for b in bulletins if b.level == "WARNING")
            error_count = sum(1 for b in bulletins if b.level == "ERROR")
            result["bulletin_warnings"] = str(warning_count)
            result["bulletin_errors"] = str(error_count)
            # Include first few bulletin messages for quick diagnosis
            if warning_count > 0 or error_count > 0:
                messages = []
                for b in bulletins[:3]:  # Limit to first 3
                    messages.append(f"[{b.level}] {b.source_name}: {b.message[:100]}")
                result["bulletin_messages"] = " | ".join(messages)
                log.warning("Found %d warnings, %d errors", warning_count, error_count)
        else:
            result["bulletin_warnings"] = "0"
            result["bulletin_errors"] = "0"
    except Exception as e:
        log.debug("Could not fetch bulletins: %s", e)
        result["bulletin_warnings"] = "0"
        result["bulletin_errors"] = "0"

    log.info("Status retrieved for %s: %s", pg_name, state)
    return result
