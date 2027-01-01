"""Upload an asset to a parameter context."""

import logging
import os
import urllib.parse
from typing import Optional

import nipyapi

from ._parameter_plan import apply_changes, plan_changes, target_context

log = logging.getLogger(__name__)


# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
def upload_asset(
    process_group_id: Optional[str] = None,
    context_id: Optional[str] = None,
    file_path: Optional[str] = None,
    url: Optional[str] = None,
    filename: Optional[str] = None,
    param_name: Optional[str] = None,
) -> dict:
    """
    Upload an asset and optionally link it to a parameter.

    This function uploads a file (from local path or URL) as an asset to a
    parameter context, and can optionally update a parameter to reference it.

    If the context already holds an asset with the same name and the same
    content (its SHA-256 digest matches the file's), the upload is skipped and
    the existing asset is used. Otherwise the file is uploaded; under a name
    already in the context, NiFi replaces that asset's content and keeps its ID,
    so parameters bound to it stay bound, and NiFi restarts the components that
    reference it. URL downloads must use http or https and
    are bounded by ``nipyapi.config.long_max_wait`` and
    ``nipyapi.config.asset_download_max_bytes``. Logs and errors name the file,
    not the URL, which can carry credentials.

    When param_name is given, the asset is uploaded to and bound in the context
    that defines the parameter, which may be an inherited one. The binding keeps
    the parameter's sensitivity and description, and is skipped when the
    parameter already references the asset. A parameter not defined in any
    context is created in the given context. A parameter that a parameter
    provider supplies raises ValueError before anything is uploaded.

    Args:
        process_group_id: Process group to find parameter context from.
            Env: NIFI_PROCESS_GROUP_ID
        context_id: Direct parameter context ID (alternative to process_group_id).
            Env: NIFI_PARAMETER_CONTEXT_ID
        file_path: Path to local file to upload.
            Env: NIFI_ASSET_FILE_PATH
        url: URL to download file from (alternative to file_path).
            Env: NIFI_ASSET_URL
        filename: Override the filename (defaults to basename from path/URL).
            Env: NIFI_ASSET_FILENAME
        param_name: If provided, update this parameter to reference the asset.
            Env: NIFI_ASSET_PARAM_NAME

    Returns:
        dict with keys: asset_id, asset_name, asset_digest, context_id,
        context_name, uploaded, and parameter_updated.

    Raises:
        ValueError: Missing required parameters, file not found, or a
            download that fails or breaks the limits

    Example::

        # Upload from URL and link to parameter
        nipyapi ci upload_asset \\
            --url https://jdbc.postgresql.org/download/postgresql-42.7.6.jar \\
            --context_id abc123 \\
            --param_name "PostgreSQL JDBC Driver"

        # Upload from file path
        nipyapi ci upload_asset \\
            --file_path /path/to/driver.jar \\
            --process_group_id def456
    """
    # Get from environment if not provided
    process_group_id = process_group_id or os.environ.get("NIFI_PROCESS_GROUP_ID")
    context_id = context_id or os.environ.get("NIFI_PARAMETER_CONTEXT_ID")
    file_path = file_path or os.environ.get("NIFI_ASSET_FILE_PATH")
    url = url or os.environ.get("NIFI_ASSET_URL")
    filename = filename or os.environ.get("NIFI_ASSET_FILENAME")
    param_name = param_name or os.environ.get("NIFI_ASSET_PARAM_NAME")

    # Validate inputs
    if not process_group_id and not context_id:
        raise ValueError(
            "Either process_group_id or context_id is required "
            "(or set NIFI_PROCESS_GROUP_ID or NIFI_PARAMETER_CONTEXT_ID)"
        )

    if not file_path and not url:
        raise ValueError(
            "Either file_path or url is required "
            + "(or set NIFI_ASSET_FILE_PATH or NIFI_ASSET_URL)"
        )

    ctx = target_context(process_group_id, context_id)
    if file_path and not os.path.exists(file_path):
        raise ValueError(f"File not found: {file_path}")

    # The asset lives in the context that defines the parameter
    asset_context_id, asset_context_name = ctx.id, ctx.component.name
    owner = None
    if param_name:
        owner = nipyapi.parameters.get_parameter_ownership_map(ctx.id).get(param_name)
        if owner:
            asset_context_id, asset_context_name = owner["context_id"], owner["context_name"]
            if owner["provided"]:
                raise ValueError(
                    f"Parameter '{param_name}' is supplied by a parameter provider "
                    f"in context {asset_context_name}; it cannot be bound to an asset"
                )
    log.info("Using parameter context: %s (%s)", asset_context_name, asset_context_id)

    if filename is None:
        filename = (
            urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
            if url
            else os.path.basename(file_path)
        )
    file_bytes = nipyapi.utils.read_bytes(file_path=file_path, url=url)
    asset = nipyapi.parameters.ensure_asset(asset_context_id, filename, file_bytes)
    uploaded = asset["uploaded"]

    result = {
        "asset_id": asset["id"],
        "asset_name": asset["name"],
        "asset_digest": asset["digest"],
        "context_id": asset_context_id,
        "context_name": asset_context_name,
        "uploaded": str(uploaded).lower(),
        "parameter_updated": "false",
    }

    if not param_name:
        return result
    result["parameter_name"] = param_name

    binding = {param_name: asset}
    plan = plan_changes(
        ctx.id,
        owner_values=binding if owner else None,
        target_values=None if owner else binding,
    )
    updated = apply_changes(plan)
    result["parameter_updated"] = str(bool(updated)).lower()
    if updated:
        log.info("Updated parameter '%s' to reference '%s'", param_name, asset["name"])

    return result
