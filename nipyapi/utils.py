"""
Convenience utility functions for NiPyApi, not really intended for external use
"""

import base64
import inspect
import io
import json
import logging
import operator
import os
import re
import time
import urllib.parse
from contextlib import contextmanager
from copy import copy
from datetime import datetime, timezone
from functools import reduce, wraps
from typing import Optional

import requests
import yaml
from packaging import version
from requests.models import Response

import nipyapi
from nipyapi.config import default_string_encoding as DEF_ENCODING

__all__ = [
    "dump",
    "load",
    "fs_read",
    "fs_write",
    "read_bytes",
    "filter_obj",
    "is_uuid",
    "resolve_entity",
    "resolve_schedule_state",
    "wait_to_complete",
    "wait_for_request",
    "wait_for_validation",
    "needs_property_write",
    "is_endpoint_up",
    "set_endpoint",
    "infer_object_label_from_class",
    "bypass_slash_encoding",
    "exception_handler",
    "enforce_min_ver",
    "check_version",
    "validate_parameters_versioning_support",
    "extract_oidc_user_identity",
    "getenv",
    "getenv_bool",
    "parse_bool",
    "parse_json",
    "resolve_relative_paths",
    "format_timestamp",
]

log = logging.getLogger(__name__)
DOCKER_AVAILABLE = False  # Docker management removed in 1.x (NiFi 2.x)

# UUID pattern: 8-4-4-4-12 hexadecimal characters
# Note: This validates format only, not UUID validity per RFC 4122
# (does not check version or variant bits)
_UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def is_uuid(value):
    """
    Check if a string looks like a UUID.

    This validates the format only (8-4-4-4-12 hexadecimal pattern), not
    UUID validity per RFC 4122. It does not verify version or variant bits.

    Args:
        value (str): The string to check

    Returns:
        bool: True if the string matches UUID format (8-4-4-4-12 hex pattern)
    """
    if not isinstance(value, str):
        return False
    return bool(_UUID_PATTERN.match(value))


def resolve_entity(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    identifier,
    getter_func,
    expected_type,
    strict=True,
    greedy=True,
    identifier_type="auto",
):
    """
    Resolve an identifier to an entity object.

    This utility provides consistent entity resolution across nipyapi modules.
    Given an identifier (string or object) and a getter function, it returns
    the resolved entity object or raises an appropriate error.

    Args:
        identifier: Entity object, ID string, or name string.
        getter_func: A getter function with signature (identifier, identifier_type, greedy)
            e.g., nipyapi.canvas.get_processor, nipyapi.versioning.get_registry_client
        expected_type: The class the result should be (e.g., nipyapi.nifi.ProcessorEntity).
            Used to validate object inputs and for error messages.
        strict (bool or str): Error handling mode:
            - True (default): 0 matches -> ValueError, multiple -> ValueError
            - False: 0 matches -> None, multiple -> list
            - "missing": 0 matches -> ValueError, multiple -> list
            - "ambiguous": 0 matches -> None, multiple -> ValueError; for
              lookups where the entity may be absent but must be unique
        greedy (bool): For name matching, True for partial match, False for exact.
        identifier_type (str): How to interpret string identifiers:
            - "auto" (default): UUID format -> ID lookup, else -> name lookup
            - "id": Force ID lookup
            - "name": Force name lookup

    Returns:
        Entity object of expected_type, or None / list where strict allows.

    Raises:
        TypeError: If identifier is not a string or instance of expected_type.
        ValueError: If strict is not a bool, "missing" or "ambiguous", or if
            0 or multiple matches are found where strict forbids them.

    Examples:
        # In canvas.py action functions
        from nipyapi import utils, nifi
        processor = utils.resolve_entity(
            processor, get_processor, nifi.ProcessorEntity, strict=True
        )

        # Entity objects pass through unchanged
        proc_entity = get_processor("my-processor")
        result = utils.resolve_entity(proc_entity, get_processor, nifi.ProcessorEntity)
        # result is proc_entity
    """
    # Already the correct type? Return it.
    if isinstance(identifier, expected_type):
        return identifier

    # String? Resolve via getter.
    if isinstance(identifier, str):
        result = _call_getter(getter_func, identifier, identifier_type, greedy)
        return _apply_strict_mode(result, identifier, strict)

    # Neither string nor expected type - error
    raise TypeError(
        f"Expected {expected_type.__name__} or identifier string, "
        f"got {type(identifier).__name__}"
    )


def _call_getter(getter_func, identifier, identifier_type, greedy):
    """
    Call the getter function, adapting to its signature.

    This utility handles two sources of variability:

    1. **Historical inconsistency**: Getter functions in nipyapi were built over time
       with different signatures (e.g., get_processor takes 'greedy', get_controller
       does not, get_connection only takes ID).

    2. **Server API variability**: NiFi's API model differs across domains (canvas
       components vs registry vs security) with different ID paths, naming conventions,
       and response shapes.

    Rather than retrofitting all getters and breaking compatibility, we centralise
    the complexity here. The utility inspects the getter's signature and calls it
    with the appropriate arguments.

    Supported getter signatures:
        - (identifier) - ID-only lookup (e.g., get_connection, get_funnel)
        - (identifier, identifier_type) - ID or name lookup
        - (identifier, identifier_type, greedy) - ID or name with match control

    Args:
        getter_func: The getter function to call.
        identifier: The identifier string (ID or name).
        identifier_type: "auto", "id", or "name".
        greedy: Whether to use partial name matching.

    Returns:
        The result from the getter function.

    Raises:
        ValueError: If identifier_type is invalid or name lookup is not supported.
    """
    # Determine lookup type
    if identifier_type == "auto":
        lookup_type = "id" if is_uuid(identifier) else "name"
    elif identifier_type in ("id", "name"):
        lookup_type = identifier_type
    else:
        raise ValueError(
            f"Invalid identifier_type: {identifier_type!r}. Must be 'auto', 'id', or 'name'."
        )

    # Inspect the getter's signature to call it correctly
    try:
        sig = inspect.signature(getter_func)
        params = sig.parameters
    except (ValueError, TypeError):
        # Fallback for functions without introspectable signatures (rare)
        params = {}

    # Build kwargs based on what the getter accepts
    kwargs = {}

    if "identifier_type" in params:
        kwargs["identifier_type"] = lookup_type
    elif lookup_type == "name":
        # Getter doesn't support name lookup
        func_name = getattr(getter_func, "__name__", "getter")
        raise ValueError(f"{func_name} does not support name lookup. Use ID instead.")

    if "greedy" in params:
        kwargs["greedy"] = greedy

    return getter_func(identifier, **kwargs)


def _apply_strict_mode(result, identifier, strict):
    """Apply strict mode handling: raise on 0 and/or multiple matches."""
    if strict not in (True, False, "missing", "ambiguous"):
        raise ValueError("strict must be True, False, 'missing' or 'ambiguous'")
    if strict is False:
        return result

    if result is None or (isinstance(result, list) and len(result) == 0):
        if strict in (True, "missing"):
            raise ValueError(f"Not found: {identifier!r}")
        return None

    if isinstance(result, list) and len(result) > 1:
        if strict in (True, "ambiguous"):
            raise ValueError(
                f"Ambiguous: {identifier!r} matched {len(result)} entities. "
                f"Use a more specific identifier or identifier_type='id'."
            )
        return result

    return result[0] if isinstance(result, list) else result


def resolve_schedule_state(scheduled, true_state, false_state, valid_states=None):
    """
    Normalize a scheduling parameter to a state string.

    This utility provides consistent handling of the 'scheduled' parameter
    across nipyapi scheduling functions, accepting bool or string values.

    Args:
        scheduled: The scheduling input, either:
            - bool: True maps to true_state, False maps to false_state
            - str: Must be one of valid_states (case-insensitive)
        true_state (str): The state string when scheduled=True (e.g., "RUNNING", "ENABLED")
        false_state (str): The state string when scheduled=False (e.g., "STOPPED", "DISABLED")
        valid_states (tuple, optional): Tuple of valid state strings. If None, defaults to
            (true_state, false_state).

    Returns:
        str: The normalized state string (uppercase).

    Raises:
        ValueError: If scheduled is not a bool or valid state string.

    Examples:
        # Processor scheduling
        state = resolve_schedule_state(True, "RUNNING", "STOPPED",
            ("RUNNING", "STOPPED", "DISABLED", "RUN_ONCE"))  # -> "RUNNING"
        state = resolve_schedule_state("run_once", "RUNNING", "STOPPED",
            ("RUNNING", "STOPPED", "DISABLED", "RUN_ONCE"))  # -> "RUN_ONCE"

        # Controller scheduling
        state = resolve_schedule_state(False, "ENABLED", "DISABLED")  # -> "DISABLED"
    """
    if valid_states is None:
        valid_states = (true_state, false_state)

    if isinstance(scheduled, bool):
        return true_state if scheduled else false_state

    if isinstance(scheduled, str):
        scheduled_upper = scheduled.upper()
        if scheduled_upper in valid_states:
            return scheduled_upper
        raise ValueError(f"scheduled must be bool or one of {valid_states}, got: {scheduled!r}")

    raise ValueError(
        f"scheduled must be bool or one of {valid_states}, got: {type(scheduled).__name__}"
    )


def dump(obj, mode="json"):
    """
    Dumps a native datatype object or swagger entity to json or yaml
        defaults to json

    Args:
        obj (varies): The native datatype object or swagger type to serialise
        mode (str): 'json' or 'yaml', the supported export modes

    Returns (str): The serialised object

    """
    assert mode in ["json", "yaml"]
    api_client = nipyapi.nifi.ApiClient()
    prepared_obj = api_client.sanitize_for_serialization(obj)
    if mode == "json":
        try:
            return json.dumps(obj=prepared_obj, sort_keys=True, indent=4)
        except TypeError as e:
            raise e
    if mode == "yaml":
        # Use 'safe' dumping to prevent arbitrary code execution
        # Force block style to avoid inline flow mappings that can break parsing
        return yaml.safe_dump(prepared_obj, default_flow_style=False, sort_keys=True, indent=4)
    raise ValueError("Invalid dump Mode specified {0}".format(mode))


def load(obj, dto=None):
    """
    Loads a serialised object back into native datatypes, and optionally
    imports it back into the native NiFi DTO

    Warning: Using this on objects not produced by this Package may have
    unintended results! While efforts have been made to ensure that unsafe
    loading is not possible, no stringent security testing has been completed.

    Args:
        obj (dict, list): The serialised object to import
        dto (Optional [tuple{str, str}]): A Tuple describing the service and
        object that should be constructed.

        e.g. dto = ('registry', 'VersionedFlowSnapshot')

    Returns: Either the loaded object in native Python datatypes, or the
        constructed native datatype object

    """
    assert isinstance(obj, (str, bytes))
    assert dto is None or isinstance(dto, tuple)
    # Use safe_load to prevent arbitrary code execution
    loaded_obj = yaml.safe_load(obj)
    if dto:
        assert dto[0] in ["nifi", "registry"]
        assert isinstance(dto[1], str)
        obj_as_json = dump(loaded_obj)
        response = Response()
        response.data = obj_as_json
        if "nifi" in dto[0]:
            return nipyapi.config.nifi_config.api_client.deserialize(
                response=response, response_type=dto[1]
            )
        return nipyapi.config.registry_config.api_client.deserialize(
            response=response, response_type=dto[1]
        )
    return loaded_obj


def fs_write(obj, file_path, binary=False):
    """
    Convenience function to write an Object to a FilePath.

    Args:
        obj (varies): The Object to write out
        file_path (str): The Full path including filename to write to
        binary (bool): If True, write in binary mode (obj should be bytes).
            If False (default), write as text with encoding.

    Returns:
        The object that was written

    Example::

        # Write text content
        nipyapi.utils.fs_write("hello world", "/tmp/test.txt")

        # Write binary content
        nipyapi.utils.fs_write(b"\\x00\\x01\\x02", "/tmp/test.bin", binary=True)

    """
    try:
        if binary:
            with open(str(file_path), "wb") as f:
                f.write(obj)
        else:
            with io.open(str(file_path), "w", encoding=DEF_ENCODING) as f:
                if isinstance(obj, bytes):
                    obj_str = obj.decode(DEF_ENCODING)
                else:
                    obj_str = obj
                f.write(obj_str)
        return obj
    except TypeError as e:
        raise e


def fs_read(file_path):
    """
    Convenience function to read an Object from a FilePath

    Args:
        file_path (str): The Full path including filename to read from

    Returns: The object that was read
    """
    try:
        with io.open(str(file_path), "r", encoding=DEF_ENCODING) as f:
            return f.read()
    except IOError as e:
        raise e


def read_bytes(file_path=None, url=None):
    """
    Return the bytes of a local file, or of an http or https download.

    Downloads wait up to ``config.long_max_wait`` and are limited to
    ``config.asset_download_max_bytes``. A URL can carry credentials, so
    errors name only the last part of its path and, for a refused download,
    the HTTP status.

    Args:
        file_path (str): Local file to read.
        url (str): http or https URL to download; used when file_path is not given.

    Returns:
        bytes: The content.

    Raises:
        ValueError: Neither or both sources are given, the file is not found,
            the URL is not http or https, or the download fails or is too large.
    """
    if bool(file_path) == bool(url):
        raise ValueError("Give exactly one of file_path or url")
    if file_path:
        if not os.path.exists(file_path):
            raise ValueError(f"File not found: {file_path}")
        with open(file_path, "rb") as f:
            return f.read()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("URL must use http or https")
    name = parsed.path.rsplit("/", 1)[-1]
    limit = nipyapi.config.asset_download_max_bytes
    too_large = f"Download of '{name}' exceeds the {limit}-byte limit"
    try:
        with requests.get(url, stream=True, timeout=nipyapi.config.long_max_wait) as response:
            if not response.ok:
                raise ValueError(f"Failed to download '{name}': HTTP {response.status_code}")
            if int(response.headers.get("Content-Length") or 0) > limit:
                raise ValueError(too_large)
            data = bytearray()
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError(too_large)
    except requests.RequestException as e:
        raise ValueError(f"Failed to download '{name}': {type(e).__name__}") from None
    return bytes(data)


def filter_obj(obj, value, key, greedy=True):
    """
    Implements a custom filter method because native datatypes don't have
    consistently named or located fields.

    Note that each object used by this function must be registered with
    identifier_types and identifiers in config

    Args:
        obj (varies): the NiFi or NiFi-Registry object to filter on
        value (str): the String value to look for
        key (str): the object key to filter against
        greedy (bool): If True, the value will be matched anywhere in the
            string, if False it will require exact match

    Returns: None if 0 matches, list if > 1, single Object entity if ==1

    """
    # Using the object class name as a lookup as they are unique within the
    # NiFi DTOs
    if isinstance(obj, list) and not obj:
        return None
    try:
        obj_class_name = obj[0].__class__.__name__
    except (TypeError, IndexError) as e:
        raise TypeError(
            "The passed object {0} is not a filterable nipyapi object".format(
                obj.__class__.__name__
            )
        ) from e
    # Check if this class has a registered filter in Nipyapi.config
    this_filter = nipyapi.config.registered_filters.get(obj_class_name, False)
    if not this_filter:
        registered_filters = " ".join(nipyapi.config.registered_filters.keys())
        raise ValueError(
            "{0} is not a registered NiPyApi filterable class, registered "
            "classes are {1}".format(obj_class_name, registered_filters)
        )
    # Check if the supplied key is part of the registered filter
    key_lookup = nipyapi.config.registered_filters[obj_class_name].get(key, False)
    if not key_lookup:
        valid_keys = " ".join(nipyapi.config.registered_filters[obj_class_name].keys())
        raise ValueError(
            "{0} is not a registered filter method for object {1}, valid "
            "methods are {2}".format(key, obj_class_name, valid_keys)
        )
    # List comprehension using reduce to unpack the list of keys in the filter
    if greedy:
        out = [i for i in obj if value in reduce(operator.getitem, key_lookup, i.to_dict())]
    else:
        out = [i for i in obj if value == reduce(operator.getitem, key_lookup, i.to_dict())]
    # Manage our return contract
    if not out:
        return None
    if len(out) > 1:
        return out
    return out[0]


def wait_to_complete(test_function, *args, **kwargs):
    """
    Implements a basic return loop for a given function which is capable of a
    True|False output

    Args:
        test_function: Function which returns a bool once the target
            state is reached
        delay (int): The number of seconds between each attempt, defaults to
            config.short_retry_delay
        max_wait (int): the maximum number of seconds before issuing a Timeout,
            defaults to config.short_max_wait
        *args: Any args to pass through to the test function
        **kwargs: Any Keword Args to pass through to the test function

    Returns (bool): True for success, False for not

    """
    log.info("Called wait_to_complete for function %s", test_function.__name__)
    delay = kwargs.pop("nipyapi_delay", nipyapi.config.short_retry_delay)
    max_wait = kwargs.pop("nipyapi_max_wait", nipyapi.config.short_max_wait)
    timeout = time.time() + max_wait
    while time.time() < timeout:
        log.debug("Calling test_function")
        test_result = test_function(*args, **kwargs)
        log.debug("Checking result")
        if test_result:
            log.info("Function output evaluated to True, returning output")
            return test_result
        log.info("Function output evaluated to False, sleeping...")
        time.sleep(delay)
    log.info("Hit Timeout, raising TimeOut Error")
    raise ValueError("Timed Out waiting for {0} to complete".format(test_function.__name__))


def wait_for_request(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    get_request,
    delete_request,
    nipyapi_delay=None,
    nipyapi_max_wait=None,
    request_attr="request",
    complete_attr="complete",
):
    """Wait for a submitted NiFi request and delete it only after completion.

    An unfinished request is not deleted on timeout, polling error or interruption,
    because deleting a NiFi request cancels the operation: a parameter context
    update stops partway and leaves the components it stopped stopped, and a drop
    stops with FlowFiles still queued. The operation instead runs to completion on
    the server, and NiFi expires the finished request itself. Individual
    verification result outcomes are returned unchanged; only the request-level
    failure_reason raises an error.

    Args:
        get_request: Bound callback returning an entity with a request DTO whose
            completion and failure_reason fields describe the operation.
        delete_request: Bound callback deleting the submitted request.
        nipyapi_delay (float): Poll interval; defaults to config.short_retry_delay.
        nipyapi_max_wait (float): Timeout; defaults to config.short_max_wait.
        request_attr (str): Entity attribute holding the request DTO; defaults to
            "request". A drop request uses "drop_request".
        complete_attr (str): DTO field that is truthy once the request has
            completed; defaults to "complete". A drop request uses "finished".

    Returns:
        The completed request DTO, retained before deletion.

    Raises:
        ValueError: Timeout or the completed request's failure_reason.
        Exception: Polling or deletion errors. A deletion error does not replace
            a terminal request failure.
    """

    def completed():
        request = getattr(get_request(), request_attr)
        return request if getattr(request, complete_attr) else False

    result = wait_to_complete(
        completed,
        nipyapi_delay=(
            nipyapi.config.short_retry_delay if nipyapi_delay is None else nipyapi_delay
        ),
        nipyapi_max_wait=(
            nipyapi.config.short_max_wait if nipyapi_max_wait is None else nipyapi_max_wait
        ),
    )
    try:
        delete_request()
    except Exception as exc:  # pylint: disable=broad-exception-caught
        if not result.failure_reason:
            raise
        log.warning("Could not delete completed failed request: %s", exc)
    if result.failure_reason:
        raise ValueError(result.failure_reason)
    return result


def needs_property_write(component, properties):
    """Return True if writing the requested properties would change a component.

    For ensure functions, which should only write when something changed. A
    requested sensitive property always counts as a change, because NiFi reads
    sensitive values back masked and they cannot be compared. Only the requested
    keys are compared; properties not requested are ignored. NiFi holds values as
    strings, so a requested number or bool is compared as NiFi would store it
    (5 as "5", True as "true").

    Args:
        component: A component DTO with descriptors and properties, such as
            ControllerServiceDTO or ParameterProviderDTO.
        properties (dict): The requested property names and values.

    Returns:
        bool: True if any requested property is sensitive or differs.
    """
    descriptors = component.descriptors or {}
    current = component.properties or {}
    return any(
        getattr(descriptors.get(key), "sensitive", False)
        or current.get(key) != _as_property_string(value)
        for key, value in (properties or {}).items()
    )


def _as_property_string(value):
    """Return a requested property value as NiFi stores it; None stays None."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def wait_for_validation(get_entity, nipyapi_max_wait=None):
    """Wait until a component's validation_status is no longer VALIDATING.

    Reads entity.component.validation_status, which processor, controller
    service, parameter provider and registry client DTOs all carry. This only
    waits for NiFi to finish validating; it does not run the verify_* checks.
    NiFi's own start and enable calls already retry while a component is
    validating, so call this when you need the settled status itself.

    Args:
        get_entity: Zero-argument callable returning a fresh component entity.
        nipyapi_max_wait (float): Timeout; defaults to config.long_max_wait,
            because slow validations (a service that contacts an external
            system) are what this waits for.

    Returns:
        The refreshed entity, whose status is VALID, INVALID or similar.

    Raises:
        ValueError: Timed out while still VALIDATING.
    """

    def validated():
        entity = get_entity()
        return entity if entity.component.validation_status != "VALIDATING" else False

    return wait_to_complete(
        validated,
        nipyapi_max_wait=(
            nipyapi.config.long_max_wait if nipyapi_max_wait is None else nipyapi_max_wait
        ),
    )


def is_endpoint_up(endpoint_url):  # pylint: disable=too-many-return-statements
    """
    Tests if a URL is available for requests

    A service is considered "up" if it responds with:
    - Success codes (200-399)
    - Authentication required codes (401, 403) - service is ready for auth
    - SSL certificate verification errors - service up but cert issues

    SSL handshake failures (UNEXPECTED_EOF, etc.) indicate service not ready.

    Args:
        endpoint_url (str): The URL to test

    Returns (bool): True if service is ready for requests, False if not

    """
    log.info("Called is_endpoint_up with args %s", locals())
    try:
        response = requests.get(endpoint_url, timeout=nipyapi.config.short_max_wait)
        if response.status_code:
            # Service ready: success codes or auth required
            if (200 <= response.status_code < 400) or response.status_code in (401, 403):
                log.info("Got status %s from endpoint, service ready", response.status_code)
                return True
            log.info("Got status code %s from endpoint, service not ready", response.status_code)
        return False
    except (
        requests.ConnectionError,
        requests.exceptions.SSLError,
        requests.exceptions.ReadTimeout,
    ) as e:
        log.info("Got Error of type %s with details %s", type(e), str(e))
        if "SSLError" in str(type(e)):
            error_str = str(e)
            # Only treat specific SSL errors as "service ready"
            if any(
                indicator in error_str
                for indicator in [
                    "CERTIFICATE_VERIFY_FAILED",
                    "WRONG_VERSION_NUMBER",
                    "certificate verify failed",
                ]
            ):
                log.info("Got SSL cert error, service up but certificate issues")
                return True
            log.info("Got SSL handshake error, service not ready yet")
            return False
        if "ReadTimeout" in str(type(e)):
            # Check if this is an SSL handshake timeout
            error_str = str(e)
            if "handshake" in error_str.lower() or "ssl" in error_str.lower():
                log.info("Got SSL handshake timeout, service not ready yet")
                return False
            log.info("Got read timeout, service not ready")
            return False
        log.info("Got ConnectionError, service not ready")
        return False


def set_endpoint(endpoint_url, ssl=False, login=False, username=None, password=None):
    """Sets the endpoint when switching between instances of NiFi or other projects.

    Args:
        endpoint_url (str): The URL to set as the endpoint
        ssl (bool): Whether to use SSL context for HTTPS connections
        login (bool): Whether to attempt token-based login
        username (str): The username to use for login
        password (str): The password to use for login

    Returns (bool): True for success
    """
    log.info("Called set_endpoint with args %s", locals())

    if "nifi-api" in endpoint_url:
        configuration = nipyapi.config.nifi_config
        service = "nifi"
    elif "registry-api" in endpoint_url:
        configuration = nipyapi.config.registry_config
        service = "registry"
    else:
        raise ValueError("Endpoint not recognised")

    log.info("Setting %s endpoint to %s", service, endpoint_url)
    if configuration.api_client:
        nipyapi.security.service_logout(service)
        configuration.api_client = None

    # remove any trailing slash to avoid hard to spot errors
    configuration.host = endpoint_url.rstrip("/")

    # Handle authentication - maintain backwards compatibility with ssl parameter
    if ssl and login and "https://" in endpoint_url:
        # Original behavior: only login when ssl=True, login=True, AND HTTPS URL
        # Registry HTTP doesn't require authentication, only HTTPS does
        nipyapi.security.service_login(service, username=username, password=password)
    elif login and not endpoint_url.startswith("https://"):
        # Warn about insecure login attempts over HTTP
        log.warning(
            "Login requested for HTTP URL %s. Consider using HTTPS for secure authentication.",
            endpoint_url,
        )

    # One-time supported-version enforcement
    try:
        enforce_min_ver("2", service=service)
    except Exception as e:  # pylint: disable=broad-except
        log.debug("Version check skipped or failed for %s: %s", service, e)
    return True


# pylint: disable=R0913,R0902,R0917,R0903
class DockerContainer:  # pragma: no cover
    """Removed in 1.x (NiFi 2.x). Use Docker Compose or external tooling.

    This class is kept as a stub to raise a clear error for callers
    who still import it. It will be removed in a future release.
    """

    def __init__(self, *args, **kwargs):
        raise RuntimeError(
            "DockerContainer has been removed. Use Docker Compose or external tooling."
        )


# pylint: disable=W0703,R1718
def start_docker_containers(*args, **kwargs):  # pragma: no cover
    """
    Removed in 1.x (NiFi 2.x). Use Docker Compose or external tooling.

    This function is kept as a stub to raise a clear error for callers
    who still import it. It will be removed in a future release.
    """
    raise RuntimeError(
        "start_docker_containers has been removed. Use Docker Compose or external tooling."
    )


class VersionError(Exception):
    """Error raised when a feature is not supported in the current version"""


def check_version(base, comparator=None, service="nifi", default_version="2.0.0"):
    """
    Compares version base against either version comparator, or the version
    of the currently connected service instance.

    Since NiFi is java, it may return a version with -SNAPSHOT as part of it.
    As such, that will be stripped from either the comparator version or
    the version returned from NiFi

    Args:
        base (str): The base version for the comparison test
        comparator (optional[str]): The version to compare against
        default_version (optional[str]): The version to assume the service is
            if the check cannot be completed
        service (str): The service to test the version against, currently
            only supports NiFi

    Returns (int): -1/0/1 if base is lower/equal/newer than comparator

    Raises:
        VersionError: When a feature is not supported in the current version
    """

    def strip_version_string(version_string):
        # Reduces the string to only the major.minor.patch version
        return ".".join(version_string.split("-")[0].split(".")[:3])

    assert isinstance(base, str)
    assert comparator is None or isinstance(comparator, str)
    assert service in ["nifi", "registry"]
    ver_a = version.parse(strip_version_string(base))
    if comparator:
        ver_b = version.parse(strip_version_string(comparator))
    elif service == "registry":
        try:
            reg_ver = nipyapi.system.get_registry_version_info()
            ver_b = version.parse(strip_version_string(reg_ver))
        except Exception:  # pylint: disable=broad-exception-caught
            log.warning("Unable to get registry About version, assuming %s", default_version)
            ver_b = version.parse(default_version)
    else:
        nifi_ver = nipyapi.system.get_nifi_version_info()
        nifi_ver_str = getattr(nifi_ver, "ni_fi_version", nifi_ver)
        ver_b = version.parse(strip_version_string(nifi_ver_str))
    if ver_b > ver_a:
        return -1
    if ver_b < ver_a:
        return 1
    return 0


def validate_parameters_versioning_support(
    verify_nifi=True, verify_registry=True  # pylint: disable=unused-argument
):  # pylint: disable=unused-argument
    """
    Convenience method to check if Parameters are supported
    Args:
        verify_nifi (bool): If True, check NiFi meets the min version
        verify_registry (bool): If True, check Registry meets the min version
    """
    # NiFi 2.x/Registry 2.x support Parameter Contexts in versioned flows.
    # Legacy warnings for <1.10 (NiFi) or <0.6 (Registry) removed as we no
    # longer support those platform versions.
    return None


def extract_oidc_user_identity(token_data):
    """
    Extract user identity (UUID) from OIDC token response.

    This function decodes the JWT access token to extract the 'sub' (subject) field,
    which contains the user's unique identifier that NiFi uses for policy assignment.

    Args:
        token_data (dict): The full OAuth2 token response from service_login_oidc()
                          when called with return_token_info=True

    Returns:
        str: The user identity UUID from the token's 'sub' field

    Raises:
        ValueError: If the token cannot be decoded or doesn't contain expected fields
    """
    try:
        access_token = token_data.get("access_token")
        if not access_token:
            raise ValueError("No access_token found in token data")

        # JWT tokens have 3 parts separated by dots: header.payload.signature
        parts = access_token.split(".")
        if len(parts) < 2:
            raise ValueError("Invalid JWT token format")

        # Decode the payload (second part)
        payload = parts[1]
        # Add padding for base64 decoding if needed
        payload += "=" * (4 - len(payload) % 4)
        decoded_payload = base64.b64decode(payload)
        payload_json = json.loads(decoded_payload)

        # Extract the 'sub' (subject) field which contains the user UUID
        user_uuid = payload_json.get("sub")
        if not user_uuid:
            raise ValueError("No 'sub' field found in JWT token payload")

        return user_uuid

    except Exception as e:
        raise ValueError(f"Failed to extract user identity from OIDC token: {e}") from e


def validate_templates_version_support():
    """
    Validate that the current version of NiFi supports Templates API
    """
    enforce_max_ver("2", service="nifi", error_message="Templates are deprecated in NiFi 2.x")


def enforce_max_ver(max_version, bool_response=False, service="nifi", error_message=None):
    """
    Raises an error if target NiFi environment is at or above the max version
    """
    if check_version(max_version, service=service) == -1:
        if not bool_response:
            raise VersionError(
                error_message
                or "This function is not available " "in NiFi {} or above".format(max_version)
            )
        return True
    return False


def enforce_min_ver(min_version, bool_response=False, service="nifi"):
    """
    Raises an error if target NiFi environment is not minimum version.

    Args:
        min_version (str): Version to check against
        bool_response (bool): If True, will return True instead of raising error
        service (str): nifi or registry

    Returns:
        (bool) or (NotImplementedError)
    """
    if check_version(min_version, service=service) == 1:
        if not bool_response:
            raise VersionError(
                "This function is not available " "before NiFi version " + str(min_version)
            )
        return True
    return False


def infer_object_label_from_class(obj):
    """
    Returns the expected STRING label for an object class required by certain
        functions.

    Args:
        obj: The object to infer the name of

    Returns:
        str of the relevant name, or raises an AssertionError

    """
    if isinstance(obj, nipyapi.nifi.ProcessorEntity):
        return "PROCESSOR"
    if isinstance(obj, nipyapi.nifi.FunnelEntity):
        return "FUNNEL"
    if isinstance(obj, nipyapi.nifi.PortEntity):
        return obj.port_type
    if isinstance(obj, nipyapi.nifi.RemoteProcessGroupDTO):
        return "REMOTEPROCESSGROUP"
    if isinstance(obj, nipyapi.nifi.RemoteProcessGroupPortDTO):
        # get RPG summary, find id of obj in input or output list
        parent_rpg = nipyapi.canvas.get_remote_process_group(obj.group_id, True)
        if obj.id in [x.id for x in parent_rpg["input_ports"]]:
            return "REMOTE_INPUT_PORT"
        if obj.id in [x.id for x in parent_rpg["output_ports"]]:
            return "REMOTE_OUTPUT_PORT"
        raise ValueError("Remote Port not present as expected in RPG")
    raise AssertionError("Object Class not recognised for this function")


def bypass_slash_encoding(service, bypass):
    """
    Instructs the API Client to bypass encoding the '/' character

    Args:
        service (str): 'nifi' or 'registry'
        bypass (bool): True will not encode '/' in fields via API calls

    Returns:
        None

    """
    assert service in ["nifi", "registry"]
    assert isinstance(bypass, bool)
    current_config = getattr(nipyapi, service).configuration
    if bypass:
        if "/" not in current_config.safe_chars_for_path_param:
            current_config.safe_chars_for_path_param += "/"
    else:
        current_config.safe_chars_for_path_param = copy(nipyapi.config.default_safe_chars)


@contextmanager
def rest_exceptions():
    """Simple exception wrapper for Rest Exceptions"""
    try:
        yield
    except (nipyapi.nifi.rest.ApiException, nipyapi.registry.rest.ApiException) as e:
        raise ValueError(e.body) from e


def exception_handler(status_code=None, response=None):
    """Simple Function wrapper to handle HTTP Status Exceptions"""

    def func_wrapper(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            try:
                return f(*args, **kwargs)
            except (nipyapi.nifi.rest.ApiException, nipyapi.registry.rest.ApiException) as e:
                if status_code is not None and e.status == int(status_code):
                    return response
                raise ValueError(e.body) from e

        return wrapper

    return func_wrapper


def resolve_relative_paths(file_path, root_path=None):
    """
    Convert a relative path to absolute, leave absolute paths unchanged.

    Essential for SSL/TLS certificate configuration where libraries typically
    require absolute paths to avoid ambiguity about file locations.

    Args:
        file_path (str or None): File path to resolve
        root_path (str, optional): Root directory for relative path resolution.
                                  Defaults to PROJECT_ROOT_DIR if not specified.

    Returns:
        str or None: Absolute path if input was a relative path string,
                    unchanged if input was absolute path or None.

    Example::

        >>> resolve_relative_paths('certs/ca.pem', '/project')
        '/project/certs/ca.pem'
        >>> resolve_relative_paths('/etc/ssl/ca.pem')
        '/etc/ssl/ca.pem'
        >>> resolve_relative_paths(None)
        None
    """

    if file_path is None or not isinstance(file_path, str) or not file_path.strip():
        return file_path

    if os.path.isabs(file_path):
        return file_path

    # Use provided root or default to package root directory
    effective_root = root_path or os.path.dirname(nipyapi.config.PROJECT_ROOT_DIR)
    return os.path.join(effective_root, file_path)


def getenv(name: str, default: Optional[str] = None) -> Optional[str]:
    """
    Enhanced environment variable getter with None handling.

    Args:
        name (str): Environment variable name
        default (Optional[str]): Default value if variable not set

    Returns:
        Optional[str]: Environment variable value or default
    """
    val = os.getenv(name)
    return val if val is not None else default


def parse_bool(value, default=None):  # pylint: disable=too-many-return-statements
    """
    Parse a value as boolean.

    Handles string values from CLI parameters (where fire passes --flag=false
    as the string "false") and environment variables. Also passes through
    actual bool values unchanged.

    This function addresses the CLI boolean parameter gotcha where fire passes
    --flag=false as the string "false", which is truthy in Python. Use this
    to safely convert CLI parameters to boolean.

    Args:
        value: The value to parse (str, bool, or None)
        default: Value to return if input is None

    Returns:
        bool or default value if input is None

    Example::

        >>> parse_bool("false")  # False (handles CLI --flag=false)
        >>> parse_bool("0")      # False
        >>> parse_bool("yes")    # True
        >>> parse_bool(True)     # True (passthrough)
        >>> parse_bool(None, default=False)  # False
    """
    # Handle None
    if value is None:
        return default

    # Pass through actual booleans unchanged
    if isinstance(value, bool):
        return value

    # Handle string values
    if isinstance(value, str):
        val_clean = value.strip().lower()

        # Handle empty string as falsy
        if val_clean == "":
            return False

        # Handle JSON-style booleans directly
        if val_clean in ("true", "false"):
            return json.loads(val_clean)

        # Handle common falsy patterns
        if val_clean in ("0", "no", "off", "n"):
            return False

        # Everything else is truthy (including '1', 'yes', 'on', 'y', etc.)
        return True

    # For other types, use Python's truthiness
    return bool(value)


def parse_json(value, label, expected_type):
    """
    Parse a CLI or environment value given as JSON.

    fire passes a JSON argument either already parsed or as a string, and
    environment variables are always strings. Strings are parsed; other values
    pass through. Either way the result must be of expected_type.

    Args:
        value: The value to parse (str, parsed value, or None)
        label (str): Argument name used in error messages
        expected_type (dict or list): The type the result must be

    Returns:
        The parsed value, or None if value is None or an empty string

    Raises:
        ValueError: The string is not valid JSON, or the result is not expected_type

    Example::

        >>> parse_json('{"a": "1"}', "parameters", dict)  # {'a': '1'}
        >>> parse_json(["a"], "names", list)  # ['a'] (passthrough)
        >>> parse_json(None, "names", list)  # None
    """
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in {label}: {e}") from e
    if not isinstance(value, expected_type):
        kind = "object with key-value pairs" if expected_type is dict else expected_type.__name__
        raise ValueError(f"{label} must be a JSON {kind}")
    return value


def getenv_bool(name: str, default: Optional[bool] = None) -> Optional[bool]:
    """
    Parse environment variable as boolean.

    Convenience wrapper around parse_bool() for environment variables.
    Handles common boolean environment variable patterns.

    Args:
        name (str): Environment variable name
        default (Optional[bool]): Default value if variable not set

    Returns:
        Optional[bool]: Boolean value or default if not set

    Example::

        >>> os.environ['MY_FLAG'] = '0'
        >>> getenv_bool('MY_FLAG')  # False
        >>> os.environ['MY_FLAG'] = 'true'
        >>> getenv_bool('MY_FLAG')  # True
        >>> getenv_bool('UNSET_FLAG', False)  # False
    """
    val = os.getenv(name)
    if val is None:
        return default
    return parse_bool(val)


def format_timestamp(ts=None, fmt=None):
    """
    Format a timestamp as a string.

    Converts a timestamp to a formatted string. Defaults to ISO 8601 format
    with millisecond precision as expected by NiFi APIs.

    Args:
        ts (None or datetime or str): Timestamp to format. None uses current UTC,
            datetime formats directly (assumes UTC if naive), str parses as ISO 8601.
        fmt (str or None): strftime format string. Defaults to ISO 8601 with
            milliseconds ("%Y-%m-%dT%H:%M:%S.{ms}Z").

    Returns:
        str: Formatted timestamp string. Default format includes millisecond
            precision and 'Z' suffix indicating UTC.

    Example::

        >>> format_timestamp()  # Current time, ISO 8601
        '2025-01-15T12:30:45.123Z'
        >>> from datetime import datetime, timezone
        >>> dt = datetime(2025, 1, 15, 12, 30, 45, 123456, tzinfo=timezone.utc)
        >>> format_timestamp(dt)
        '2025-01-15T12:30:45.123Z'
        >>> format_timestamp(dt, fmt="%Y-%m-%d")
        '2025-01-15'
        >>> format_timestamp("2025-01-15T12:30:45.123Z", fmt="%Y-%m-%d")
        '2025-01-15'
    """
    if ts is None:
        dt = datetime.now(timezone.utc)
    elif isinstance(ts, datetime):
        dt = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    elif isinstance(ts, str):
        # Parse ISO 8601 string - handle 'Z' suffix
        ts_clean = ts.replace("Z", "+00:00") if ts.endswith("Z") else ts
        dt = datetime.fromisoformat(ts_clean)
    else:
        raise TypeError(f"Expected None, datetime, or str; got {type(ts).__name__}")

    if fmt is not None:
        return dt.strftime(fmt)

    # Default: ISO 8601 with milliseconds and Z suffix
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
