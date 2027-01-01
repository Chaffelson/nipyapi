# pylint: disable=C0302

"""
For interactions with the NiFi Canvas.
"""

import logging
import os
from collections import namedtuple

import nipyapi
from nipyapi.utils import exception_handler

# Named tuple for get_flow_components return value
FlowSubgraph = namedtuple("FlowSubgraph", ["components", "connections"])

__all__ = [
    "get_root_pg_id",
    "recurse_flow",
    "get_flow",
    "get_process_group_status",
    "get_process_group",
    "list_all_process_groups",
    "delete_process_group",
    "schedule_process_group",
    "create_process_group",
    "list_all_processors",
    "list_all_processor_types",
    "get_processor_type",
    "get_processor_docs",
    "create_processor",
    "delete_processor",
    "get_processor",
    "schedule_processor",
    "schedule_port",
    "get_funnel",
    "update_processor",
    "prepare_processor_config",
    "prepare_controller_config",
    "purge_connection",
    "list_flowfiles",
    "get_flowfile_details",
    "get_flowfile_content",
    "peek_flowfiles",
    "purge_process_group",
    "schedule_components",
    "get_bulletins",
    "get_bulletin_board",
    "list_invalid_processors",
    "list_sensitive_processors",
    "list_all_connections",
    "get_connection",
    "update_connection",
    "create_connection",
    "delete_connection",
    "get_component_connections",
    "create_controller",
    "ensure_controller",
    "list_all_management_controllers",
    "get_management_controller",
    "create_management_controller",
    "ensure_management_controller",
    "list_all_controllers",
    "delete_controller",
    "update_controller",
    "schedule_controller",
    "schedule_all_controllers",
    "get_controller",
    "list_all_controller_types",
    "get_controller_type",
    "get_controller_service_docs",
    "list_all_by_kind",
    "list_all_input_ports",
    "list_all_output_ports",
    "get_port",
    "list_all_funnels",
    "list_all_remote_process_groups",
    "delete_funnel",
    "get_remote_process_group",
    "update_process_group",
    "create_funnel",
    "create_remote_process_group",
    "delete_remote_process_group",
    "set_remote_process_group_transmission",
    "get_pg_parents_ids",
    "delete_port",
    "create_port",
    "get_flow_components",
    "FlowSubgraph",
    "verify_controller",
    "verify_processor",
    "get_controller_state",
    "clear_controller_state",
    "get_processor_state",
    "clear_processor_state",
]

log = logging.getLogger(__name__)


def get_root_pg_id():
    """
    Convenience function to return the UUID of the Root Process Group

    Returns (str): The UUID of the root PG
    """
    return nipyapi.nifi.FlowApi().get_process_group_status("root").process_group_status.id


def recurse_flow(pg_id="root"):
    """
    Returns information about a Process Group and all its Child Flows.

    Recurses the child flows by appending each process group with a
    'nipyapi_extended' parameter which contains the child process groups, etc.

    Note: This previously used actual recursion which broke on large NiFi
    environments, we now use a task/list update approach.

    Args:
        pg_id (str): The Process Group UUID

    Returns:
         :class:`~nipyapi.nifi.models.ProcessGroupFlowEntity`: enriched NiFi Flow object
    """
    assert isinstance(pg_id, str), "pg_id should be a string"

    out = get_flow(pg_id)
    tasks = [(x.id, x) for x in out.process_group_flow.flow.process_groups]
    while tasks:
        this_pg_id, this_parent_obj = tasks.pop()
        this_flow = get_flow(this_pg_id)
        setattr(this_parent_obj, "nipyapi_extended", this_flow)
        tasks += [(x.id, x) for x in this_flow.process_group_flow.flow.process_groups]
    return out


def get_flow(pg_id="root"):
    """
    Returns information about a Process Group and flow.

    This surfaces the native implementation, for the recursed implementation
    see 'recurse_flow'

    Args:
        pg_id (str): id of the Process Group to retrieve, defaults to the root
            process group if not set

    Returns:
         :class:`~nipyapi.nifi.models.ProcessGroupFlowEntity`: The Process Group object
    """
    assert isinstance(pg_id, str), "pg_id should be a string"
    with nipyapi.utils.rest_exceptions():
        # get_flow1: NiFi 2.10 ConnectorsApi added a colliding getFlow op, so
        # swagger-codegen suffixed the original flow-by-id method to get_flow1
        return nipyapi.nifi.FlowApi().get_flow1(pg_id)


def get_process_group_status(pg_id="root", detail="names"):
    """
    Returns an entity containing the status of the Process Group.
    Optionally may be configured to return a simple dict of name:id pairings

    Note that there is also a 'process group status' command available, but it
    returns a subset of this data anyway, and this call is more useful

    Args:
        pg_id (str): The UUID of the Process Group
        detail (str): 'names' or 'all'; whether to return a simple dict of
            name:id pairings, or the full details. Defaults to 'names'

    Returns:
         :class:`~nipyapi.nifi.models.ProcessGroupEntity`: The Process Group Entity including
         the status
    """
    assert isinstance(pg_id, str), "pg_id should be a string"
    assert detail in ["names", "all"]
    raw = nipyapi.nifi.ProcessGroupsApi().get_process_group(id=pg_id)
    if detail == "names":
        out = {raw.component.name: raw.component.id}
        return out
    return raw


@exception_handler(404, None)
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def get_process_group(
    identifier,
    identifier_type="name",
    greedy=True,
    parent_pg="root",
    descendants=True,
    strict=False,
):
    """
    Filters the list of all process groups against a given identifier string
    occurring in a given identifier_type field.

    Args:
        identifier (str): the string to filter the list for
        identifier_type (str): the field to filter on, set in config.py
        greedy (bool): True for partial match, False for exact match
        parent_pg (str or ProcessGroupEntity): For a name, the process group to
            search below: an entity, a UUID, an exact name that matches one
            group, or "root" (default)
        descendants (bool): For a name, True (default) searches every group below
            parent_pg and parent_pg itself; False only the groups directly
            inside parent_pg
        strict (bool or str): As utils.resolve_entity: True raises on no match or
            several, "missing" only on no match, "ambiguous" only on several;
            False (default) returns None or a list

    Returns:
        None for no matches, Single Object for unique match,
        list(Objects) for multiple matches

    """
    assert isinstance(identifier, str)
    assert identifier_type in ["name", "id"]
    # exception_handler maps 404 to None and other API errors to ValueError.
    if identifier_type == "id" or identifier == "root":
        # assuming unique fetch of pg id, 'root' is special case
        # implementing separately to avoid recursing entire canvas
        out = nipyapi.nifi.ProcessGroupsApi().get_process_group(identifier)
    else:
        if parent_pg != "root":
            parent_pg = nipyapi.utils.resolve_entity(
                parent_pg,
                get_process_group,
                nipyapi.nifi.ProcessGroupEntity,
                strict=True,
                greedy=False,
            ).id
        obj = list_all_process_groups(parent_pg, descendants=descendants)
        out = nipyapi.utils.filter_obj(obj, identifier, identifier_type, greedy=greedy)
    # pylint: disable-next=protected-access
    return nipyapi.utils._apply_strict_mode(out, identifier, strict)


# pylint: disable=R1737
def list_all_process_groups(pg_id="root", descendants=True):
    """
    Returns a flattened list of all Process Groups on the canvas.
    Potentially slow if you have a large canvas.

    Note that the ProcessGroupsApi().get_process_groups(pg_id) command only
    provides the first layer of pgs, whereas this trawls the entire canvas

    Args:
        pg_id (str): The UUID of the Process Group to start from, defaults to
            the Canvas root
        descendants (bool): True (default) for every group below pg_id plus
            pg_id itself; False for only the groups directly inside pg_id,
            read in one call

    Returns:
         list[ProcessGroupEntity]

    """
    assert isinstance(pg_id, str), "pg_id should be a string"

    if not descendants:
        return list(get_flow(pg_id).process_group_flow.flow.process_groups or [])

    def flatten(parent_pg):
        """
        Recursively flattens the native datatypes into a generic list.
        Note that the root is a special case as it has no parent

        Args:
            parent_pg (ProcessGroupEntity): object to flatten

        Yields:
            Generator for all ProcessGroupEntities, eventually
        """
        for child_pg in parent_pg.process_group_flow.flow.process_groups:
            for item in flatten(child_pg.nipyapi_extended):
                yield item
            yield child_pg

    # Recurse children
    root_flow = recurse_flow(pg_id)
    # Flatten list of children with extended detail
    out = list(flatten(root_flow))
    # update parent with flattened list of extended child detail
    root_entity = get_process_group(pg_id, "id")
    setattr(root_entity, "nipyapi_extended", root_flow)
    out.append(root_entity)
    return out


def list_invalid_processors(pg_id="root", summary=False):
    """
    Returns a flattened list of all Processors with Invalid Statuses

    Args:
        pg_id (str): The UUID of the Process Group to start from, defaults to
            the Canvas root
        summary (bool): True to return just the list of relevant
            properties per Processor, False for the full listing

    Returns:
        list[ProcessorEntity]
    """
    assert isinstance(pg_id, str), "pg_id should be a string"
    assert isinstance(summary, bool)
    proc_list = [x for x in list_all_processors(pg_id) if x.component.validation_errors]
    if summary:
        out = [{"id": x.id, "summary": x.component.validation_errors} for x in proc_list]
    else:
        out = proc_list
    return out


def list_invalid_ports(pg_id="root", summary=False):
    """
    Returns a flattened list of all Ports with Invalid Statuses

    Args:
        pg_id (str): The UUID of the Process Group to start from, defaults to
            the Canvas root
        summary (bool): True to return just the list of relevant
            properties per Port, False for the full listing

    Returns:
        list[PortEntity]
    """
    assert isinstance(pg_id, str), "pg_id should be a string"
    assert isinstance(summary, bool)
    all_ports = list_all_input_ports(pg_id) + list_all_output_ports(pg_id)
    port_list = [x for x in all_ports if x.component.validation_errors]
    if summary:
        out = [
            {
                "id": x.id,
                "name": x.component.name,
                "type": x.component.type,
                "summary": x.component.validation_errors,
            }
            for x in port_list
        ]
    else:
        out = port_list
    return out


def list_sensitive_processors(pg_id="root", summary=False):
    """
    Returns a flattened list of all Processors on the canvas which have
    sensitive properties that would need to be managed during deployment

    Args:
        pg_id (str): The UUID of the Process Group to start from, defaults to
            the Canvas root
        summary (bool): True to return just the list of relevant
            properties per Processor, False for the full listing

    Returns:
        list[ProcessorEntity] or list(dict)
    """
    assert isinstance(pg_id, str), "pg_id should be a string"
    assert isinstance(summary, bool)
    cache = nipyapi.config.cache.get("list_sensitive_processors")
    if not cache:
        cache = []
    matches = []
    proc_list = list_all_processors(pg_id)
    for proc in proc_list:
        if proc.component.type in cache:
            matches.append(proc)
        else:
            sensitive_test = False
            for _, detail in proc.component.config.descriptors.items():
                if detail.sensitive is True:
                    sensitive_test = True
                    break
            if sensitive_test:
                matches.append(proc)
                cache.append(str(proc.component.type))
    if cache:
        nipyapi.config.cache["list_sensitive_processors"] = cache
    if summary:
        return [
            {x.id: [p for p, q in x.component.config.descriptors.items() if q.sensitive is True]}
            for x in matches
        ]
    return matches


def list_all_processors(pg_id="root"):
    """
    Returns a flat list of all Processors under the provided Process Group

    Args:
        pg_id (str): The UUID of the Process Group to start from, defaults to
            the Canvas root

    Returns:
         list[ProcessorEntity]
    """
    assert isinstance(pg_id, str), "pg_id should be a string"

    targets = nipyapi.nifi.ProcessGroupsApi().get_processors(
        id=pg_id, include_descendant_groups=True
    )
    return targets.processors


def schedule_process_group(process_group_id, scheduled, greedy=True, identifier_type="auto"):
    """
    Start or Stop a Process Group and all components.

    Note that this doesn't guarantee that all components have started, as
    some may be in Invalid states.

    Args:
        process_group_id (str or ProcessGroupEntity): The target Process Group,
            as a UUID string, process group name, or ProcessGroupEntity object.
        scheduled (bool or str): True/False for RUNNING/STOPPED, or one of
            "RUNNING", "STOPPED".
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
         (bool): True of successfully scheduled, False if not

    Raises:
        TypeError: If process_group_id is not a string or ProcessGroupEntity.
        ValueError: If process group not found, multiple matches found,
            scheduled is not a bool or valid state string, or a stop's threads
            do not halt within config.long_max_wait (the error names the
            processors still running threads).

    """
    process_group = nipyapi.utils.resolve_entity(
        process_group_id,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    process_group_id = process_group.id

    # Normalize scheduled to a state string
    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "RUNNING", "STOPPED", ("RUNNING", "STOPPED")
    )

    def _running_schedule_process_group(pg_id_):
        test_obj = nipyapi.nifi.ProcessGroupsApi().get_process_group(pg_id_)
        if test_obj.status.aggregate_snapshot.active_thread_count == 0:
            return True
        return False

    result = schedule_components(pg_id=process_group_id, scheduled=target_state)
    # If we stopped the process group, wait for its processor threads to halt
    if result and target_state == "STOPPED":
        try:
            nipyapi.utils.wait_to_complete(
                _running_schedule_process_group,
                process_group_id,
                nipyapi_max_wait=nipyapi.config.long_max_wait,
            )
        except ValueError as e:
            busy = [
                f"{p.component.name} (id={p.id})"
                for p in list_all_processors(process_group_id)
                if p.status.aggregate_snapshot.active_thread_count
            ]
            raise ValueError(
                f"Process Group {process_group_id} did not stop within "
                f"{nipyapi.config.long_max_wait}s; processors with active threads: "
                f"{', '.join(busy) or 'none reported'}"
            ) from e
    return result


def delete_process_group(
    process_group, force=False, refresh=True, greedy=True, identifier_type="auto"
):
    """
    Deletes a given Process Group, with optional prejudice.

    Args:
        process_group (ProcessGroupEntity or str): The target Process Group,
            as a ProcessGroupEntity object, process group ID, or name.
        force (bool): Stop, purge and clean the target Process Group before
            deletion.
        refresh (bool): Whether to refresh the state first
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
         (ProcessGroupEntity: The updated object state

    Raises:
        TypeError: If process_group is not a string or ProcessGroupEntity.
        ValueError: If process group not found or multiple matches found, or
            NiFi refuses the delete. With force, the error names the processors
            or controller services that did not stop or disable in time.

    """
    process_group = nipyapi.utils.resolve_entity(
        process_group,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    assert isinstance(force, bool)
    assert isinstance(refresh, bool)
    pg_id = process_group.id
    if refresh or force:
        target = nipyapi.nifi.ProcessGroupsApi().get_process_group(pg_id)
    else:
        target = process_group
    try:
        return nipyapi.nifi.ProcessGroupsApi().remove_process_group(
            id=target.id, version=target.revision.version, client_id=target.revision.client_id
        )
    except nipyapi.nifi.rest.ApiException as e:
        if force:
            # Retrieve parent process group
            parent_pg_id = nipyapi.canvas.get_process_group(pg_id, "id").component.parent_group_id
            # Stop, drop, and roll.
            purge_process_group(target, stop=True)
            # Remove inbound connections
            for con in list_all_connections(parent_pg_id):
                if pg_id in [con.destination_group_id, con.source_group_id]:
                    delete_connection(con)
            # Disable all Controller Services inside the PG
            schedule_all_controllers(pg_id, scheduled=False, include_ancestors=False)

            # have to refresh revision after changes
            target = nipyapi.nifi.ProcessGroupsApi().get_process_group(pg_id)
            with nipyapi.utils.rest_exceptions():
                return nipyapi.nifi.ProcessGroupsApi().remove_process_group(
                    id=target.id,
                    version=target.revision.version,
                    client_id=target.revision.client_id,
                )
        raise ValueError(e.body) from e


def create_process_group(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    parent_pg, new_pg_name, location=None, comment="", greedy=True, identifier_type="auto"
):
    """
    Creates a new Process Group with the given name under the provided parent
    Process Group at the given Location

    Args:
        parent_pg (str or ProcessGroupEntity): The parent Process Group,
            as a ProcessGroupEntity object, process group ID, or name.
            Use "root" for the root canvas.
        new_pg_name (str): The name of the new Process Group
        location (tuple[x, y], optional): the x,y coordinates to place the new
            Process Group. If None, uses layout.suggest_pg_position() to find
            a non-overlapping position.
        comment (str): Entry for the Comments field
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
         :class:`~nipyapi.nifi.models.ProcessGroupEntity`: The new Process Group

    Raises:
        TypeError: If parent_pg is not a string or ProcessGroupEntity.
        ValueError: If parent process group not found or multiple matches found.

    """
    parent_pg = nipyapi.utils.resolve_entity(
        parent_pg,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    parent_id = parent_pg.id
    assert isinstance(new_pg_name, str)
    if location is None:
        location = nipyapi.layout.suggest_pg_position(parent_id)
    assert isinstance(location, tuple)
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessGroupsApi().create_process_group(
            id=parent_id,
            body=nipyapi.nifi.ProcessGroupEntity(
                revision={"version": 0},
                component=nipyapi.nifi.ProcessGroupDTO(
                    name=new_pg_name,
                    position=nipyapi.nifi.PositionDTO(x=float(location[0]), y=float(location[1])),
                    comments=comment,
                ),
            ),
        )


def list_all_processor_types():
    """
    Produces the list of all available processor types in the NiFi instance

    Returns:
         list(ProcessorTypesEntity): A native datatype containing the
         processors list

    """
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.FlowApi().get_processor_types()


def get_processor_type(identifier, identifier_type="name", greedy=True):
    """
    Gets the abstract object describing a Processor, or list thereof

    Args:
        identifier (str): the string to filter the list for
        identifier_type (str): the field to filter on, set in config.py
        greedy (bool): False for exact match, True for greedy match

    Returns:
        None for no matches, Single Object for unique match,
        list(Objects) for multiple matches

    """
    with nipyapi.utils.rest_exceptions():
        obj = list_all_processor_types().processor_types
    if obj:
        return nipyapi.utils.filter_obj(obj, identifier, identifier_type, greedy=greedy)
    return obj


def get_processor_docs(processor):
    """
    Get detailed documentation for a processor, including properties, use cases, and tags.

    This function retrieves the full ProcessorDefinition from NiFi, which contains
    comprehensive documentation useful for understanding processor capabilities
    and configuration options.

    Args:
        processor (ProcessorEntity or DocumentedTypeDTO or str): An existing processor,
            a processor type from get_processor_type(), or a type name string
            (e.g., "GenerateFlowFile" or full qualified name).

    Returns:
        :class:`~nipyapi.nifi.models.ProcessorDefinition`: Processor documentation
            including property_descriptors, tags, supported_relationships,
            multi_processor_use_cases, dynamic_properties, and more.
        None: If processor type not found.

    Example::

        # From existing processor
        proc = nipyapi.canvas.get_processor("MyProcessor")
        docs = nipyapi.canvas.get_processor_docs(proc)
        print(docs.tags)  # ['record', 'update', 'json', ...]
        print(docs.property_descriptors.keys())

        # From processor type
        proc_type = nipyapi.canvas.get_processor_type("UpdateRecord")
        docs = nipyapi.canvas.get_processor_docs(proc_type)

        # From type name string
        docs = nipyapi.canvas.get_processor_docs("GenerateFlowFile")

    """
    # Extract bundle info based on input type
    if isinstance(processor, nipyapi.nifi.ProcessorEntity):
        bundle = processor.component.bundle
        proc_type = processor.component.type
    elif isinstance(processor, nipyapi.nifi.DocumentedTypeDTO):
        bundle = processor.bundle
        proc_type = processor.type
    elif isinstance(processor, str):
        # Look up processor type by name
        proc_type_obj = get_processor_type(processor, identifier_type="name", greedy=False)
        if proc_type_obj is None:
            # Try greedy match
            proc_type_obj = get_processor_type(processor, identifier_type="name", greedy=True)
        if proc_type_obj is None:
            return None
        if isinstance(proc_type_obj, list):
            proc_type_obj = proc_type_obj[0]  # Take first match
        bundle = proc_type_obj.bundle
        proc_type = proc_type_obj.type
    else:
        raise ValueError(
            f"processor must be ProcessorEntity, DocumentedTypeDTO, or str, "
            f"got: {type(processor).__name__}"
        )

    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.FlowApi().get_processor_definition(
            group=bundle.group,
            artifact=bundle.artifact,
            version=bundle.version,
            type=proc_type,
        )


def create_processor(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    parent_pg, processor, location, name=None, config=None, greedy=True, identifier_type="auto"
):
    """
    Instantiates a given processor on the canvas

    Args:
        parent_pg (str or ProcessGroupEntity): The parent Process Group,
            as a ProcessGroupEntity object, process group ID, or name.
        processor (DocumentedTypeDTO): The abstract processor type object to be
            instantiated
        location (tuple[x, y]): The location coordinates
        name (Optional [str]):  The name for the new Processor
        config (Optional [ProcessorConfigDTO]): A configuration object for the
            new processor
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
         :class:`~nipyapi.nifi.models.ProcessorEntity`: The new Processor

    Raises:
        TypeError: If parent_pg is not a string or ProcessGroupEntity.
        ValueError: If parent process group not found or multiple matches found.

    """
    parent_pg = nipyapi.utils.resolve_entity(
        parent_pg,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    parent_id = parent_pg.id
    assert isinstance(processor, nipyapi.nifi.DocumentedTypeDTO)
    if name is None:
        processor_name = processor.type.split(".")[-1]
    else:
        processor_name = name
    if config is None:
        target_config = nipyapi.nifi.ProcessorConfigDTO()
    else:
        target_config = config
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessGroupsApi().create_processor(
            id=parent_id,
            body=nipyapi.nifi.ProcessorEntity(
                revision={"version": 0},
                component=nipyapi.nifi.ProcessorDTO(
                    position=nipyapi.nifi.PositionDTO(x=float(location[0]), y=float(location[1])),
                    type=processor.type,
                    bundle=processor.bundle,
                    name=processor_name,
                    config=target_config,
                ),
            ),
        )


@exception_handler(404, None)
def get_processor(identifier, identifier_type="name", greedy=True):
    """
    Filters the list of all Processors against the given identifier string in
    the given identifier_type field

    Args:
        identifier (str): The String to filter against
        identifier_type (str): The field to apply the filter to. Set in
            config.py
        greedy (bool): Whether to exact match (False) or partial match (True)

    Returns:
        None for no matches, Single Object for unique match,
        list(Objects) for multiple matches
    """
    assert isinstance(identifier, str)
    assert identifier_type in ["name", "id"]
    if identifier_type == "id":
        out = nipyapi.nifi.ProcessorsApi().get_processor(identifier)
    else:
        obj = list_all_processors()
        out = nipyapi.utils.filter_obj(obj, identifier, identifier_type, greedy=greedy)
    return out


def delete_processor(processor, refresh=True, force=False):
    """
    Deletes a Processor from the canvas, with optional prejudice.

    Args:
        processor (ProcessorEntity): The processor to delete
        refresh (bool): Whether to refresh the Processor state before action
        force (bool): Whether to stop, purge and remove connections to the
            Processor before deletion. Behavior may change in future releases.

    Returns:
         :class:`~nipyapi.nifi.models.ProcessorEntity`: The updated ProcessorEntity

    """
    assert isinstance(processor, nipyapi.nifi.ProcessorEntity)
    assert isinstance(refresh, bool)
    assert isinstance(force, bool)
    if refresh or force:
        target = get_processor(processor.id, "id")
        if target is None:
            return None  # Processor does not exist
        assert isinstance(target, nipyapi.nifi.ProcessorEntity)
    else:
        target = processor
    if force:
        if not schedule_processor(target, False):
            raise ValueError("Could not prepare processor {0} for deletion".format(target.id))
        inbound_cons = [
            x for x in get_component_connections(processor) if processor.id == x.destination_id
        ]
        for con in inbound_cons:
            delete_connection(con, purge=True)
        # refresh state before trying delete
        target = get_processor(processor.id, "id")
        assert isinstance(target, nipyapi.nifi.ProcessorEntity)
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessorsApi().delete_processor(
            id=target.id, version=target.revision.version
        )


def schedule_components(pg_id, scheduled, components=None):
    """
    Change the scheduled target state of a list of components within a Process Group.

    Note that this does not guarantee that components will be Started or
    Stopped afterwards, merely that they will have their scheduling updated.

    This function only supports RUNNING and STOPPED states. For RUN_ONCE,
    use :func:`schedule_processor` on individual processors.

    Args:
        pg_id (str): The UUID of the parent Process Group
        scheduled (bool or str): True/False for RUNNING/STOPPED, or one of
            "RUNNING", "STOPPED".
        components (list[ComponentType]): The list of Component Entities to
            schedule, e.g. ProcessorEntity's. If None, schedules all
            components in the Process Group.

    Returns:
        bool: True for success, False for failure

    Raises:
        ValueError: If scheduled is not a bool or valid state string.

    """
    assert isinstance(get_process_group(pg_id, "id"), nipyapi.nifi.ProcessGroupEntity)
    assert components is None or isinstance(components, list)

    # Normalize scheduled to a state string
    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "RUNNING", "STOPPED", ("RUNNING", "STOPPED")
    )
    body = nipyapi.nifi.ScheduleComponentsEntity(id=pg_id, state=target_state)
    if components:
        body.components = {i.id: i.revision for i in components}
    with nipyapi.utils.rest_exceptions():
        result = nipyapi.nifi.FlowApi().schedule_components(id=pg_id, body=body)
    if result.state == target_state:
        return True
    return False


def schedule_processor(processor, scheduled, refresh=True, greedy=True, identifier_type="auto"):
    """
    Set a Processor to Start, Stop, Disable, or Run Once.

    Note that this doesn't guarantee that it will change state, merely that
    it will be instructed to try. Some effort is made to wait and see if the
    processor reaches the target state.

    Args:
        processor (str or ProcessorEntity): The Processor,
            as a ProcessorEntity object, processor ID, or processor name.
        scheduled (bool or str): True/False for RUNNING/STOPPED, or one of
            "RUNNING", "STOPPED", "DISABLED", "RUN_ONCE".
        refresh (bool): Whether to refresh the object before action.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        bool: True for success, False for failure.

    Raises:
        TypeError: If processor is not a string or ProcessorEntity.
        ValueError: If processor not found, multiple matches found, or
            scheduled is not a bool or valid state string.

    Example::

        # Start a processor by ID
        nipyapi.canvas.schedule_processor("<processor-id>", True)

        # Start a processor object (backwards compatible)
        nipyapi.canvas.schedule_processor(proc, True)

        # Stop a processor
        nipyapi.canvas.schedule_processor(proc, False)

        # Disable a processor (prevents starting, useful for maintenance)
        nipyapi.canvas.schedule_processor(proc, "DISABLED")

        # Run once - executes one scheduling cycle then stops
        nipyapi.canvas.schedule_processor(proc, "RUN_ONCE")
    """
    processor = nipyapi.utils.resolve_entity(
        processor,
        get_processor,
        nipyapi.nifi.ProcessorEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    assert isinstance(refresh, bool)

    # Normalize scheduled to a state string
    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "RUNNING", "STOPPED", ("RUNNING", "STOPPED", "DISABLED", "RUN_ONCE")
    )

    def _check_processor_state(processor_id, target):
        """Check if processor has reached the target state."""
        test_obj = nipyapi.canvas.get_processor(processor_id, "id")
        state = test_obj.component.state
        threads = test_obj.status.aggregate_snapshot.active_thread_count

        if target == "RUN_ONCE":
            # RUN_ONCE completes when state returns to STOPPED with no threads
            if state == "STOPPED" and threads == 0:
                return True
        elif target == "STOPPED":
            # STOPPED checks thread count (state changes before threads finish)
            if threads == 0:
                return True
        elif state == target:
            # RUNNING, DISABLED just check state directly
            return True

        log.info(
            "Processor not in target state %s, current: state=%s threads=%s",
            target,
            state,
            threads,
        )
        return False

    if refresh:
        target = nipyapi.canvas.get_processor(processor.id, "id")
        assert isinstance(target, nipyapi.nifi.ProcessorEntity)
    else:
        target = processor

    # Use direct processor API for all state changes (handles all transitions
    # including from DISABLED state, which schedule_components cannot handle).
    # Already in the target state (as just re-read): no request, only the wait for its threads.
    if not refresh or target.component.state != target_state or target_state == "RUN_ONCE":
        body = nipyapi.nifi.ProcessorRunStatusEntity(revision=target.revision, state=target_state)
        with nipyapi.utils.rest_exceptions():
            nipyapi.nifi.ProcessorsApi().update_run_status5(body=body, id=target.id)

    # Wait for target state
    return nipyapi.utils.wait_to_complete(_check_processor_state, target.id, target_state)


def schedule_port(port, scheduled, refresh=True, greedy=True, identifier_type="auto"):
    """
    Set a Port to Start, Stop, or Disable.

    Note that this doesn't guarantee that it will change state, merely that
    it will be instructed to try. Some effort is made to wait and see if the
    port reaches the target state.

    Args:
        port (str or PortEntity): The Port, as a PortEntity object, port ID,
            or port name.
        scheduled (bool or str): True/False for RUNNING/STOPPED, or one of
            "RUNNING", "STOPPED", "DISABLED".
        refresh (bool): Whether to refresh the object before action.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        bool: True for success, False for failure.

    Raises:
        TypeError: If port is not a string or PortEntity.
        ValueError: If port not found, multiple matches found, or
            scheduled is not a bool or valid state string.

    Example::

        # Start a port by ID
        nipyapi.canvas.schedule_port("<port-id>", True)

        # Start a port object
        nipyapi.canvas.schedule_port(port, True)

        # Stop a port
        nipyapi.canvas.schedule_port(port, False)

        # Disable a port
        nipyapi.canvas.schedule_port(port, "DISABLED")
    """
    port = nipyapi.utils.resolve_entity(
        port,
        get_port,
        nipyapi.nifi.PortEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    assert isinstance(refresh, bool)

    # Normalize scheduled to a state string
    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "RUNNING", "STOPPED", ("RUNNING", "STOPPED", "DISABLED")
    )

    def _check_port_state(port_id_, target_):
        """Check if port has reached the target state."""
        test_obj = get_port(port_id_, identifier_type="id")
        if test_obj.component.state == target_:
            return True
        log.info("Port not in target state, current state %s", test_obj.component.state)
        return False

    if refresh:
        target = get_port(port.id, identifier_type="id")
        assert isinstance(target, nipyapi.nifi.PortEntity)
    else:
        target = port

    is_input = "INPUT" in target.port_type

    # Update run status using the appropriate API
    body = nipyapi.nifi.PortRunStatusEntity(revision=target.revision, state=target_state)
    with nipyapi.utils.rest_exceptions():
        if is_input:
            nipyapi.nifi.InputPortsApi().update_run_status3(body=body, id=target.id)
        else:
            nipyapi.nifi.OutputPortsApi().update_run_status4(body=body, id=target.id)

    # Wait for target state
    return nipyapi.utils.wait_to_complete(_check_port_state, target.id, target_state)


def update_process_group(pg, update, refresh=True, greedy=True, identifier_type="auto"):
    """
    Updates a given Process Group.

    Args:
        pg (ProcessGroupEntity or str): The Process Group to target for update,
            as a ProcessGroupEntity object, process group ID, or name.
        update (dict): key:value pairs to update (e.g., name, comments)
        refresh (bool): Whether to refresh the Process Group before
          applying the update
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        :class:`~nipyapi.nifi.models.ProcessGroupEntity`: The updated ProcessGroupEntity

    Raises:
        TypeError: If pg is not a string or ProcessGroupEntity.
        ValueError: If process group not found or multiple matches found.

    Example::

        # Rename a process group
        nipyapi.canvas.update_process_group(pg, {'name': 'New Name'})

        # Update comments
        nipyapi.canvas.update_process_group(pg, {'comments': 'Updated'})

    """
    pg = nipyapi.utils.resolve_entity(
        pg,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    with nipyapi.utils.rest_exceptions():
        if refresh:
            pg = get_process_group(pg.id, "id")
        return nipyapi.nifi.ProcessGroupsApi().update_process_group(
            id=pg.id,
            body=nipyapi.nifi.ProcessGroupEntity(
                component=nipyapi.nifi.ProcessGroupDTO(id=pg.id, **update),
                id=pg.id,
                revision=pg.revision,
            ),
        )


def _prepare_component_config(descriptors, component_type, dto_class, properties, allow_dynamic):
    """
    Internal helper for prepare_processor_config and prepare_controller_config.

    Consolidates the common validation and DTO preparation logic.

    Args:
        descriptors (dict): Dict of property descriptors from the component
        component_type (str): String type name for error messages
        dto_class (type): The DTO class to instantiate (ProcessorConfigDTO or
            ControllerServiceDTO)
        properties (dict or None): Dict of property key -> value, or None for
            discovery mode
        allow_dynamic (bool): Whether to skip validation

    Returns:
        list[str]: If properties is None, returns list of valid static property keys.
        dto_class: If properties provided, returns instance with properties set.
    """
    valid_keys = [key for key, desc in descriptors.items() if not desc.dynamic]

    if properties is None:
        return valid_keys

    if not allow_dynamic:
        invalid_keys = set(properties.keys()) - set(valid_keys)
        if invalid_keys:
            raise ValueError(
                f"Property keys not in static descriptors: {sorted(invalid_keys)}\n"
                f"Valid static keys for {component_type}:\n"
                f"  {sorted(valid_keys)}\n"
                f"Use allow_dynamic=True to create dynamic properties intentionally."
            )

    return dto_class(properties=properties)


def prepare_processor_config(processor, properties=None, allow_dynamic=False):
    """
    Discover valid property keys or prepare a validated ProcessorConfigDTO.

    Two modes based on whether properties is provided:
    - Discovery: Call with just processor to get list of valid property keys
    - Prepare: Call with properties dict to get validated ProcessorConfigDTO

    This helps prevent silent creation of dynamic properties from typos or
    guessed property names. NiFi accepts any property name and silently creates
    dynamic properties for unknown keys, which can cause hard-to-debug issues.

    Property Value Semantics:
        - ``value`` (string): Set property to that value
        - ``''`` (empty string): Set property to empty string
        - ``None``: For static properties, clears/unsets the value.
          For dynamic properties, **deletes the property entirely**.

    Args:
        processor (ProcessorEntity or str): The processor to inspect, as a
            ProcessorEntity object, processor ID, or processor name.
        properties (dict, optional): Property key -> value mapping. If None,
            returns list of valid property keys (discovery mode).
        allow_dynamic (bool): If True, skip validation. Use for processors
            like UpdateAttribute that expect dynamic properties. Default False.

    Returns:
        list[str]: If properties is None, returns list of valid property keys.
        ProcessorConfigDTO: If properties provided, returns validated DTO
            ready to pass to update_processor().

    Raises:
        ValueError: If any property key not found in processor's descriptors
            (unless allow_dynamic=True). Error includes list of valid keys.

    Example - Discovery::

        >>> keys = nipyapi.canvas.prepare_processor_config(proc)
        ['SQL Query', 'Database Connection Pooling Service', 'Max Wait Time', ...]

    Example - Prepare::

        >>> config = nipyapi.canvas.prepare_processor_config(proc, {
        ...     'SQL Query': 'SELECT * FROM users',
        ...     'Database Connection Pooling Service': controller.id
        ... })
        >>> nipyapi.canvas.update_processor(proc, update=config, auto_stop=True)

    Example - Dynamic properties (UpdateAttribute)::

        >>> config = nipyapi.canvas.prepare_processor_config(proc, {
        ...     'my.custom.attr': '${filename}'
        ... }, allow_dynamic=True)

    Example - Clear static property::

        >>> config = nipyapi.canvas.prepare_processor_config(proc, {
        ...     'Custom Text': None  # Clears to unset state
        ... })

    Example - Delete dynamic property::

        >>> config = nipyapi.canvas.prepare_processor_config(proc, {
        ...     'my.custom.attr': None  # Removes the dynamic property entirely
        ... }, allow_dynamic=True)
    """
    processor = nipyapi.utils.resolve_entity(
        processor,
        get_processor,
        nipyapi.nifi.ProcessorEntity,
        strict=True,
    )
    return _prepare_component_config(
        processor.component.config.descriptors,
        processor.component.type,
        nipyapi.nifi.ProcessorConfigDTO,
        properties,
        allow_dynamic,
    )


def prepare_controller_config(controller, properties=None, allow_dynamic=False):
    """
    Discover valid property keys or prepare a validated ControllerServiceDTO.

    Two modes based on whether properties is provided:
    - Discovery: Call with just controller to get list of valid property keys
    - Prepare: Call with properties dict to get validated ControllerServiceDTO

    This helps prevent silent creation of dynamic properties from typos or
    guessed property names.

    Property Value Semantics:
        - ``value`` (string): Set property to that value
        - ``''`` (empty string): Set property to empty string
        - ``None``: For static properties, clears/unsets the value.
          For dynamic properties, **deletes the property entirely**.

    Args:
        controller (ControllerServiceEntity or str): The controller to inspect,
            as a ControllerServiceEntity object, controller ID, or controller name.
        properties (dict, optional): Property key -> value mapping. If None,
            returns list of valid property keys (discovery mode).
        allow_dynamic (bool): If True, skip validation. Default False.

    Returns:
        list[str]: If properties is None, returns list of valid property keys.
        ControllerServiceDTO: If properties provided, returns validated DTO
            ready to pass to update_controller().

    Raises:
        ValueError: If any property key not found in controller's descriptors
            (unless allow_dynamic=True). Error includes list of valid keys.

    Example - Discovery::

        >>> keys = nipyapi.canvas.prepare_controller_config(cs)
        ['Schema Access Strategy', 'Schema Registry', 'Schema Name', ...]

    Example - Prepare::

        >>> config = nipyapi.canvas.prepare_controller_config(cs, {
        ...     'Schema Access Strategy': 'schema-name'
        ... })
        >>> nipyapi.canvas.update_controller(cs, update=config)

    Example - Clear property::

        >>> config = nipyapi.canvas.prepare_controller_config(cs, {
        ...     'Schema Name': None  # Clears to unset state
        ... })
    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
    )
    return _prepare_component_config(
        controller.component.descriptors,
        controller.component.type,
        nipyapi.nifi.ControllerServiceDTO,
        properties,
        allow_dynamic,
    )


def update_processor(processor, update=None, name=None, refresh=True, auto_stop=False):
    """
    Updates a Processor's configuration and/or name.

    For configuration changes, pass a ProcessorConfigDTO:
        nifi.ProcessorConfigDTO(scheduling_period='3s')

    For renaming, pass the new name. Both can be provided together.

    Processors must be stopped for certain updates (including renaming).
    If auto_stop is True (default), the processor will be stopped before
    updating and restarted afterward if it was originally running.

    Args:
        processor (ProcessorEntity): The Processor to target for update
        update (ProcessorConfigDTO, optional): Configuration parameters to update
        name (str, optional): New name for the processor
        refresh (bool): Whether to refresh the Processor object state
            before applying the update. Default True.
        auto_stop (bool): If True, automatically stop the processor before
            updating and restart afterward if it was running. Default False.

    Returns:
        :class:`~nipyapi.nifi.models.ProcessorEntity`: The updated ProcessorEntity

    Raises:
        ValueError: If neither update nor name is provided, or if update is not
            a ProcessorConfigDTO, or if processor is running and auto_stop=False.
    """
    if update is None and name is None:
        raise ValueError("Must provide 'update' (ProcessorConfigDTO) and/or 'name'")
    if update is not None and not isinstance(update, nipyapi.nifi.ProcessorConfigDTO):
        raise ValueError("update param is not an instance of nifi.ProcessorConfigDTO")

    with nipyapi.utils.rest_exceptions():
        if refresh:
            processor = get_processor(processor.id, "id")

        was_running = processor.component.state == "RUNNING"

        if was_running and not auto_stop:
            raise ValueError(
                f"Processor '{processor.component.name}' is running. "
                "Stop it first or set auto_stop=True."
            )

        # Stop if running
        if was_running:
            schedule_processor(processor, scheduled=False, refresh=True)
            processor = get_processor(processor.id, "id")

        # Build the update DTO with whatever fields are provided
        dto_kwargs = {"id": processor.component.id}
        if name is not None:
            dto_kwargs["name"] = name
        if update is not None:
            dto_kwargs["config"] = update

        result = nipyapi.nifi.ProcessorsApi().update_processor(
            id=processor.id,
            body=nipyapi.nifi.ProcessorEntity(
                id=processor.id,
                revision=processor.revision,
                component=nipyapi.nifi.ProcessorDTO(**dto_kwargs),
            ),
        )

        # Restart if it was running
        if was_running:
            schedule_processor(result, scheduled=True, refresh=True)
            result = get_processor(result.id, "id")

        return result


def create_connection(source, target, relationships=None, name=None, bends=None):
    """
    Creates a connection between two objects for the given relationships

    Args:
        source: Object to initiate the connection, e.g. ProcessorEntity
        target: Object to terminate the connection, e.g. FunnelEntity
        relationships (list): list of strings of relationships to connect, may
            be collected from the object 'relationships' property (optional)
        name (str): Defaults to None, String of Name for Connection (optional)
        bends (list): List of PositionDTO or (x, y) tuples for connection bends.
            For self-loop connections (source == target), bends are auto-calculated
            if not provided, to ensure the loop renders correctly in the UI.

    Returns:
        :class:`~nipyapi.nifi.models.ConnectionEntity`: for the created connection

    """
    # determine source and destination strings by class supplied
    source_type = nipyapi.utils.infer_object_label_from_class(source)
    target_type = nipyapi.utils.infer_object_label_from_class(target)
    if source_type not in ["OUTPUT_PORT", "INPUT_PORT", "FUNNEL"]:
        source_rels = [x.name for x in source.component.relationships]
        if relationships:
            assert all(i in source_rels for i in relationships), (
                "One or more relationships [{0}] not in list of valid "
                "Source Relationships [{1}]".format(str(relationships), str(source_rels))
            )
        else:
            # if no relationships supplied, we connect them all
            relationships = source_rels

    # Auto-calculate bends for self-loop connections if not provided.
    # Without bends, self-loops render incorrectly in the UI (zero-length line).
    # Bend offsets derived from empirical analysis in layout module.
    if source.id == target.id and bends is None:
        # Self-loop: create bends to the right of the processor
        # Offsets: X +477 (processor width + margin), Y +39 and +89 (bracket center)
        src_x = source.position.x
        src_y = source.position.y
        bends = [
            nipyapi.nifi.PositionDTO(x=src_x + 477, y=src_y + 39),
            nipyapi.nifi.PositionDTO(x=src_x + 477, y=src_y + 89),
        ]

    # Convert tuple bends to PositionDTO if needed
    if bends:
        bend_dtos = []
        for b in bends:
            if isinstance(b, tuple):
                # pylint: disable=unsubscriptable-object
                bend_dtos.append(nipyapi.nifi.PositionDTO(x=float(b[0]), y=float(b[1])))
            else:
                bend_dtos.append(b)
        bends = bend_dtos

    if source_type == "OUTPUT_PORT":
        # the hosting process group for an Output port connection to another
        # process group is the common parent process group
        parent_pg = get_process_group(source.component.parent_group_id, "id")
        if parent_pg.id == get_root_pg_id():
            parent_id = parent_pg.id
        else:
            parent_id = parent_pg.component.parent_group_id
    else:
        parent_id = source.component.parent_group_id
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessGroupsApi().create_connection(
            id=parent_id,
            body=nipyapi.nifi.ConnectionEntity(
                revision=nipyapi.nifi.RevisionDTO(version=0),
                source_type=source_type,
                destination_type=target_type,
                component=nipyapi.nifi.ConnectionDTO(
                    source=nipyapi.nifi.ConnectableDTO(
                        id=source.id, group_id=source.component.parent_group_id, type=source_type
                    ),
                    name=name,
                    destination=nipyapi.nifi.ConnectableDTO(
                        id=target.id, group_id=target.component.parent_group_id, type=target_type
                    ),
                    selected_relationships=relationships,
                    bends=bends,
                ),
            ),
        )


def delete_connection(connection, purge=False):
    """
    Deletes a connection, optionally purges it first

    Args:
        connection (ConnectionEntity): Connection to delete
        purge (bool): True to Purge, Defaults to False

    Returns:
        :class:`~nipyapi.nifi.models.ConnectionEntity`: the modified Connection

    """
    assert isinstance(connection, nipyapi.nifi.ConnectionEntity)
    if purge:
        purge_connection(connection.id)
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ConnectionsApi().delete_connection(
            id=connection.id, version=connection.revision.version
        )


def list_all_connections(pg_id="root", descendants=True):
    """
    Lists all connections for a given Process Group ID

    Args:
        pg_id (str): ID of the Process Group to retrieve Connections from
        descendants (bool): True to recurse child PGs, False to not

    Returns:
        (list): List of ConnectionEntity objects

    """
    return list_all_by_kind("connections", pg_id, descendants)


def get_connection(connection):
    """
    Get a connection by ID or refresh a ConnectionEntity.

    Args:
        connection: Either a connection UUID (str) or a ConnectionEntity object.
            If a ConnectionEntity is provided, fetches a fresh copy (useful for
            getting the latest revision before updates).

    Returns:
        ConnectionEntity: The requested connection

    Example::

        # Fetch by ID
        conn = nipyapi.canvas.get_connection("abc-123-uuid")

        # Refresh an existing entity
        fresh_conn = nipyapi.canvas.get_connection(conn)
    """
    # Accept ID string or ConnectionEntity
    if isinstance(connection, nipyapi.nifi.ConnectionEntity):
        connection = connection.id
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ConnectionsApi().get_connection(connection)


def update_connection(connection, name=None, bends=None, refresh=True):
    """
    Update a connection's configuration.

    Only parameters explicitly provided will be updated. To clear bends,
    pass an empty list.

    Args:
        connection (ConnectionEntity or str): ConnectionEntity or connection ID to update.
        name (str or None): New name for the connection, or None to leave unchanged.
        bends (list or None): Bend points as list of PositionDTO or (x, y) tuples.
            None keeps existing bends, [] clears all bends, [...] sets specific points.
        refresh (bool): Whether to refresh the connection before updating.

    Returns:
        ConnectionEntity: The updated connection

    Example::

        # Clear all bends from a connection
        updated = nipyapi.canvas.update_connection(conn, bends=[])

        # Clear bends by connection ID
        updated = nipyapi.canvas.update_connection("abc-123-uuid", bends=[])

        # Rename a connection
        updated = nipyapi.canvas.update_connection(conn, name="Primary Path")

        # Set specific bend points
        updated = nipyapi.canvas.update_connection(conn, bends=[(500, 300), (500, 400)])
    """
    # Accept ID or object
    if isinstance(connection, str):
        connection = get_connection(connection)

    assert isinstance(connection, nipyapi.nifi.ConnectionEntity)

    if refresh:
        connection = get_connection(connection.id)

    # Determine updated values (None means keep existing)
    updated_name = connection.component.name if name is None else name
    updated_bends = connection.component.bends if bends is None else bends

    # Convert tuple bends to PositionDTO if needed
    if updated_bends:
        bend_dtos = []
        for b in updated_bends:
            if isinstance(b, tuple):
                bend_dtos.append(nipyapi.nifi.PositionDTO(x=float(b[0]), y=float(b[1])))
            else:
                bend_dtos.append(b)
        updated_bends = bend_dtos

    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ConnectionsApi().update_connection(
            id=connection.id,
            body=nipyapi.nifi.ConnectionEntity(
                revision=connection.revision,
                source_type=connection.source_type,
                destination_type=connection.destination_type,
                component=nipyapi.nifi.ConnectionDTO(
                    id=connection.component.id,
                    name=updated_name,
                    source=connection.component.source,
                    destination=connection.component.destination,
                    bends=updated_bends,
                ),
            ),
        )


def get_component_connections(component):
    """
    Returns list of Connections related to a given Component, e.g. Processor

    Args:
        component: Component Object to filter by, e.g. a ProcessorEntity

    Returns:
        (list): List of ConnectionEntity Objects
    """
    assert isinstance(component, nipyapi.nifi.ProcessorEntity)
    return [
        x
        for x in list_all_connections(pg_id=component.component.parent_group_id)
        if component.id in [x.destination_id, x.source_id]
    ]


def get_flow_components(  # pylint: disable=too-many-locals,too-many-branches
    start_component, pg_id=None
):
    """
    Find all components and connections in a connected flow subgraph.

    Performs a breadth-first traversal of the connection graph to find the
    complete connected subgraph (the 'flow'). Useful for selecting an entire
    flow to move or analyze as a unit. The algorithm fetches all components
    in one API call, builds an adjacency map, then performs BFS from the
    start component to find all reachable nodes.

    Args:
        start_component: Any component entity (processor, funnel, port) to
            start the traversal from
        pg_id: Process group ID containing the flow. If None, inferred from
            start_component.component.parent_group_id

    Returns:
        FlowSubgraph named tuple with 'components' (list of component entities)
        and 'connections' (list of ConnectionEntity objects within the flow).

    Example::

        # Get the complete flow subgraph
        flow = nipyapi.canvas.get_flow_components(proc1)

        # Access components
        for c in flow.components:
            print(c.component.name)

        # Access connections (useful for transpose_flow)
        nipyapi.layout.transpose_flow(
            flow.components, offset=(400, 0), connections=flow.connections
        )
    """
    # Infer pg_id from component if not provided
    if pg_id is None:
        if hasattr(start_component, "component") and hasattr(
            start_component.component, "parent_group_id"
        ):
            pg_id = start_component.component.parent_group_id
        else:
            raise ValueError("Cannot infer pg_id from component. Please provide pg_id explicitly.")

    # Single API call to get all components and connections
    flow = get_flow(pg_id)
    fc = flow.process_group_flow.flow

    # Build lookup map: component_id -> component entity
    # This avoids fetching each component individually
    component_map = {}
    for p in fc.processors or []:
        component_map[p.id] = p
    for f in fc.funnels or []:
        component_map[f.id] = f
    for p in fc.input_ports or []:
        component_map[p.id] = p
    for p in fc.output_ports or []:
        component_map[p.id] = p

    # Build adjacency map from connections (bidirectional for graph walk)
    # adjacency[id] = set of connected component ids
    adjacency = {}
    for conn in fc.connections or []:
        src_id = conn.source_id
        dst_id = conn.destination_id
        # Initialize sets if needed
        if src_id not in adjacency:
            adjacency[src_id] = set()
        if dst_id not in adjacency:
            adjacency[dst_id] = set()
        # Bidirectional edges (we want the full connected subgraph)
        adjacency[src_id].add(dst_id)
        adjacency[dst_id].add(src_id)

    # BFS traversal from start component
    start_id = start_component.id
    visited = set()
    queue = [start_id]

    while queue:
        current_id = queue.pop(0)
        if current_id in visited:
            continue
        visited.add(current_id)
        # Add all connected neighbors to queue
        for neighbor_id in adjacency.get(current_id, []):
            if neighbor_id not in visited:
                queue.append(neighbor_id)

    # Build result: components and connections within the flow
    result_components = [component_map[cid] for cid in visited if cid in component_map]

    # Filter connections to those where at least one endpoint is in the flow
    # This includes internal connections and connections to/from the flow boundary
    flow_connections = [
        conn
        for conn in fc.connections or []
        if conn.source_id in visited or conn.destination_id in visited
    ]

    return FlowSubgraph(components=result_components, connections=flow_connections)


def purge_connection(con_id):
    """
    Drops all FlowFiles in a given connection. Waits until the action is
    complete before returning.

    Note that if upstream component isn't stopped, more data may flow into
    the connection after this action.

    Args:
        con_id (str): The UUID of the Connection to be purged

    Returns:
        :class:`~nipyapi.nifi.models.DropRequestDTO`: The completed drop
            request, deleted from the server once finished.

    Raises:
        ValueError: Timeout or the drop request's failure_reason. On timeout the
            unfinished request is left to finish on the server, because deleting
            it would cancel the drop and leave FlowFiles queued.

    """
    api = nipyapi.nifi.FlowFileQueuesApi()
    with nipyapi.utils.rest_exceptions():
        drop_id = api.create_drop_request(con_id).drop_request.id
    return nipyapi.utils.wait_for_request(
        lambda: api.get_drop_request(con_id, drop_id),
        lambda: api.remove_drop_request(con_id, drop_id),
        nipyapi_max_wait=nipyapi.config.long_max_wait,
        request_attr="drop_request",
        complete_attr="finished",
    )


def list_flowfiles(connection, limit=100):
    """
    List FlowFiles waiting in a connection's queue.

    This is a non-destructive operation - FlowFiles remain in the queue.
    Returns basic metadata for each FlowFile; use get_flowfile() to retrieve
    full details including attributes.

    Args:
        connection: Connection ID (str) or ConnectionEntity
        limit: Maximum number of FlowFiles to return (default 100)

    Returns:
        list[:class:`~nipyapi.nifi.models.FlowFileSummaryDTO`]: List of FlowFile
            summaries with uuid, filename, size, queued_duration, etc.
            Returns empty list if queue is empty.

    Example::

        # List FlowFiles in a connection
        conn = nipyapi.canvas.get_connection(connection_id)
        flowfiles = nipyapi.canvas.list_flowfiles(conn)
        for ff in flowfiles:
            print(f"{ff.uuid}: {ff.filename} ({ff.size} bytes, queued {ff.queued_duration}ms)")

        # Get first FlowFile's full details
        if flowfiles:
            details = nipyapi.canvas.get_flowfile(conn, flowfiles[0].uuid)
            print(details.attributes)

    """
    if isinstance(connection, nipyapi.nifi.ConnectionEntity):
        con_id = connection.id
    elif isinstance(connection, str):
        con_id = connection
    else:
        raise ValueError(
            f"connection must be ConnectionEntity or str, got: {type(connection).__name__}"
        )

    def _listing_complete(con_id_, listing_req_):
        test_obj = nipyapi.nifi.FlowFileQueuesApi().get_listing_request(
            con_id_, listing_req_.listing_request.id
        )
        if not test_obj.listing_request.finished:
            return False
        if test_obj.listing_request.failure_reason:
            raise ValueError(
                f"Unable to complete listing request, error: "
                f"{test_obj.listing_request.failure_reason}"
            )
        return test_obj

    with nipyapi.utils.rest_exceptions():
        listing_req = nipyapi.nifi.FlowFileQueuesApi().create_flow_file_listing(con_id)
    assert isinstance(listing_req, nipyapi.nifi.ListingRequestEntity)

    # Wait for listing to complete and get results
    result = nipyapi.utils.wait_to_complete(_listing_complete, con_id, listing_req)

    # Clean up the listing request
    try:
        nipyapi.nifi.FlowFileQueuesApi().delete_listing_request(
            con_id, listing_req.listing_request.id
        )
    except Exception:  # pylint: disable=broad-except
        pass  # Best effort cleanup

    if result and result.listing_request.flow_file_summaries:
        return result.listing_request.flow_file_summaries[:limit]
    return []


def _resolve_flowfile_cluster_node(connection_id, flowfile_uuid, cluster_node_id=None):
    """
    Resolve cluster_node_id for a FlowFile, fetching from queue listing if not provided.

    In clustered NiFi, FlowFile operations require the cluster_node_id to identify
    which node holds the FlowFile. This helper fetches it from the queue listing
    if not explicitly provided.

    Args:
        connection_id: Connection ID string
        flowfile_uuid: UUID of the FlowFile
        cluster_node_id: Optional cluster node ID. If provided, returned as-is.

    Returns:
        str: The cluster_node_id for the FlowFile

    Raises:
        ValueError: If FlowFile not found in queue listing
    """
    if cluster_node_id:
        return cluster_node_id

    summaries = list_flowfiles(connection_id, limit=100)
    matching = [s for s in summaries if s.uuid == flowfile_uuid]
    if matching:
        return matching[0].cluster_node_id

    if summaries:
        raise ValueError(
            f"FlowFile {flowfile_uuid} not found in queue. It may have been processed."
        )
    # Empty queue - return None and let API handle it (may work in standalone NiFi)
    return None


def get_flowfile_details(connection, flowfile_uuid, cluster_node_id=None):
    """
    Get full details for a specific FlowFile, including its attributes.

    This is a non-destructive operation - the FlowFile remains in the queue.

    Args:
        connection: Connection ID (str) or ConnectionEntity
        flowfile_uuid: UUID of the FlowFile to retrieve
        cluster_node_id: Node ID for clustered NiFi. If not provided, will be
            auto-resolved from queue listing (adds one API call).

    Returns:
        :class:`~nipyapi.nifi.models.FlowFileDTO`: FlowFile details including
            attributes dict, filename, size, queued_duration, etc.

    Example::

        # Get FlowFile details
        details = nipyapi.canvas.get_flowfile_details(connection_id, flowfile_uuid)
        print(f"Filename: {details.filename}")
        print(f"Size: {details.size} bytes")
        print(f"Attributes: {details.attributes}")

        # In clustered NiFi, pass the cluster_node_id from listing
        flowfiles = nipyapi.canvas.list_flowfiles(connection_id)
        if flowfiles:
            details = nipyapi.canvas.get_flowfile_details(
                connection_id,
                flowfiles[0].uuid,
                cluster_node_id=flowfiles[0].cluster_node_id
            )

    """
    if isinstance(connection, nipyapi.nifi.ConnectionEntity):
        con_id = connection.id
    elif isinstance(connection, str):
        con_id = connection
    else:
        raise ValueError(
            f"connection must be ConnectionEntity or str, got: {type(connection).__name__}"
        )

    cluster_node_id = _resolve_flowfile_cluster_node(con_id, flowfile_uuid, cluster_node_id)

    with nipyapi.utils.rest_exceptions():
        result = nipyapi.nifi.FlowFileQueuesApi().get_flow_file(
            con_id, flowfile_uuid, cluster_node_id=cluster_node_id
        )
    return result.flow_file


def get_flowfile_content(
    connection, flowfile_uuid, decode="auto", output_file=None, cluster_node_id=None
):
    """
    Download the content of a specific FlowFile.

    This is a non-destructive operation - the FlowFile remains in the queue.

    Args:
        connection (str or ConnectionEntity): Connection ID or ConnectionEntity.
        flowfile_uuid (str): UUID of the FlowFile.
        decode (str): How to decode content: "auto" (mime-based), "text" (UTF-8),
            or "bytes" (raw).
        output_file (None or bool or str): None returns content directly, True saves
            to current dir with FlowFile's filename, str saves to that path/directory.
        cluster_node_id (str or None): Node ID for clustered NiFi. If not provided,
            will be auto-resolved from queue listing (adds one API call).

    Returns:
        If output_file is None: bytes or str (depending on decode)
        If output_file is set: str path where file was saved

    Example::

        # Get content as auto-detected type
        content = nipyapi.canvas.get_flowfile_content(connection_id, flowfile_uuid)

        # Force text decoding
        text = nipyapi.canvas.get_flowfile_content(conn, uuid, decode='text')

        # Save to file using FlowFile's filename
        path = nipyapi.canvas.get_flowfile_content(conn, uuid, output_file=True)
        print(f"Saved to: {path}")

        # Save to specific directory
        path = nipyapi.canvas.get_flowfile_content(conn, uuid, output_file='/tmp/')

        # In clustered NiFi, pass the cluster_node_id from listing
        flowfiles = nipyapi.canvas.list_flowfiles(connection_id)
        if flowfiles:
            content = nipyapi.canvas.get_flowfile_content(
                connection_id,
                flowfiles[0].uuid,
                cluster_node_id=flowfiles[0].cluster_node_id
            )

    """
    if isinstance(connection, nipyapi.nifi.ConnectionEntity):
        con_id = connection.id
    elif isinstance(connection, str):
        con_id = connection
    else:
        raise ValueError(
            f"connection must be ConnectionEntity or str, got: {type(connection).__name__}"
        )

    cluster_node_id = _resolve_flowfile_cluster_node(con_id, flowfile_uuid, cluster_node_id)

    # Get FlowFile details for filename and mime_type
    flowfile = get_flowfile_details(con_id, flowfile_uuid, cluster_node_id=cluster_node_id)

    # Download raw content
    with nipyapi.utils.rest_exceptions():
        response = nipyapi.nifi.FlowFileQueuesApi().download_flow_file_content(
            con_id, flowfile_uuid, cluster_node_id=cluster_node_id, _preload_content=False
        )
    content = response.data

    # Determine if content should be decoded as text
    mime_type = flowfile.mime_type or ""
    text_mime_types = (
        "text/",
        "application/json",
        "application/xml",
        "application/javascript",
        "application/csv",
    )
    is_text = any(mime_type.startswith(t) for t in text_mime_types)

    if decode == "text" or (decode == "auto" and is_text):
        try:
            content = content.decode("utf-8")
        except UnicodeDecodeError:
            # Fall back to bytes if decode fails
            pass

    # Handle output file
    if output_file is not None:
        # Get filename from FlowFile (sanitize to basename only)
        filename = os.path.basename(flowfile.filename) if flowfile.filename else flowfile_uuid

        if output_file is True:
            # Save to current directory
            file_path = filename
        elif os.path.isdir(output_file) or output_file.endswith(os.sep):
            # It's a directory - append filename
            file_path = os.path.join(output_file, filename)
        else:
            # It's an explicit file path
            file_path = output_file

        # Write content using utility function
        nipyapi.utils.fs_write(content, file_path, binary=isinstance(content, bytes))
        return os.path.abspath(file_path)

    return content


def peek_flowfiles(connection, limit=1):
    """
    Convenience function to list and get full details for FlowFiles at front of queue.

    Combines list_flowfiles() and get_flowfile() to return complete FlowFile
    details including attributes for the first N FlowFiles in the queue.

    Args:
        connection: Connection ID (str) or ConnectionEntity
        limit: Number of FlowFiles to retrieve details for (default 1)

    Returns:
        list[:class:`~nipyapi.nifi.models.FlowFileDTO`]: List of FlowFile details
            with full attributes. Returns empty list if queue is empty.

    Example::

        # Peek at the first FlowFile
        flowfiles = nipyapi.canvas.peek_flowfiles(connection_id)
        if flowfiles:
            ff = flowfiles[0]
            print(f"Filename: {ff.filename}")
            print(f"Attributes: {ff.attributes}")

        # Peek at first 5
        flowfiles = nipyapi.canvas.peek_flowfiles(connection_id, limit=5)

    """
    summaries = list_flowfiles(connection, limit=limit)
    if not summaries:
        return []

    # Normalize connection to ID for subsequent calls
    if isinstance(connection, nipyapi.nifi.ConnectionEntity):
        con_id = connection.id
    else:
        con_id = connection

    result = []
    for summary in summaries:
        flowfile = get_flowfile_details(
            con_id, summary.uuid, cluster_node_id=summary.cluster_node_id
        )
        # Preserve cluster_node_id from summary (FlowFileDTO returns None from API)
        flowfile.cluster_node_id = summary.cluster_node_id
        result.append(flowfile)
    return result


def purge_process_group(process_group, stop=False, greedy=True, identifier_type="auto", bulk=False):
    """
    Purges the connections in a given Process Group of FlowFiles, and
    optionally stops it first

    Args:
        process_group (ProcessGroupEntity or str): Target Process Group,
            as a ProcessGroupEntity object, process group ID, or name.
        stop (Optional [bool]): Whether to stop the Process Group before action
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.
        bulk (bool): If True, drop FlowFiles from every connection in the
            Process Group and its child groups with one request.

    Returns:
        (list[DropRequestDTO]): The completed drop requests, each deleted from
            the server once finished: one per connection, or with bulk=True a
            single request for the whole group with aggregate counts. Each
            request's uri names the connection or group it emptied.

    Raises:
        TypeError: If process_group is not a string or ProcessGroupEntity.
        ValueError: If process group not found or multiple matches found,
            or a drop request fails or times out. On timeout the unfinished
            request is left to finish on the server, because deleting it would
            cancel the drop and leave FlowFiles queued.

    """
    process_group = nipyapi.utils.resolve_entity(
        process_group,
        get_process_group,
        nipyapi.nifi.ProcessGroupEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    assert isinstance(stop, bool)
    if stop:
        if not schedule_process_group(process_group.id, False):
            raise ValueError(
                "Unable to stop Process Group {0} for purging".format(process_group.id)
            )
    if bulk:
        api = nipyapi.nifi.ProcessGroupsApi()
        with nipyapi.utils.rest_exceptions():
            drop_id = api.create_empty_all_connections_request(process_group.id).drop_request.id
        return [
            nipyapi.utils.wait_for_request(
                lambda: api.get_drop_all_flowfiles_request(process_group.id, drop_id),
                lambda: api.remove_drop_request1(process_group.id, drop_id),
                nipyapi_max_wait=nipyapi.config.long_max_wait,
                request_attr="drop_request",
                complete_attr="finished",
            )
        ]
    return [purge_connection(con.id) for con in list_all_connections(process_group.id)]


def get_bulletins():
    """
    Retrieves current bulletins (alerts) from the Flow Canvas.

    This is an alias for :func:`nipyapi.bulletins.get_bulletins`.

    Returns:
        (ControllerBulletinsEntity): The native datatype containing a list
            of bulletins
    """
    return nipyapi.bulletins.get_bulletins()


def get_bulletin_board(pg_id=None, source_name=None, message=None, limit=None):
    """
    Retrieves bulletins from the bulletin board with optional filtering.

    This is an alias for :func:`nipyapi.bulletins.get_bulletin_board`.

    Args:
        pg_id (str, optional): Filter to bulletins from this process group ID.
            If None, returns bulletins from all groups.
        source_name (str, optional): Filter by source component name (regex pattern).
        message (str, optional): Filter by message content (regex pattern).
        limit (int, optional): Maximum number of bulletins to return.

    Returns:
        list[BulletinDTO]: List of bulletin objects matching the filters.
            Returns empty list if no bulletins match.
    """
    return nipyapi.bulletins.get_bulletin_board(
        pg_id=pg_id, source_name=source_name, message=message, limit=limit
    )


def create_controller(parent_pg, controller, name=None):
    """
    Creates a new Controller Service in a given Process Group of the given Controller type, with the
    given Name.

    Args:
        parent_pg (:class:`~nipyapi.nifi.models.ProcessGroupEntity`): Target Parent PG
        controller (:class:`~nipyapi.nifi.models.DocumentedTypeDTO`): Type of Controller to create,
            found via the list_all_controller_types method
        name (str, optional): Name for the new Controller as a String. If not provided,
            defaults to the short type name (e.g., "JsonTreeReader").

    Returns:
        :class:`~nipyapi.nifi.models.ControllerServiceEntity`: The created controller service

    """
    assert isinstance(controller, nipyapi.nifi.DocumentedTypeDTO)
    assert isinstance(parent_pg, nipyapi.nifi.ProcessGroupEntity)
    assert name is None or isinstance(name, str)
    # Default name to short type name if not provided (consistent with create_processor)
    if name is None:
        controller_name = controller.type.split(".")[-1]
    else:
        controller_name = name
    with nipyapi.utils.rest_exceptions():
        # NiFi 2.x creates a PG-scoped Controller Service via ProcessGroupsApi
        return nipyapi.nifi.ProcessGroupsApi().create_controller_service1(
            id=parent_pg.id,
            body=nipyapi.nifi.ControllerServiceEntity(
                revision={"version": 0},
                component=nipyapi.nifi.ControllerServiceDTO(
                    bundle=controller.bundle,
                    type=controller.type,
                    name=controller_name,
                ),
            ),
        )


def _controller_type_for_create(controller_type, bundle=None):
    """Return the installed DocumentedTypeDTO to create a controller service from.

    The exact type lookup returns a list when several versions are installed; NiFi
    would refuse a create without a bundle, so one must be chosen. bundle is a
    BundleDTO or its dict form, as found on the type entries.
    """
    types = get_controller_type(controller_type, identifier_type="name", greedy=False)
    if not types:
        raise ValueError(
            f"Controller service type '{controller_type}' is not available on this NiFi instance"
        )
    types = types if isinstance(types, list) else [types]

    def coordinate(b):
        b = b if isinstance(b, dict) else b.to_dict()
        return (b.get("group"), b.get("artifact"), b.get("version"))

    installed = ", ".join(":".join(map(str, coordinate(t.bundle))) for t in types)
    if bundle is None:
        if len(types) == 1:
            return types[0]
        raise ValueError(
            f"Controller service type '{controller_type}' has several installed versions "
            f"({installed}); pass bundle to choose one"
        )
    for doc_type in types:
        if coordinate(doc_type.bundle) == coordinate(bundle):
            return doc_type
    raise ValueError(
        f"Bundle {':'.join(map(str, coordinate(bundle)))} is not installed for "
        f"'{controller_type}'; installed: {installed}"
    )


def _converge_controller(controller, controller_type, properties, enable, allow_dynamic=False):
    """Write changed properties and enable an ensured controller service only when needed."""
    if controller.component.type != controller_type:
        raise ValueError(
            f"Controller service {controller.component.name} has type "
            f"{controller.component.type}, not {controller_type}"
        )
    if nipyapi.utils.needs_property_write(controller.component, properties):
        # prepare_controller_config validates the keys against the descriptors, so a
        # typo raises instead of creating a dynamic property unless allow_dynamic;
        # auto_disable lets an enabled service be reconfigured.
        config = prepare_controller_config(controller, properties, allow_dynamic=allow_dynamic)
        controller = update_controller(controller, update=config, auto_disable=True)
    if enable and controller.component.state != "ENABLED":
        controller = schedule_controller(controller, scheduled=True, refresh=True)
    return controller


def ensure_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    parent_pg,
    name,
    controller_type,
    properties=None,
    enable=True,
    bundle=None,
    *,
    allow_dynamic=False,
):
    """Get or create a controller service in a process group by exact name.

    The name must match exactly, case-sensitively, among the services that live in
    parent_pg itself (not inherited or descendant services); several matches raise.
    A missing service is created from the installed type, selected by bundle when
    several versions are installed. An existing service is written only when a
    requested non-sensitive value differs from the live value, or a sensitive
    property is requested, because NiFi reads sensitive values back masked. A write
    sends all requested properties, disabling and re-enabling the service if needed.
    The service is enabled only when enable is True and it is not already enabled.
    The bundle of an existing service is not checked.

    Args:
        parent_pg (ProcessGroupEntity): Process group holding the service.
        name (str): Exact controller service name.
        controller_type (str): Full controller service class name, e.g.
            ``org.apache.nifi.json.JsonTreeReader``.
        properties (dict): Optional property names and values.
        enable (bool): Enable the service if it is not enabled. Defaults to True.
        bundle (BundleDTO or dict): Optional bundle, used when creating; a dict
            needs group, artifact and version.
        allow_dynamic (bool): Allow property names the service type does not
            define, creating them as dynamic properties. Defaults to False, so an
            unknown name raises.

    Returns:
        ControllerServiceEntity: The created, updated or unchanged service.

    Raises:
        ValueError: Several services have the name, an existing service has another
            type, the type is not installed, several versions are installed and no
            bundle is given, the bundle is not installed, or a property name is
            unknown and allow_dynamic is False.
    """
    assert isinstance(parent_pg, nipyapi.nifi.ProcessGroupEntity)
    assert isinstance(name, str)
    assert isinstance(controller_type, str)
    assert properties is None or isinstance(properties, dict)
    controller = get_controller(
        name,
        parent_pg=parent_pg,
        descendants=False,
        include_ancestors=False,
        include_reporting_tasks=False,
        greedy=False,
        strict="ambiguous",
    )
    if not controller:
        controller = create_controller(
            parent_pg, _controller_type_for_create(controller_type, bundle), name=name
        )
    return _converge_controller(controller, controller_type, properties, enable, allow_dynamic)


def list_all_management_controllers():
    """List controller-level services, excluding process-group services.

    Returns:
        list[ControllerServiceEntity]: Management controller services.
    """
    return nipyapi.nifi.FlowApi().get_controller_services_from_controller().controller_services


def get_management_controller(
    identifier, identifier_type="name", bool_response=False, greedy=True, strict=False
):
    """Find controller-level services by name or ID.

    Args:
        identifier (str): Name or ID to match.
        identifier_type (str): "name" or "id".
        bool_response (bool): Return False instead of raising when the API call fails,
            matching get_controller. A name with no match returns None.
        greedy (bool): Use substring matching instead of exact matching.
        strict (bool or str): As utils.resolve_entity: True raises on no match or
            several, "missing" only on no match, "ambiguous" only on several;
            False (default) returns None or a list.

    Returns:
        ControllerServiceEntity or list or None or False: Matching management
            services. Process-group-scoped services are not returned.

    Raises:
        ValueError: If the API request fails and bool_response is False, or the
            matches are not allowed by strict.
    """
    assert isinstance(identifier, str)
    assert identifier_type in ["name", "id"]
    try:
        if identifier_type == "id":
            result = nipyapi.nifi.ControllerServicesApi().get_controller_service(identifier)
            if result.component.parent_group_id is not None:
                result = None
        else:
            result = nipyapi.utils.filter_obj(
                list_all_management_controllers(), identifier, identifier_type, greedy=greedy
            )
    except nipyapi.nifi.rest.ApiException as exc:
        if bool_response:
            return False
        raise ValueError(exc.body) from exc
    # pylint: disable-next=protected-access
    return nipyapi.utils._apply_strict_mode(result, identifier, strict)


def create_management_controller(controller, name=None):
    """
    Creates a new controller-level (management) Controller Service of the given
    type, with the given Name.

    Management controller services live at the Controller level (Controller
    Settings), not inside a Process Group, and are the kind referenced by Flow
    Registry Clients, Reporting Tasks, and similar. Unlike
    :func:`create_controller`, no parent Process Group is required; the service
    is created via the Controller API.

    Args:
        controller (:class:`~nipyapi.nifi.models.DocumentedTypeDTO`): Type of
            Controller Service to create, found via the list_all_controller_types
            method
        name (str, optional): Name for the new Controller Service. If not
            provided, defaults to the short type name (e.g.,
            "StandardOauth2AccessTokenProvider").

    Returns:
        :class:`~nipyapi.nifi.models.ControllerServiceEntity`: The created controller service

    """
    assert isinstance(controller, nipyapi.nifi.DocumentedTypeDTO)
    assert name is None or isinstance(name, str)
    # Default name to short type name if not provided (consistent with create_controller)
    if name is None:
        controller_name = controller.type.split(".")[-1]
    else:
        controller_name = name
    with nipyapi.utils.rest_exceptions():
        # NiFi 2.x creates a controller-level Controller Service via ControllerApi
        return nipyapi.nifi.ControllerApi().create_controller_service(
            body=nipyapi.nifi.ControllerServiceEntity(
                revision={"version": 0},
                component=nipyapi.nifi.ControllerServiceDTO(
                    bundle=controller.bundle,
                    type=controller.type,
                    name=controller_name,
                ),
            ),
        )


def ensure_management_controller(  # pylint: disable=too-many-arguments
    name, controller_type, properties=None, enable=True, bundle=None, *, allow_dynamic=False
):
    """
    Ensure a controller-level (management) Controller Service exists, is
    configured, and (optionally) enabled. Idempotent by name.

    Finds an existing controller-level service by exact, case-sensitive name
    (process-group services are ignored), or creates it via
    :func:`create_management_controller`, selecting the installed type by
    ``bundle`` when several versions are installed. Properties are written only
    when a requested non-sensitive value differs from the live value, or a
    sensitive property is requested, because NiFi reads sensitive values back
    masked; a write sends all requested properties, disabling and re-enabling the
    service if needed. The service is enabled only when it is not already enabled.
    The bundle of an existing service is not checked.

    Args:
        name (str): Exact Controller Service name (used for idempotent lookup).
        controller_type (str): Fully-qualified controller service class name,
            e.g. ``org.apache.nifi.oauth2.StandardOauth2AccessTokenProvider``.
        properties (dict, optional): Properties to set on the service.
        enable (bool): Whether to enable the service (default True).
        bundle (BundleDTO or dict, optional): Bundle to use when creating; a
            dict needs group, artifact and version.
        allow_dynamic (bool): Allow property names the service type does not
            define, creating them as dynamic properties. Defaults to False, so an
            unknown name raises.

    Returns:
        :class:`~nipyapi.nifi.models.ControllerServiceEntity`: The ensured controller service

    Raises:
        ValueError: If the controller service type is not available on this NiFi,
            several controller-level services have the name, an existing service
            has another type, several versions are installed and no bundle is
            given, the bundle is not installed, or a property name is unknown and
            allow_dynamic is False.

    """
    assert isinstance(name, str)
    assert isinstance(controller_type, str)
    assert properties is None or isinstance(properties, dict)
    controller = get_management_controller(
        name, bool_response=True, greedy=False, strict="ambiguous"
    )
    if not controller:
        controller = create_management_controller(
            _controller_type_for_create(controller_type, bundle), name=name
        )
    return _converge_controller(controller, controller_type, properties, enable, allow_dynamic)


def list_all_controllers(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    pg_id="root",
    descendants=True,
    include_reporting_tasks=False,
    greedy=True,
    identifier_type="auto",
    include_ancestors=True,
):
    """
    Lists all controllers under a given Process Group, defaults to Root.
    Optionally recurses all child Process Groups as well.

    Args:
        pg_id (str): The Process Group to list from, as a UUID string,
            process group name, or ProcessGroupEntity object. Defaults to root.
        descendants (bool): True to recurse child PGs, False to not
        include_reporting_tasks (bool): True to include Reporting Tasks, False to not
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.
        include_ancestors (bool): Whether to include controller services
            inherited from parent/ancestor Process Groups. Defaults to True
            to preserve historical behaviour (NiFi's REST API default).
            Pass False to restrict the result to controller services that
            live in ``pg_id`` (and its descendants when ``descendants=True``).

    Returns:
        None, ControllerServiceEntity, or list(ControllerServiceEntity)

    """
    assert isinstance(descendants, bool)
    assert isinstance(include_ancestors, bool)
    assert pg_id == "root" or isinstance(pg_id, (str, nipyapi.nifi.ProcessGroupEntity))
    # Resolve pg_id to actual ID (supports name lookup)
    if pg_id != "root":
        process_group = nipyapi.utils.resolve_entity(
            pg_id,
            get_process_group,
            nipyapi.nifi.ProcessGroupEntity,
            strict=True,
            greedy=greedy,
            identifier_type=identifier_type,
        )
        pg_id = process_group.id
    handle = nipyapi.nifi.FlowApi()
    # The server removes duplicates across inherited and descendant groups.
    out = handle.get_controller_services_from_group(
        pg_id,
        include_descendant_groups=descendants,
        include_ancestor_groups=include_ancestors,
    ).controller_services
    if include_reporting_tasks:
        mgmt_handle = nipyapi.nifi.FlowApi()
        out += mgmt_handle.get_controller_services_from_controller().controller_services
    return out


def delete_controller(controller, force=False, refresh=True, greedy=True, identifier_type="auto"):
    """
    Delete a Controller service, with optional prejudice

    Args:
        controller (ControllerServiceEntity or str): Target Controller to delete,
            as a ControllerServiceEntity object, controller ID, or controller name.
        force (bool): True to attempt Disable the Controller before deletion
        refresh (bool): Whether to refresh the controller to get latest revision
            before deletion. Defaults to True to avoid stale revision errors.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        (ControllerServiceEntity)

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: If controller not found or multiple matches found.

    """
    assert isinstance(force, bool)

    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )

    def _del_cont(cont_id):
        if not get_controller(cont_id, "id", bool_response=True):
            return True
        return False

    handle = nipyapi.nifi.ControllerServicesApi()
    if force:
        # Stop and optionally refresh
        controller = schedule_controller(controller, False, refresh)
    elif refresh:
        # Just refresh to get latest revision
        controller = get_controller(controller.id, "id")
    with nipyapi.utils.rest_exceptions():
        result = handle.remove_controller_service(
            id=controller.id, version=controller.revision.version
        )
    del_test = nipyapi.utils.wait_to_complete(
        _del_cont,
        controller.id,
        nipyapi_max_wait=nipyapi.config.long_max_wait,
        nipyapi_delay=nipyapi.config.short_retry_delay,
    )
    if not del_test:
        raise ValueError("Timed out waiting for Controller Deletion")
    return result


def update_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    controller, update, refresh=True, greedy=True, identifier_type="auto", auto_disable=False
):
    """
    Updates the Configuration of a Controller Service

    Note:
        This function does not handle referencing components. If the controller
        has processors or other controllers that reference it, you must stop/disable
        those separately before updating.

    Args:
        controller (ControllerServiceEntity or str): Target Controller to update,
            as a ControllerServiceEntity object, controller ID, or controller name.
        update (ControllerServiceDTO): Controller Service configuration object
            containing the new config params and properties
        refresh (bool): Whether to refresh the controller to get latest revision
            before update. Defaults to True to avoid stale revision errors.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.
        auto_disable (bool): If True, automatically disable the controller before
            updating and re-enable afterward if it was enabled. Default False.

    Returns:
        (ControllerServiceEntity)

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: If controller not found, multiple matches found, or
            controller is enabled and auto_disable=False.

    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    assert isinstance(update, nipyapi.nifi.ControllerServiceDTO)

    if refresh:
        controller = get_controller(controller.id, "id")

    was_enabled = controller.component.state == "ENABLED"

    if was_enabled and not auto_disable:
        raise ValueError(
            f"Controller '{controller.component.name}' is enabled. "
            "Disable it first or set auto_disable=True. "
            "Note: auto_disable does not handle referencing components."
        )

    if was_enabled:
        schedule_controller(controller, scheduled=False, refresh=True)
        controller = get_controller(controller.id, "id")

    # Insert the ID into the update
    update.id = controller.id
    try:
        result = nipyapi.nifi.ControllerServicesApi().update_controller_service(
            id=controller.id,
            body=nipyapi.nifi.ControllerServiceEntity(
                component=update, revision=controller.revision, id=controller.id
            ),
        )
    except Exception:
        # Attempt to restore enabled state if update fails
        if was_enabled:
            try:
                schedule_controller(
                    get_controller(controller.id, "id"), scheduled=True, refresh=True
                )
            except Exception:  # pylint: disable=broad-except
                pass  # Best effort - original exception takes priority
        raise

    if was_enabled:
        schedule_controller(result, scheduled=True, refresh=True)
        result = get_controller(result.id, "id")

    return result


def schedule_controller(controller, scheduled, refresh=False, greedy=True, identifier_type="auto"):
    """
    Start/Enable or Stop/Disable a Controller Service

    Args:
        controller (ControllerServiceEntity or str): Target Controller to schedule,
            as a ControllerServiceEntity object, controller ID, or controller name.
        scheduled (bool or str): True/False for ENABLED/DISABLED, or one of
            "ENABLED", "DISABLED".
        refresh (bool): Whether to refresh the component revision before
          execution
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        (ControllerServiceEntity)

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: If controller not found, multiple matches found, or
            scheduled is not a bool or valid state string.

    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )

    # Normalize scheduled to a state string
    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "ENABLED", "DISABLED", ("ENABLED", "DISABLED")
    )

    def _schedule_controller_state(cont_id, tgt_state):
        test_obj = get_controller(cont_id, "id")
        if test_obj.component.state == tgt_state:
            return True
        return False

    handle = nipyapi.nifi.ControllerServicesApi()
    if refresh:
        controller = nipyapi.canvas.get_controller(controller.id, "id")
    # NiFi 2.x: update run status via ControllerServicesApi.update_run_status2.
    # Already in the target state (as just re-read): no request, only the wait.
    heading = {"ENABLING": "ENABLED", "DISABLING": "DISABLED"}.get(
        controller.component.state, controller.component.state
    )
    if not refresh or heading != target_state:
        result = handle.update_run_status2(
            id=controller.id,
            body=nipyapi.nifi.ControllerServiceRunStatusEntity(
                revision=controller.revision, state=target_state
            ),
        )
        if not result:
            raise ValueError("Scheduling request failed")
    state_test = nipyapi.utils.wait_to_complete(
        _schedule_controller_state,
        controller.id,
        target_state,
        nipyapi_delay=nipyapi.config.short_retry_delay,
        nipyapi_max_wait=nipyapi.config.long_max_wait,
    )
    if state_test:
        return get_controller(controller.id, "id")
    raise ValueError("Scheduling request timed out")


def schedule_all_controllers(pg_id, scheduled, strict=False, include_ancestors=True):
    """
    Enable or Disable all Controller Services in a Process Group.

    Uses NiFi's bulk controller service activation, which changes the services
    in the Process Group and its descendants, then waits for them to reach the
    target state.

    Note:
        NiFi skips INVALID services when enabling, as they cannot be enabled,
        and still reports success. An enable therefore waits only for VALID
        services, then reports any service left non-ENABLED: by default as a
        logged warning naming them, or with strict=True as a ValueError. A
        disable waits for every service.

    Args:
        pg_id (str): The UUID of the Process Group
        scheduled (bool or str): True/False for ENABLED/DISABLED, or one of
            "ENABLED", "DISABLED".
        strict (bool): When enabling, raise a ValueError if any service is left
            non-ENABLED instead of logging a warning. Has no effect when
            disabling.
        include_ancestors (bool): Whether the wait and the strict check also
            cover services inherited from ancestor Process Groups. The request
            does not change those, so with True (default) an ancestor service
            not already in the target state makes the wait time out. Pass False
            to consider only the services the request changes.

    Returns:
        ActivateControllerServicesEntity: The result of the operation

    Raises:
        ValueError: If scheduled is not a bool or valid state string, if the
            wait times out (naming the services not yet in the target state),
            or if strict is True and a service was left non-ENABLED after an
            enable.

    """
    assert isinstance(pg_id, str)
    assert isinstance(include_ancestors, bool)

    target_state = nipyapi.utils.resolve_schedule_state(
        scheduled, "ENABLED", "DISABLED", ("ENABLED", "DISABLED")
    )

    def _pending():
        return [
            c
            for c in list_all_controllers(pg_id, include_ancestors=include_ancestors)
            if c.component.state != target_state
            and (target_state == "DISABLED" or c.component.validation_status == "VALID")
        ]

    with nipyapi.utils.rest_exceptions():
        result = nipyapi.nifi.FlowApi().activate_controller_services(
            id=pg_id,
            body=nipyapi.nifi.ActivateControllerServicesEntity(id=pg_id, state=target_state),
        )

    try:
        nipyapi.utils.wait_to_complete(
            lambda: not _pending(),
            nipyapi_delay=nipyapi.config.short_retry_delay,
            nipyapi_max_wait=nipyapi.config.long_max_wait,
        )
    except ValueError as e:
        pending = ", ".join(
            f"{c.component.name} (id={c.id}, state={c.component.state})" for c in _pending()
        )
        raise ValueError(
            f"Timed out waiting for controllers to reach state {target_state}; "
            f"not yet {target_state}: {pending or 'none reported'}"
        ) from e

    if target_state == "ENABLED":
        not_enabled = [
            c
            for c in list_all_controllers(pg_id, include_ancestors=include_ancestors)
            if c.component.state != "ENABLED"
        ]
        if not_enabled:
            detail = ", ".join(
                f"{c.component.name} (id={c.id}, "
                f"validation_status={c.component.validation_status})"
                for c in not_enabled
            )
            msg = (
                f"{len(not_enabled)} controller service(s) in process group {pg_id} "
                f"were not enabled and remain in a non-ENABLED state: {detail}"
            )
            if strict:
                raise ValueError(msg)
            log.warning(msg)
    return result


# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def get_controller(
    identifier,
    identifier_type="name",
    bool_response=False,
    include_reporting_tasks=True,
    greedy=True,
    parent_pg="root",
    descendants=True,
    include_ancestors=True,
    strict=False,
):
    """
    Retrieve a given Controller Service

    Args:
        identifier (str): ID or Name of a Controller to find
        identifier_type (str): 'id' or 'name', defaults to name
        bool_response (bool): If True, return False instead of raising when the API
            call fails, such as an ID that no longer exists; useful when testing for
            deletion completion. A name with no match still returns None.
        include_reporting_tasks (bool): If True, will include Reporting Tasks in the search
        greedy (bool): Whether to exact match (False) or partial match (True)
        parent_pg (str or ProcessGroupEntity): For a name, the process group to
            search from: an entity, a UUID, an exact name that matches one
            group, or "root" (default)
        descendants (bool): For a name, also search groups below parent_pg
            (default: True)
        include_ancestors (bool): For a name, also search services parent_pg inherits
            from its parent groups (default: True)
        strict (bool or str): As utils.resolve_entity: True raises on no match or
            several, "missing" only on no match, "ambiguous" only on several;
            False (default) returns None or a list

    Returns:
        ControllerServiceEntity or list or None or False: False only when
            bool_response is True and the API call fails.

    """
    assert isinstance(identifier, str)
    assert identifier_type in ["name", "id"]
    handle = nipyapi.nifi.ControllerServicesApi()
    out = None
    try:
        if identifier_type == "id":
            out = handle.get_controller_service(identifier)
        else:
            obj = list_all_controllers(
                parent_pg,
                descendants=descendants,
                include_reporting_tasks=include_reporting_tasks,
                include_ancestors=include_ancestors,
                greedy=False,
            )
            out = nipyapi.utils.filter_obj(obj, identifier, identifier_type, greedy=greedy)
    except nipyapi.nifi.rest.ApiException as e:
        if bool_response:
            return False
        raise ValueError(e.body) from e
    # pylint: disable-next=protected-access
    return nipyapi.utils._apply_strict_mode(out, identifier, strict)


def list_all_controller_types():
    """
    Lists all Controller Service types available on the environment

    Returns:
        list(DocumentedTypeDTO)
    """
    handle = nipyapi.nifi.FlowApi()
    return handle.get_controller_service_types().controller_service_types


def get_controller_type(identifier, identifier_type="name", greedy=True):
    """
    Gets the abstract object describing a controller, or list thereof

    Args:
        identifier (str): the string to filter the list for
        identifier_type (str): the field to filter on, set in config.py
        greedy (bool): False for exact match, True for greedy match

    Returns:
        None for no matches, Single Object for unique match,
        list(Objects) for multiple matches

    """
    with nipyapi.utils.rest_exceptions():
        obj = list_all_controller_types()
    if obj:
        return nipyapi.utils.filter_obj(obj, identifier, identifier_type, greedy=greedy)
    return obj


def get_controller_service_docs(controller):
    """
    Get detailed documentation for a controller service type.

    This function retrieves the full ControllerServiceDefinition from NiFi,
    which contains comprehensive documentation useful for understanding
    controller service capabilities and configuration options.

    Args:
        controller (ControllerServiceEntity or DocumentedTypeDTO or str): An existing
            controller service, a type from get_controller_type(), or a type name
            string (e.g., "JsonTreeReader" or full qualified name).

    Returns:
        :class:`~nipyapi.nifi.models.ControllerServiceDefinition`: Controller
            documentation including property_descriptors, tags, and more.
        None: If controller type not found.

    Example::

        # From existing controller service
        cs = nipyapi.canvas.get_controller("MyJsonReader")
        docs = nipyapi.canvas.get_controller_service_docs(cs)
        print(docs.tags)
        print(docs.property_descriptors.keys())

        # From controller type
        cs_type = nipyapi.canvas.get_controller_type("JsonTreeReader")
        docs = nipyapi.canvas.get_controller_service_docs(cs_type)

        # From type name string
        docs = nipyapi.canvas.get_controller_service_docs("AvroReader")

    """
    # Extract bundle info based on input type
    if isinstance(controller, nipyapi.nifi.ControllerServiceEntity):
        bundle = controller.component.bundle
        cs_type = controller.component.type
    elif isinstance(controller, nipyapi.nifi.DocumentedTypeDTO):
        bundle = controller.bundle
        cs_type = controller.type
    elif isinstance(controller, str):
        # Look up controller type by name
        cs_type_obj = get_controller_type(controller, identifier_type="name", greedy=False)
        if cs_type_obj is None:
            # Try greedy match
            cs_type_obj = get_controller_type(controller, identifier_type="name", greedy=True)
        if cs_type_obj is None:
            return None
        if isinstance(cs_type_obj, list):
            cs_type_obj = cs_type_obj[0]  # Take first match
        bundle = cs_type_obj.bundle
        cs_type = cs_type_obj.type
    else:
        raise ValueError(
            f"controller must be ControllerServiceEntity, DocumentedTypeDTO, or str, "
            f"got: {type(controller).__name__}"
        )

    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.FlowApi().get_controller_service_definition(
            group=bundle.group,
            artifact=bundle.artifact,
            version=bundle.version,
            type=cs_type,
        )


def list_all_by_kind(kind, pg_id="root", descendants=True, greedy=True, identifier_type="auto"):
    """
    Retrieves a list of all instances of a supported object type

    Args:
        kind (str):  one of input_ports, output_ports, funnels, controllers,
            connections, remote_process_groups
        pg_id: The Process Group to list from, as a UUID string,
            process group name, or ProcessGroupEntity object. Defaults to root.
        descendants (bool): optional, whether to collect child group info
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        list of the Entity type of the kind, or single instance, or None

    """
    assert kind in [
        "input_ports",
        "output_ports",
        "funnels",
        "controllers",
        "connections",
        "remote_process_groups",
    ]
    if kind == "controllers":
        return list_all_controllers(
            pg_id, descendants, greedy=greedy, identifier_type=identifier_type
        )
    # Resolve pg_id to actual ID (supports name lookup)
    if pg_id != "root":
        process_group = nipyapi.utils.resolve_entity(
            pg_id,
            get_process_group,
            nipyapi.nifi.ProcessGroupEntity,
            strict=True,
            greedy=greedy,
            identifier_type=identifier_type,
        )
        pg_id = process_group.id
    handle = nipyapi.nifi.ProcessGroupsApi()
    call_function = getattr(handle, "get_" + kind)
    out = []
    if descendants:
        pgs = list_all_process_groups(pg_id)
    else:
        pgs = [get_process_group(pg_id, "id")]
    for pg in pgs:
        out += getattr(call_function(pg.id), kind)
    return out


def list_all_input_ports(pg_id="root", descendants=True):
    """Convenience wrapper for list_all_by_kind for input ports"""
    return list_all_by_kind("input_ports", pg_id, descendants)


def list_all_output_ports(pg_id="root", descendants=True):
    """Convenience wrapper for list_all_by_kind for output ports"""
    return list_all_by_kind("output_ports", pg_id, descendants)


def get_port(identifier, identifier_type="id"):
    """
    Get an Input or Output Port by identifier.

    Tries input ports first, then output ports. For ID lookups, uses direct
    API calls. For name lookups, searches all ports in the canvas.

    Args:
        identifier (str): The port ID or name to find.
        identifier_type (str): "id" for UUID lookup, "name" for name search.

    Returns:
        PortEntity: The matching port.
        None: If no port found (name lookup only).

    Raises:
        ValueError: If port not found (id lookup) or invalid identifier_type.

    Example::

        # Get by ID
        port = nipyapi.canvas.get_port("abc-123-def", "id")

        # Get by name
        port = nipyapi.canvas.get_port("MyInputPort", "name")
    """
    assert isinstance(identifier, str)
    if identifier_type not in ("id", "name"):
        raise ValueError(f"identifier_type must be 'id' or 'name', got: {identifier_type!r}")

    if identifier_type == "id":
        # Try input port first, then output port
        try:
            with nipyapi.utils.rest_exceptions():
                return nipyapi.nifi.InputPortsApi().get_input_port(identifier)
        except (ValueError, nipyapi.nifi.rest.ApiException):
            pass
        try:
            with nipyapi.utils.rest_exceptions():
                return nipyapi.nifi.OutputPortsApi().get_output_port(identifier)
        except (ValueError, nipyapi.nifi.rest.ApiException) as e:
            raise ValueError(f"Port not found: {identifier}") from e
    else:
        # Name lookup - search all ports
        all_input = list_all_input_ports()
        result = nipyapi.utils.filter_obj(all_input, identifier, "name", greedy=False)
        if result:
            return result
        all_output = list_all_output_ports()
        result = nipyapi.utils.filter_obj(all_output, identifier, "name", greedy=False)
        return result


def list_all_funnels(pg_id="root", descendants=True):
    """Convenience wrapper for list_all_by_kind for funnels"""
    return list_all_by_kind("funnels", pg_id, descendants)


def list_all_remote_process_groups(pg_id="root", descendants=True):
    """Convenience wrapper for list_all_by_kind for remote process groups"""
    return list_all_by_kind("remote_process_groups", pg_id, descendants)


def get_remote_process_group(rpg_id, summary=False):
    """
    Fetch a remote process group object, with optional summary of just ports
    """
    rpg = nipyapi.nifi.RemoteProcessGroupsApi().get_remote_process_group(rpg_id)
    if not summary:
        out = rpg
    else:
        out = {
            "id": rpg.id,
            "input_ports": rpg.component.contents.input_ports,
            "output_ports": rpg.component.contents.output_ports,
        }
    return out


def create_remote_process_group(target_uris, transport="RAW", pg_id="root", position=None):
    """
    Creates a new Remote Process Group with given parameters

    Args:
        target_uris (str): Comma separated list of target URIs
        transport (str): optional, RAW or HTTP
        pg_id (str): optional, UUID of parent Process Group for remote
          process group
        position (tuple): optional, tuple of location ints

    Returns:
        (RemoteProcessGroupEntity)
    """
    assert isinstance(target_uris, str)
    assert transport in ["RAW", "HTTP"]
    assert isinstance(pg_id, str)
    pg_id = pg_id if not "root" else get_root_pg_id()
    position = position if position else (400, 400)
    assert isinstance(position, tuple)
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessGroupsApi().create_remote_process_group(
            id=pg_id,
            body=nipyapi.nifi.RemoteProcessGroupEntity(
                component=nipyapi.nifi.RemoteProcessGroupDTO(
                    position=nipyapi.nifi.PositionDTO(x=float(position[0]), y=float(position[1])),
                    target_uris=target_uris,
                    transport_protocol=transport,
                ),
                revision=nipyapi.nifi.RevisionDTO(version=0),
            ),
        )


def delete_remote_process_group(rpg, refresh=True, force=False):
    """
    Deletes a given remote process group.

    Args:
        rpg (RemoteProcessGroupEntity): Remote Process Group to remove
        refresh (bool): Whether to refresh the object before action
        force (bool): If True, stop transmission before deleting. Use this
            when the RPG may be transmitting and you want to ensure deletion.

    Returns:
        (RemoteProcessGroupEntity)
    """
    assert isinstance(rpg, nipyapi.nifi.RemoteProcessGroupEntity)
    if refresh or force:
        rpg = get_remote_process_group(rpg.id)
    if force and rpg.component.transmitting:
        set_remote_process_group_transmission(rpg, enable=False)
        rpg = get_remote_process_group(rpg.id)
    handle = nipyapi.nifi.RemoteProcessGroupsApi()
    with nipyapi.utils.rest_exceptions():
        return handle.remove_remote_process_group(id=rpg.id, version=rpg.revision.version)


def set_remote_process_group_transmission(rpg, enable=True, refresh=True):
    """
    Enable or Disable Transmission for an RPG.

    Waits for the transmission state to actually change before returning.

    Args:
        rpg (RemoteProcessGroupEntity): The remote process group to modify
        enable (bool): True to enable transmission, False to disable
        refresh (bool): Whether to refresh the object before action

    Returns:
        (RemoteProcessGroupEntity): The updated remote process group

    Raises:
        ValueError: If the state change times out
    """
    assert isinstance(rpg, nipyapi.nifi.RemoteProcessGroupEntity)
    assert isinstance(enable, bool)

    def _check_rpg_transmission_state(rpg_id, target_transmitting):
        """Check if RPG transmission state matches target."""
        test_obj = get_remote_process_group(rpg_id)
        if test_obj.component.transmitting == target_transmitting:
            return True
        return False

    if refresh:
        rpg = get_remote_process_group(rpg.id)
    handle = nipyapi.nifi.RemoteProcessGroupsApi()
    target_state = "TRANSMITTING" if enable else "STOPPED"

    with nipyapi.utils.rest_exceptions():
        handle.update_remote_process_group_run_status(
            id=rpg.id,
            body=nipyapi.nifi.RemotePortRunStatusEntity(state=target_state, revision=rpg.revision),
        )

    # Wait for the state to actually change
    state_test = nipyapi.utils.wait_to_complete(
        _check_rpg_transmission_state,
        rpg.id,
        enable,
        nipyapi_delay=nipyapi.config.long_retry_delay,
        nipyapi_max_wait=nipyapi.config.long_max_wait,
    )
    if state_test:
        return get_remote_process_group(rpg.id)
    raise ValueError(
        f"Timed out waiting for RPG {rpg.id} transmission to " f"{'start' if enable else 'stop'}"
    )


def create_port(pg_id, port_type, name, state, position=None):
    """
    Creates a new input or output port of given characteristics

    Args:
        pg_id (str): ID of the parent Process Group
        port_type (str): Either of INPUT_PORT or OUTPUT_PORT
        name (str): optional, Name to assign to the port
        state (str): One of RUNNING, STOPPED, DISABLED
        position (tuple): optional, tuple of ints like (400, 400)

    Returns:
        (PortEntity) of the created port

    """
    assert state in ["RUNNING", "STOPPED", "DISABLED"]
    assert port_type in ["INPUT_PORT", "OUTPUT_PORT"]
    assert isinstance(pg_id, str)
    position = position if position else (400, 400)
    assert isinstance(position, tuple)
    handle = nipyapi.nifi.ProcessGroupsApi()
    port_generator = getattr(handle, "create_" + port_type.lower())
    with nipyapi.utils.rest_exceptions():
        return port_generator(
            id=pg_id,
            body=nipyapi.nifi.PortEntity(
                revision=nipyapi.nifi.RevisionDTO(version=0),
                component=nipyapi.nifi.PortDTO(
                    parent_group_id=pg_id,
                    position=nipyapi.nifi.PositionDTO(x=float(position[0]), y=float(position[1])),
                    name=name,
                ),
            ),
        )


def delete_port(port):
    """Deletes a given port from the canvas if possible"""
    assert isinstance(port, nipyapi.nifi.PortEntity)
    if "INPUT" in port.port_type:
        with nipyapi.utils.rest_exceptions():
            return nipyapi.nifi.InputPortsApi().remove_input_port(
                id=port.id, version=port.revision.version
            )
    if "OUTPUT" in port.port_type:
        with nipyapi.utils.rest_exceptions():
            return nipyapi.nifi.OutputPortsApi().remove_output_port(
                id=port.id, version=port.revision.version
            )


def get_funnel(funnel_id):
    """Gets a given Funnel by ID"""
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.FunnelsApi().get_funnel(funnel_id)


def create_funnel(pg_id, position=None):
    """
    Creates a Funnel Object

    Args:
        pg_id (str): ID of the parent Process Group
        position (tuple[int, int]): Position on canvas. If None, a
            non-overlapping position is suggested.

    Returns:
        :class:`~nipyapi.nifi.models.FunnelEntity`: Created Funnel
    """
    if position is None:
        position = nipyapi.layout.new_flow()
    assert isinstance(position, tuple)
    with nipyapi.utils.rest_exceptions():
        return nipyapi.nifi.ProcessGroupsApi().create_funnel(
            id=pg_id,
            body=nipyapi.nifi.FunnelEntity(
                revision=nipyapi.nifi.RevisionDTO(version=0),
                component=nipyapi.nifi.FunnelDTO(
                    parent_group_id=pg_id,
                    position=nipyapi.nifi.PositionDTO(x=float(position[0]), y=float(position[1])),
                ),
            ),
        )


def delete_funnel(funnel, refresh=True):
    """
    Deletes a Funnel Object

    Args:
        funnel (FunnelEntity): The Funnel to delete
        refresh (bool): Whether to refresh the object state
            before execution

    Returns:
        :class:`~nipyapi.nifi.models.FunnelEntity`: Deleted FunnelEntity reference
    """
    assert isinstance(funnel, nipyapi.nifi.FunnelEntity)
    with nipyapi.utils.rest_exceptions():
        if refresh:
            funnel = get_funnel(funnel.id)
        return nipyapi.nifi.FunnelsApi().remove_funnel(
            id=funnel.id, version=funnel.revision.version
        )


def get_pg_parents_ids(pg_id):
    """
    Retrieve the ids of the parent Process Groups.

    Args:
        pg_id (str): Process group id

    Returns:
        (list) List of ids of the input PG parents
    """
    parent_groups = []
    while pg_id:
        pg_id = nipyapi.canvas.get_process_group(pg_id, "id").component.parent_group_id
        parent_groups.append(pg_id)
    # Removing the None value
    parent_groups.pop()
    return parent_groups


def _run_verification_request(component_id, body, submit_func, get_func, delete_func):
    """
    Run an async verification request workflow: submit, poll, cleanup.

    This helper consolidates the common pattern used by verify_controller
    and verify_processor to avoid code duplication. Polling and completed-request
    deletion use utils.wait_for_request; interrupted waits do not cancel requests.

    Args:
        component_id: ID of the component being verified
        body: VerifyConfigRequestEntity to submit
        submit_func: Function to submit the request (takes body, id)
        get_func: Function to get request status (takes id, request_id)
        delete_func: Function to delete the request (takes id, request_id)

    Returns:
        list[ConfigVerificationResultDTO]: Verification results
    """
    with nipyapi.utils.rest_exceptions():
        response = submit_func(body=body, id=component_id)
    request_id = response.request.request_id
    request = nipyapi.utils.wait_for_request(
        lambda: get_func(id=component_id, request_id=request_id),
        lambda: delete_func(id=component_id, request_id=request_id),
    )
    return request.results or []


def verify_controller(
    controller, properties=None, attributes=None, greedy=True, identifier_type="auto"
):
    """
    Verify a controller service's configuration properties are valid.

    Runs property validation, then the controller service type's own
    verification steps. Those vary by type: some contact external systems
    (for example a database connection pool connects), others add nothing
    (for example JsonTreeReader). Read each step's outcome: the request-level
    failure_reason stays None when steps fail. Handles the async verification
    workflow: submit request, poll until complete, then delete the completed
    request. Timeout or polling interruption does not cancel the server-side
    operation.

    The controller service must be DISABLED before verification.

    Args:
        controller: ControllerServiceEntity, controller ID, or controller name.
        properties: Optional dict of property overrides to verify
        attributes: Optional dict of FlowFile attributes for Expression Language
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        list[ConfigVerificationResultDTO]: Verification results. Each has
        verification_step_name, outcome ("SUCCESSFUL"/"FAILED"/"SKIPPED"),
        and explanation.

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: Controller not found, multiple matches found, or is
            currently enabled, or the request fails or times out.
        ApiException: NiFi API errors, including completed-request deletion errors.

    Example::

        results = nipyapi.canvas.verify_controller(dbcp_service)
        for r in results:
            print(f"{r.verification_step_name}: {r.outcome}")
            if r.outcome == "FAILED":
                print(f"  Reason: {r.explanation}")
    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )

    if controller.component.state != "DISABLED":
        raise ValueError(
            f"Controller service must be DISABLED before verification. "
            f"Current state: {controller.component.state}"
        )

    body = nipyapi.nifi.VerifyConfigRequestEntity(
        request=nipyapi.nifi.VerifyConfigRequestDTO(
            component_id=controller.id,
            properties=properties or {},
            attributes=attributes or {},
        )
    )

    api = nipyapi.nifi.ControllerServicesApi()
    return _run_verification_request(
        controller.id,
        body,
        api.submit_config_verification_request,
        api.get_verification_request,
        api.delete_verification_request,
    )


def verify_processor(
    processor, properties=None, attributes=None, greedy=True, identifier_type="auto"
):
    """
    Verify a processor's configuration properties are valid.

    Runs property validation, then the processor type's own verification
    steps. Those vary by type: some contact external systems, others add
    nothing. Read each step's outcome: the request-level failure_reason stays
    None when steps fail. Handles the async verification workflow: submit
    request, poll until complete, then delete the completed request. Timeout or
    polling interruption does not cancel the server-side operation.

    The processor must be STOPPED before verification.

    Args:
        processor: ProcessorEntity, processor ID, or processor name.
        properties: Optional dict of property overrides to verify
        attributes: Optional dict of FlowFile attributes for Expression Language
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        list[ConfigVerificationResultDTO]: Verification results. Each has
        verification_step_name, outcome ("SUCCESSFUL"/"FAILED"/"SKIPPED"),
        and explanation.

    Raises:
        TypeError: If processor is not a string or ProcessorEntity.
        ValueError: Processor not found, multiple matches found, or is
            currently running, or the request fails or times out.
        ApiException: NiFi API errors, including completed-request deletion errors.

    Example::

        results = nipyapi.canvas.verify_processor(my_processor)
        for r in results:
            print(f"{r.verification_step_name}: {r.outcome}")
            if r.outcome == "FAILED":
                print(f"  Reason: {r.explanation}")
    """
    processor = nipyapi.utils.resolve_entity(
        processor,
        get_processor,
        nipyapi.nifi.ProcessorEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )

    run_status = processor.status.run_status if processor.status else None
    if run_status and run_status.upper() in ("RUNNING", "VALIDATING"):
        raise ValueError(
            f"Processor must be STOPPED before verification. " f"Current state: {run_status}"
        )

    body = nipyapi.nifi.VerifyConfigRequestEntity(
        request=nipyapi.nifi.VerifyConfigRequestDTO(
            component_id=processor.id,
            properties=properties or {},
            attributes=attributes or {},
        )
    )

    api = nipyapi.nifi.ProcessorsApi()
    return _run_verification_request(
        processor.id,
        body,
        api.submit_processor_verification_request,
        api.get_verification_request2,
        api.delete_verification_request2,
    )


def get_controller_state(controller, greedy=True, identifier_type="auto"):
    """
    Get the state for a controller service.

    Controller services can maintain internal state (e.g., cache entries,
    connection tracking, CDC table status). This function retrieves that state.

    Args:
        controller: ControllerServiceEntity, controller ID, or controller name.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        ComponentStateEntity with component_state containing component_id,
        state_description, local_state (single node), and cluster_state
        (distributed). Check whichever state map has entries. Each state
        map has scope, total_entry_count, and state (list of StateEntryDTO).

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: Controller not found or multiple matches found.
        ApiException: NiFi API errors

    Example::

        state = nipyapi.canvas.get_controller_state(my_controller)
        state_map = state.component_state.local_state
        if state_map and state_map.state:
            for entry in state_map.state:
                print(f"{entry.key}: {entry.value}")
    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    handle = nipyapi.nifi.ControllerServicesApi()
    with nipyapi.utils.rest_exceptions():
        return handle.get_state(controller.id)


def clear_controller_state(controller, greedy=True, identifier_type="auto"):
    """
    Clear all state for a controller service.

    This removes all state entries from the controller service. Use with caution
    as this may affect the controller's behavior (e.g., clearing a CDC table
    state service will cause tables to be re-snapshotted).

    Note: The controller must be DISABLED before clearing state. Attempting to
    clear state on an enabled controller will raise an error.

    Args:
        controller: ControllerServiceEntity, controller ID, or controller name.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        ComponentStateEntity: The cleared state entity (should have 0 entries)

    Raises:
        TypeError: If controller is not a string or ControllerServiceEntity.
        ValueError: Controller not found, multiple matches found, or
            controller is enabled.
        ApiException: NiFi API errors

    Example::

        # Disable controller first
        nipyapi.canvas.schedule_controller(my_controller, scheduled=False)

        # Clear all state
        nipyapi.canvas.clear_controller_state(my_controller)

        # Verify cleared
        state = nipyapi.canvas.get_controller_state(my_controller)
        assert state.component_state.local_state.total_entry_count == 0
    """
    controller = nipyapi.utils.resolve_entity(
        controller,
        get_controller,
        nipyapi.nifi.ControllerServiceEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    handle = nipyapi.nifi.ControllerServicesApi()
    with nipyapi.utils.rest_exceptions():
        return handle.clear_state1(controller.id)


def get_processor_state(processor, greedy=True, identifier_type="auto"):
    """
    Get the state for a processor.

    Processors can maintain internal state (e.g., ListFile tracks listed files,
    TailFile tracks file positions). This function retrieves that state.

    Args:
        processor: ProcessorEntity, processor ID, or processor name.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        ComponentStateEntity with component_state containing component_id,
        state_description, local_state (single node), and cluster_state
        (distributed). Check whichever state map has entries. Each state
        map has scope, total_entry_count, and state (list of StateEntryDTO).

    Raises:
        TypeError: If processor is not a string or ProcessorEntity.
        ValueError: Processor not found or multiple matches found.
        ApiException: NiFi API errors

    Example::

        state = nipyapi.canvas.get_processor_state(my_list_file_processor)
        state_map = state.component_state.local_state
        if state_map and state_map.state:
            for entry in state_map.state:
                print(f"{entry.key}: {entry.value}")
    """
    processor = nipyapi.utils.resolve_entity(
        processor,
        get_processor,
        nipyapi.nifi.ProcessorEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    handle = nipyapi.nifi.ProcessorsApi()
    with nipyapi.utils.rest_exceptions():
        return handle.get_state2(processor.id)


def clear_processor_state(processor, greedy=True, identifier_type="auto"):
    """
    Clear all state for a processor.

    This removes all state entries from the processor. Use with caution as this
    may affect the processor's behavior (e.g., clearing ListFile state will
    cause all files to be re-listed).

    Args:
        processor: ProcessorEntity, processor ID, or processor name.
        greedy (bool): For name lookup, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifier:
            "auto" (default) detects UUID vs name, "id" or "name" to force.

    Returns:
        ComponentStateEntity: The cleared state entity (should have 0 entries)

    Raises:
        TypeError: If processor is not a string or ProcessorEntity.
        ValueError: Processor not found or multiple matches found.
        ApiException: NiFi API errors

    Example::

        # Clear all state
        nipyapi.canvas.clear_processor_state(my_processor)

        # Verify cleared
        state = nipyapi.canvas.get_processor_state(my_processor)
        assert state.component_state.local_state.total_entry_count == 0
    """
    processor = nipyapi.utils.resolve_entity(
        processor,
        get_processor,
        nipyapi.nifi.ProcessorEntity,
        strict=True,
        greedy=greedy,
        identifier_type=identifier_type,
    )
    handle = nipyapi.nifi.ProcessorsApi()
    with nipyapi.utils.rest_exceptions():
        return handle.clear_state3(processor.id)
