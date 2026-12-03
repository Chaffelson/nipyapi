"""Apply a parameter provider and optionally connect it to a process group."""

import json
import logging
import os
from typing import Optional

import nipyapi

log = logging.getLogger(__name__)


# pylint: disable=too-many-arguments,too-many-positional-arguments
def apply_parameter_provider(
    provider: Optional[str] = None,
    group_names: Optional[str] = None,
    parameter_names: Optional[str] = None,
    sensitivity: Optional[str] = None,
    process_group_id: Optional[str] = None,
    mappings: Optional[str] = None,
) -> dict:
    """
    Fetch and apply a parameter provider, then optionally connect it to a process group.

    With process_group_id and mappings, the applied context is inherited by the
    process group's bound context, and each mapping becomes a local sensitive
    parameter that references the provider parameter
    (see nipyapi.parameters.connect_parameter_provider_group).

    Args:
        provider: Parameter provider name or ID. Env: NIFI_PARAMETER_PROVIDER
        group_names: Groups to apply, as a JSON list of names; all groups when omitted.
            Env: NIFI_PROVIDER_GROUPS
        parameter_names: Parameters to apply in each group, as a JSON list of names;
            all staged parameters when omitted. A synchronized context keeps only the
            parameters applied. Env: NIFI_PROVIDER_PARAMETERS
        sensitivity: SENSITIVE or NON_SENSITIVE for parameters with no staged choice.
            Env: NIFI_PROVIDER_SENSITIVITY (default: SENSITIVE)
        process_group_id: Process group whose bound context inherits the applied
            group. Requires mappings and exactly one group in group_names.
            Env: NIFI_PROCESS_GROUP_ID
        mappings: JSON object of local parameter name to provider parameter name.
            Requires process_group_id. Env: NIFI_PROVIDER_MAPPINGS

    Returns:
        dict with keys: provider, groups_applied, parameters_applied, and when
        connected process_group_id, parameter_context and aliases. Lists are
        joined with ", "; parameter values are never returned.

    Raises:
        ValueError: Missing or inconsistent arguments, invalid JSON, or the errors
            raised by fetch_and_apply_parameter_provider and
            connect_parameter_provider_group.

    Example::

        # Apply one secret from a provider group
        nipyapi ci apply_parameter_provider \\
            --provider "Snowflake Secrets" \\
            --group_names '["MY_DB.MY_SCHEMA"]' \\
            --parameter_names '["DB_PASSWORD"]'

        # Apply and connect it to a flow's parameter context
        nipyapi ci apply_parameter_provider \\
            --provider "Snowflake Secrets" \\
            --group_names '["MY_DB.MY_SCHEMA"]' \\
            --process_group_id abc123 \\
            --mappings '{"Database Password": "DB_PASSWORD"}'
    """
    # Get from environment if not provided
    provider = provider or os.environ.get("NIFI_PARAMETER_PROVIDER")
    group_names = _parse_names(group_names or os.environ.get("NIFI_PROVIDER_GROUPS"), "group_names")
    parameter_names = _parse_names(
        parameter_names or os.environ.get("NIFI_PROVIDER_PARAMETERS"), "parameter_names"
    )
    sensitivity = sensitivity or os.environ.get("NIFI_PROVIDER_SENSITIVITY") or "SENSITIVE"
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    mappings = _parse_mappings(mappings or os.environ.get("NIFI_PROVIDER_MAPPINGS"))

    if not provider:
        raise ValueError("provider is required (or set NIFI_PARAMETER_PROVIDER)")
    if bool(process_group_id) != bool(mappings):
        raise ValueError("process_group_id and mappings must be given together")
    if mappings and (group_names is None or len(group_names) != 1):
        raise ValueError("Connecting to a process group needs exactly one group in group_names")

    log.info("Applying parameter provider %s", provider)
    request = nipyapi.parameters.fetch_and_apply_parameter_provider(
        provider,
        group_names=group_names,
        sensitivity=sensitivity,
        parameter_names=parameter_names,
    )
    groups = [
        group
        for group in request.parameter_provider.parameter_group_configurations or []
        if group_names is None or group.group_name in group_names
    ]
    applied = {
        name
        for group in groups
        for name in group.parameter_sensitivities or {}
        if parameter_names is None or name in parameter_names
    }
    result = {
        "provider": request.parameter_provider.name,
        "groups_applied": ", ".join(group.group_name for group in groups),
        "parameters_applied": ", ".join(sorted(applied)),
    }
    if mappings:
        group = groups[0]
        update = nipyapi.parameters.connect_parameter_provider_group(
            process_group_id,
            group.parameter_context_name or group.group_name,
            mappings,
            identifier_type="id",
        )
        result["process_group_id"] = process_group_id
        result["parameter_context"] = update.parameter_context.name
        result["aliases"] = ", ".join(sorted(mappings))
    return result


def _parse_names(value, label):
    """Parse a JSON list of names; an empty value stays None."""
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in {label}: {e}") from e
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        raise ValueError(f"{label} must be a JSON list of names")
    return value


def _parse_mappings(value):
    """Parse a JSON object of local parameter name to provider parameter name."""
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in mappings: {e}") from e
    if not isinstance(value, dict) or not all(
        isinstance(name, str) and name and isinstance(source, str) and source
        for name, source in value.items()
    ):
        raise ValueError("mappings must be a JSON object of local name to provider name")
    return value or None
