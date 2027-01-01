"""
Parameter planning shared by the ci parameter functions.

Private to ``nipyapi.ci``: plans and applies parameter writes across an
inheritance hierarchy.
"""

import logging

import nipyapi

log = logging.getLogger(__name__)


def target_context(process_group_id=None, context_id=None):
    """Return the parameter context given as context_id, or bound to process_group_id."""
    if context_id:
        ctx = nipyapi.parameters.get_parameter_context(context_id, identifier_type="id")
        if ctx is None:
            raise ValueError(f"Parameter context not found: {context_id}")
        return ctx
    try:
        ctx = nipyapi.parameters.get_process_group_parameter_context(
            process_group_id, identifier_type="id"
        )
    except ValueError:
        raise ValueError(f"Process group not found: {process_group_id}") from None
    if ctx is None:
        raise ValueError(f"Process group {process_group_id} has no parameter context")
    return ctx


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
