"""
Shared parameter and asset steps for the ci parameter functions.

Private to ``nipyapi.ci``: plans and applies parameter writes across an
inheritance hierarchy, and fetches, reuses or uploads assets.
"""

import hashlib
import logging
import os
import urllib.parse

import requests

import nipyapi

log = logging.getLogger(__name__)


def provided_by(context_id):
    """
    Return the name of the parameter provider a context's parameters come from, or None.

    NiFi refuses user-set parameters, including asset bindings, in a provided
    context, so an asset bound there would be uploaded and then left unbound.

    Args:
        context_id (str): Parameter context ID.

    Returns:
        str or None: The provider's name or ID, or None if the context is not provided.
    """
    ctx = nipyapi.parameters.get_parameter_context(context_id, identifier_type="id")
    config = ctx.component.parameter_provider_configuration
    if not config or not config.component:
        return None
    return config.component.parameter_provider_name or config.component.parameter_provider_id


def resolve_context(process_group_id=None, context_id=None):
    """
    Return the parameter context given directly or bound to a process group.

    Args:
        process_group_id (str): Process group whose bound context is used.
        context_id (str): Parameter context ID; takes precedence.

    Returns:
        ParameterContextEntity: The context.

    Raises:
        ValueError: The process group or context is not found, or the process
            group has no parameter context.
    """
    if context_id is None:
        log.info("Finding parameter context from process group %s", process_group_id)
        pg = nipyapi.canvas.get_process_group(process_group_id, identifier_type="id")
        if pg is None:
            raise ValueError(f"Process group not found: {process_group_id}")
        if not pg.component.parameter_context:
            raise ValueError(f"Process group '{pg.component.name}' has no parameter context")
        context_id = pg.component.parameter_context.id
    ctx = nipyapi.parameters.get_parameter_context(context_id, identifier_type="id")
    if ctx is None:
        raise ValueError(f"Parameter context not found: {context_id}")
    return ctx


def read_asset(file_path=None, url=None, filename=None):
    """
    Read an asset's content from a local file or an http(s) URL.

    URL downloads are bounded by ``nipyapi.config.long_max_wait`` and
    ``nipyapi.config.asset_download_max_bytes``. Logs and errors name the
    file, not the URL, which can carry credentials.

    Args:
        file_path (str): Local file to read.
        url (str): URL to download, used when file_path is not given.
        filename (str): Asset name; defaults to the basename of the path or URL.

    Returns:
        tuple: (filename, file_bytes)

    Raises:
        ValueError: The file is not found, or the download fails or breaks
            the limits.
    """
    if file_path and not os.path.exists(file_path):
        raise ValueError(f"File not found: {file_path}")

    if filename is None:
        if url:
            filename = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
        else:
            filename = os.path.basename(file_path)

    if url:
        # Asset URLs can carry credentials or tokens, so logs and errors name the file only
        if urllib.parse.urlparse(url).scheme.lower() not in ("http", "https"):
            raise ValueError("Asset URL must use http or https")
        log.info("Downloading '%s'", filename)
        limit = nipyapi.config.asset_download_max_bytes
        too_large = f"Asset download exceeds the {limit}-byte limit"
        try:
            with requests.get(url, stream=True, timeout=nipyapi.config.long_max_wait) as response:
                if not response.ok:
                    raise ValueError(
                        f"Failed to download '{filename}': HTTP {response.status_code}"
                    )
                if int(response.headers.get("Content-Length") or 0) > limit:
                    raise ValueError(too_large)
                data = bytearray()
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError(too_large)
        except requests.RequestException as e:
            raise ValueError(f"Failed to download '{filename}': {type(e).__name__}") from None
        return filename, bytes(data)

    log.info("Reading from file: %s", file_path)
    with open(file_path, "rb") as f:
        return filename, f.read()


def ensure_asset(context_id, filename, file_bytes, dry_run=False):
    """
    Return the context's asset with this name and content, uploading it if absent.

    An asset with the same name and the same SHA-256 digest is reused.
    Otherwise the content is uploaded; under a name already in the context,
    NiFi replaces that asset's content and keeps its ID.

    Args:
        context_id (str): Parameter context to hold the asset.
        filename (str): Asset name.
        file_bytes (bytes): Asset content.
        dry_run (bool): If True, upload nothing; an asset that would be
            uploaded is returned with the ID NiFi would keep, or None when
            the name is new.

    Returns:
        tuple: (asset dict, uploaded) where uploaded says whether the content
        was, or with dry_run would be, uploaded.
    """
    # NiFi's asset digest is the SHA-256 of its content
    digest = hashlib.sha256(file_bytes).hexdigest()
    assets = nipyapi.parameters.list_assets(context_id)
    existing = next(
        (
            a
            for a in assets
            if a["name"] == filename and not a["missing_content"] and a["digest"] == digest
        ),
        None,
    )
    if existing:
        log.info(
            "Asset '%s' with this content already in context %s; skipping upload",
            filename,
            context_id,
        )
        return existing, False
    if dry_run:
        same_name = next((a for a in assets if a["name"] == filename), None)
        return {
            "id": same_name["id"] if same_name else None,
            "name": filename,
            "digest": digest,
        }, True
    log.info(
        "Uploading asset '%s' (%d bytes) to context %s",
        filename,
        len(file_bytes),
        context_id,
    )
    asset = nipyapi.parameters.upload_asset(
        context_id=context_id, file_bytes=file_bytes, filename=filename
    )
    log.info("Uploaded asset: %s (%s)", asset["name"], asset["id"])
    return asset, True


def _asset_reference(name, entry):
    """Return an asset dict for an asset reference entry, or None for a value."""
    if isinstance(entry, nipyapi.nifi.AssetReferenceDTO):
        entry = {"id": entry.id, "name": entry.name}
    if isinstance(entry, (list, tuple)):
        raise ValueError(f"Parameter '{name}': give one asset reference, not a list")
    if not isinstance(entry, dict):
        return None
    if not entry.get("id") or not entry.get("name"):
        raise ValueError(f"Parameter '{name}': an asset reference needs 'id' and 'name'")
    return entry


# pylint: disable-next=too-many-locals,too-many-statements
def plan_changes(context_id, owner_values=None, target_values=None):
    """
    Plan the parameter writes needed to reach a desired state, without writing.

    Reads the target context and its inherited contexts once, then works out
    which parameters differ from the desired state and in which context each
    must be written. Apply the result with :func:`apply_changes`, which sends
    one update per context.

    The target is the context given as ``context_id``. A parameter's owner is
    the context NiFi resolves it from: the target if it defines the name,
    otherwise the first inherited context that does (see
    ``nipyapi.parameters.get_parameter_ownership_map``).

    Args:
        context_id (str): The target parameter context ID.
        owner_values (dict): Parameter name to entry, written in the
            parameter's owner. If the owner is an inherited context, every
            context inheriting it sees the change. Unknown names are errors.
        target_values (dict): Parameter name to entry, written in the target
            whatever it inherits. A name the target does not define is
            created there; if an inherited context defines it, the new
            parameter overrides that definition for the target only.

    Each entry is one of:
        - a value (str), written as given
        - None, which clears the value
        - an asset reference, bound to the parameter: a dict with ``id`` and
          ``name`` keys (as returned by ``nipyapi.parameters.upload_asset``)
          or an ``AssetReferenceDTO``

    Written parameters keep their owner's sensitivity and description; NiFi
    requires an override to match the sensitivity of the parameter it
    overrides. A value that is not sensitive is left alone when it already
    matches; a sensitive value cannot be read back, so it is always written.
    Sensitive parameters cannot reference assets, so an asset for one is an
    error. Setting a value on a parameter that references an asset replaces
    the reference and adds a warning. A name may be in both inputs when its
    owner is an inherited context, setting the shared value and the target's
    own; a name written twice to one context is an error.

    Returns:
        dict with keys:
            - context_id, context_name: the target context
            - changes: context ID to the list of ParameterEntity to submit
            - entries: one dict per declared name with parameter, context,
              context_id, sensitive, action, inherited (written in a context
              other than the target), overrides (the overridden owner's name,
              or None) and detail (a sentence describing the change); values
              are never included
            - warnings, errors: lists of messages

    Actions:
        - UNCHANGED: already in the desired state
        - UPDATE: an existing value is written
        - BIND: an existing parameter is bound to an asset
        - CREATE: a new parameter is created in the target
        - OVERRIDE: a new parameter is created in the target, overriding the
          definition in an inherited context

    Raises:
        ValueError: If an entry is a malformed asset reference.
    """
    ctx = nipyapi.parameters.get_parameter_context(context_id, identifier_type="id")
    context = (ctx.id, ctx.component.name)
    ownership = nipyapi.parameters.get_parameter_ownership_map(context_id)
    plan = {
        "context_id": context[0],
        "context_name": context[1],
        "changes": {},
        "entries": [],
        "warnings": [],
        "errors": [],
    }
    written = set()

    def _detail(name, action, where, owner):
        if action == "UNCHANGED":
            return f"'{name}' already set in '{where}'"
        if action == "CREATE":
            return f"'{name}' created in '{where}'"
        if action == "OVERRIDE":
            overridden = owner["context_name"]
            return (
                f"'{name}' created in '{where}', overriding '{overridden}'; "
                f"later changes to '{name}' in '{overridden}' will not apply to '{where}'"
            )
        verb = "bound to an asset" if action == "BIND" else "updated"
        if where != context[1]:
            return (
                f"'{name}' {verb} in inherited context '{where}'; "
                f"affects every context inheriting '{where}'"
            )
        return f"'{name}' {verb} in '{where}'"

    def _add(name, target, owner, action, entity=None):
        target_id, target_name = target
        if (name, target_id) in written:
            plan["errors"].append(
                f"Parameter '{name}' is declared more than once for context '{target_name}'"
            )
        written.add((name, target_id))
        plan["entries"].append(
            {
                "parameter": name,
                "context": target_name,
                "context_id": target_id,
                "sensitive": bool(owner and owner["sensitive"]),
                "action": action,
                "inherited": target_id != context[0],
                "overrides": owner["context_name"] if action == "OVERRIDE" else None,
                "detail": _detail(name, action, target_name, owner),
            }
        )
        if entity is not None:
            plan["changes"].setdefault(target_id, []).append(entity)

    def _plan(name, entry, owner, target, new_action):
        exists = owner is not None and owner["context_id"] == target[0]
        description = owner["description"] if owner else None
        asset = _asset_reference(name, entry)
        if asset is not None:
            if owner and owner["sensitive"]:
                plan["errors"].append(
                    f"Parameter '{name}' is sensitive; sensitive parameters cannot reference assets"
                )
                return
            if exists and owner["asset_id"] == asset["id"]:
                _add(name, target, owner, "UNCHANGED")
                return
            entity = nipyapi.parameters.prepare_parameter_with_asset(
                name, asset_id=asset["id"], asset_name=asset["name"], description=description
            )
            _add(name, target, owner, "BIND" if exists else new_action, entity)
            return
        if exists and not owner["sensitive"] and not owner["has_asset"]:
            if owner["current_value"] == entry:
                _add(name, target, owner, "UNCHANGED")
                return
        if exists and owner["has_asset"]:
            plan["warnings"].append(
                f"Parameter '{name}' references asset '{owner['asset_name']}'; "
                "setting a value replaces the reference"
            )
        entity = nipyapi.parameters.prepare_parameter(
            name, entry, description=description, sensitive=bool(owner and owner["sensitive"])
        )
        _add(name, target, owner, "UPDATE" if exists else new_action, entity)

    for name, entry in (owner_values or {}).items():
        owner = ownership.get(name)
        if owner is None:
            plan["errors"].append(f"Parameter '{name}' not found in any context")
            continue
        _plan(name, entry, owner, (owner["context_id"], owner["context_name"]), "UPDATE")

    for name, entry in (target_values or {}).items():
        owner = ownership.get(name)
        new_action = "OVERRIDE" if owner else "CREATE"
        _plan(name, entry, owner, context, new_action)

    return plan


def apply_changes(plan):
    """
    Submit a plan from :func:`plan_changes`, one update per context.

    Each update is a single NiFi update request, so components referencing a
    context are stopped and restarted once however many of its parameters
    change. Contexts with no changes are not touched.

    Args:
        plan (dict): The plan to submit.

    Returns:
        list[str]: IDs of the contexts updated, in submission order.

    Raises:
        ValueError: If the plan has errors; nothing is written.
    """
    if plan["errors"]:
        raise ValueError("Parameter plan has errors: " + "; ".join(plan["errors"]))
    for target_id, parameters in plan["changes"].items():
        ctx = nipyapi.parameters.get_parameter_context(target_id, identifier_type="id")
        ctx.component.parameters = parameters
        nipyapi.parameters.update_parameter_context(ctx)
        log.info("Updated %d parameter(s) in context %s", len(parameters), target_id)
    return list(plan["changes"])
