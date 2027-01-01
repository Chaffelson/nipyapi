"""Bring a parameter context and its inheritance to a declared state."""

import hashlib
import logging
import os
import urllib.parse
from typing import Any, Dict, List, Optional, Union

import nipyapi
from nipyapi.nifi import ParameterContextEntity

from ._parameter_plan import apply_changes, plan_changes, target_context

log = logging.getLogger(__name__)


def _asset_if_uploaded(context_id, filename, file_bytes):
    """Dry run of parameters.ensure_asset: what it would return, without uploading."""
    digest = hashlib.sha256(file_bytes).hexdigest()
    same_name = next(
        (a for a in nipyapi.parameters.list_assets(context_id) if a["name"] == filename), None
    )
    reused = same_name and not same_name["missing_content"] and same_name["digest"] == digest
    # Under a name already in the context, an upload keeps that asset's ID
    return {
        "id": same_name["id"] if same_name else None,
        "name": filename,
        "digest": digest,
        "uploaded": not reused,
    }


def _asset_specs(assets, parameters, overrides):
    """Validate asset specs; return a list of (parameter, file_path, url, name)."""
    specs = []
    for spec in assets:
        if not isinstance(spec, dict):
            raise ValueError(
                "Each asset must be an object with 'parameter' and 'file_path' or 'url'"
            )
        param = spec.get("parameter")
        if not param:
            raise ValueError("Each asset needs a 'parameter'")
        if bool(spec.get("file_path")) == bool(spec.get("url")):
            raise ValueError(f"Asset for '{param}' needs exactly one of 'file_path' or 'url'")
        if param in parameters or param in overrides:
            raise ValueError(f"Parameter '{param}' is given both a value and an asset")
        if any(param == s[0] for s in specs):
            raise ValueError(f"Parameter '{param}' is given more than one asset")
        specs.append((param, spec.get("file_path"), spec.get("url"), spec.get("name")))
    return specs


# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
# pylint: disable=too-many-branches,too-many-statements
def apply_parameters(
    process_group_id: Optional[str] = None,
    context_id: Optional[str] = None,
    parameters: Optional[Union[str, Dict[str, Any]]] = None,
    overrides: Optional[Union[str, Dict[str, Any]]] = None,
    assets: Optional[Union[str, List[Dict[str, str]]]] = None,
    inherited_contexts: Optional[Union[str, List[str]]] = None,
    dry_run: bool = False,
) -> dict:
    """
    Bring a parameter context and its inheritance to a declared state.

    The target is the parameter context given as context_id, or the one bound
    to process_group_id. In order, this function:

    1. Appends inherited_contexts to the target's inheritance, after the
       contexts it already inherits; no update is sent when all are already
       inherited.
    2. Uploads each asset to the context that defines its parameter, reusing
       an asset with the same name and content, as ``upload_asset`` does. An
       asset for a parameter that neither the target nor its inherited
       contexts define is a plan error, and no asset is uploaded. So is an asset for a parameter
       that a parameter provider supplies, which NiFi does not let users set.
    3. Plans the writes: parameters are written in the context that defines
       each one, which may be an inherited context shared with other flows;
       overrides are written in the target, overriding any inherited
       definition; asset parameters are bound to their asset.
    4. Writes the plan, one update per context.

    Inherited contexts and assets are written before the plan is checked. If
    the plan has errors, such as a parameter no context defines, no parameter
    values are written and the errors are returned.

    Values already set are left alone; sensitive values cannot be read back,
    so they are always written. Written parameters keep their sensitivity and
    description, and None clears a value. Parameter values are never returned.

    Args:
        process_group_id: Process group whose parameter context is the target.
            Env: NIFI_PROCESS_GROUP_ID
        context_id: Parameter context ID, alternative to process_group_id.
            Env: NIFI_PARAMETER_CONTEXT_ID
        parameters: JSON string or dict of name -> value, written where each
            parameter is defined. Env: NIFI_PARAMETERS
        overrides: JSON string or dict of name -> value, written in the target.
            Env: NIFI_PARAMETER_OVERRIDES
        assets: JSON string or list of objects with ``parameter``, one of
            ``file_path`` or ``url``, and an optional ``name`` (defaults to the
            basename of the path or URL). Env: NIFI_PARAMETER_ASSETS
        inherited_contexts: JSON string or list of parameter context names or
            IDs to inherit. Env: NIFI_INHERITED_CONTEXTS
        dry_run: If True, write nothing and report what would change. Asset
            files are still read or downloaded to compare their content, and
            the plan is made against the current inheritance.
            Env: NIFI_DRY_RUN (default: false)

    Returns:
        dict with keys: dry_run, context_id, context_name, inherited_added
        (names of the contexts appended), assets (one dict per asset with
        parameter, name, uploaded, asset_id and context), plan (one dict per
        parameter with action, parameter, context_id, context_name, inherited,
        overrides and detail), parameters_updated, parameters_unchanged,
        contexts_modified, and warnings or errors when there are any.

    Raises:
        ValueError: Missing or invalid inputs, a process group, context or
            inherited context not found, or an asset that cannot be read.

    Example::

        nipyapi ci apply_parameters \\
            --process_group_id PG_ID \\
            --inherited_contexts '["Shared Source"]' \\
            --parameters '{"Source Username": "myuser"}' \\
            --overrides '{"Batch Size": "500"}' \\
            --assets '[{"parameter": "JDBC Driver", "url": "https://example.com/driver.jar"}]' \\
            --dry_run
    """
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    context_id = context_id or os.environ.get("NIFI_PARAMETER_CONTEXT_ID")
    parameters = parameters or os.environ.get("NIFI_PARAMETERS")
    overrides = overrides or os.environ.get("NIFI_PARAMETER_OVERRIDES")
    assets = assets or os.environ.get("NIFI_PARAMETER_ASSETS")
    inherited_contexts = inherited_contexts or os.environ.get("NIFI_INHERITED_CONTEXTS")

    dry_run = nipyapi.utils.parse_bool(dry_run, default=False)
    env_dry_run = nipyapi.utils.getenv_bool("NIFI_DRY_RUN", default=None)
    if env_dry_run is not None:
        dry_run = env_dry_run

    if not process_group_id and not context_id:
        raise ValueError(
            "Either process_group_id or context_id is required "
            "(or set NIFI_PROCESS_GROUP_ID or NIFI_PARAMETER_CONTEXT_ID)"
        )

    parameters = nipyapi.utils.parse_json(parameters, "parameters", dict) or {}
    overrides = nipyapi.utils.parse_json(overrides, "overrides", dict) or {}
    assets = nipyapi.utils.parse_json(assets, "assets", list) or []
    inherited_contexts = nipyapi.utils.parse_json(inherited_contexts, "inherited_contexts", list)
    inherited_contexts = inherited_contexts or []
    specs = _asset_specs(assets, parameters, overrides)

    ctx = target_context(process_group_id, context_id)
    log.info("Applying parameters to %s (dry_run=%s)", ctx.component.name, dry_run)

    # 1. Inherited contexts: unknown names or IDs raise before anything is written
    current = {ref.id for ref in ctx.component.inherited_parameter_contexts or []}
    added = []
    for item in inherited_contexts:
        entity = nipyapi.utils.resolve_entity(
            item,
            nipyapi.parameters.get_parameter_context,
            ParameterContextEntity,
            strict=True,
            greedy=False,
        )
        if entity.id not in current and entity.id not in {a.id for a in added}:
            added.append(entity)
    if added and not dry_run:
        nipyapi.parameters.set_inherited_parameter_contexts(
            ctx, added, mode="append", greedy=False, skip_unchanged=True
        )
        log.info(
            "Inherited contexts of '%s' now include %s",
            ctx.component.name,
            [a.component.name for a in added],
        )

    # 2. Assets go to the context that defines the parameter; an asset for a
    # parameter no context defines is an error, and no asset is uploaded
    ownership = nipyapi.parameters.get_parameter_ownership_map(ctx.id)
    owner_values = {k: None if v is None else str(v) for k, v in parameters.items()}
    target_values = {k: None if v is None else str(v) for k, v in overrides.items()}
    undefined = [
        f"Asset parameter '{param}' is not defined in {ctx.component.name} "
        "or the contexts it inherits"
        for param, *_ in specs
        if param not in ownership
    ]
    for param in {p for p, *_ in specs if p in ownership and ownership[p]["provided"]}:
        undefined.append(
            f"Asset parameter '{param}' is supplied by a parameter provider in context "
            f"{ownership[param]['context_name']}; it cannot be bound to an asset"
        )
    asset_results = []
    for param, file_path, url, name in [] if undefined else specs:
        owner = ownership[param]
        asset_ctx = (owner["context_id"], owner["context_name"])
        filename = name or (
            urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
            if url
            else os.path.basename(file_path)
        )
        file_bytes = nipyapi.utils.read_bytes(file_path=file_path, url=url)
        if dry_run:
            asset = _asset_if_uploaded(asset_ctx[0], filename, file_bytes)
        else:
            asset = nipyapi.parameters.ensure_asset(asset_ctx[0], filename, file_bytes)
        uploaded = asset["uploaded"]
        asset_results.append(
            {
                "parameter": param,
                "name": asset["name"],
                "uploaded": str(uploaded).lower(),
                "asset_id": asset["id"],
                "context": asset_ctx[1],
            }
        )
        # A dry run plans a binding to an asset not yet uploaded under a stand-in ID
        reference = {"id": asset["id"] or f"(new asset '{filename}')", "name": asset["name"]}
        owner_values[param] = reference

    # 3. Plan, then 4. apply unless the plan has errors or this is a dry run
    plan = plan_changes(ctx.id, owner_values=owner_values, target_values=target_values)
    plan["errors"] = undefined + plan["errors"]
    changed = [e for e in plan["entries"] if e["action"] != "UNCHANGED"]
    for entry in changed:
        log.info("%s: %s", entry["action"].lower(), entry["detail"])

    modified = []
    written = not dry_run and not plan["errors"]
    if written:
        modified = apply_changes(plan)

    result = {
        "dry_run": str(dry_run).lower(),
        "context_id": ctx.id,
        "context_name": ctx.component.name,
        "inherited_added": [a.component.name for a in added],
        "assets": asset_results,
        "plan": [
            {
                "action": e["action"],
                "parameter": e["parameter"],
                "context_id": e["context_id"],
                "context_name": e["context"],
                "inherited": e["inherited"],
                "overrides": e["overrides"],
                "detail": e["detail"],
            }
            for e in plan["entries"]
        ],
        "parameters_updated": str(len(changed)) if written else "0",
        "parameters_unchanged": str(len(plan["entries"]) - len(changed)),
        "contexts_modified": str(len(modified)),
    }
    if plan["warnings"]:
        result["warnings"] = " | ".join(plan["warnings"])
    if plan["errors"]:
        result["errors"] = " | ".join(plan["errors"])
    return result
