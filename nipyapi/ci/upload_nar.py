"""Upload a NAR extension to NiFi."""

import logging
import os
from typing import Optional

import nipyapi

log = logging.getLogger(__name__)


def upload_nar(
    file_path: Optional[str] = None,
    timeout: Optional[int] = None,
    skip_existing: Optional[bool] = None,
) -> dict:
    """
    Upload a NAR extension file to NiFi and wait for installation.

    With skip_existing, a NAR already installed with the same coordinate and
    SHA-256 digest is left in place and not uploaded again; ``uploaded`` tells
    a caller whether this call installed it, for example to remove only the
    NARs it installed when cleaning up a shared runtime.

    Args:
        file_path: Path to the NAR file.
            Env: NIFI_NAR_FILE_PATH
        timeout: Seconds to wait for installation. Defaults to 120.
            Env: NIFI_NAR_TIMEOUT
        skip_existing: Leave a matching installed NAR in place.
            Env: NIFI_NAR_SKIP_EXISTING (default: false)

    Returns:
        dict with:
            - identifier: NAR identifier
            - group: Maven group ID
            - artifact: Maven artifact ID
            - version: Maven version
            - state: Installation state
            - uploaded: "true" if this call uploaded the NAR, else "false"
            - extension_count: Number of extensions in the NAR
            - processors: List of processor types
            - controller_services: List of controller service types

    Raises:
        ValueError: Missing required parameters, file not found, or installation fails

    Example::

        nipyapi ci upload_nar --file_path /path/to/my-nar-1.0.0.nar
    """
    # Get from environment if not provided
    file_path = file_path or os.environ.get("NIFI_NAR_FILE_PATH")
    if timeout is None:
        timeout = int(os.environ.get("NIFI_NAR_TIMEOUT", "120"))
    if skip_existing is None:
        skip_existing = nipyapi.utils.getenv_bool("NIFI_NAR_SKIP_EXISTING", default=False)
    else:
        skip_existing = nipyapi.utils.parse_bool(skip_existing, default=False)

    # Validate
    if not file_path:
        raise ValueError("file_path is required (or set NIFI_NAR_FILE_PATH)")

    if not os.path.exists(file_path):
        raise ValueError(f"NAR file not found: {file_path}")

    with open(file_path, "rb") as f:
        file_bytes = f.read()
    nar = nipyapi.extensions.get_installed_nar(file_bytes) if skip_existing else None
    uploaded = nar is None
    if uploaded:
        log.info("Uploading NAR: %s (timeout=%ds)", file_path, timeout)
        nar = nipyapi.extensions.upload_nar(
            file_bytes=file_bytes, filename=os.path.basename(file_path), timeout=timeout
        )
    else:
        log.info("NAR already installed with same digest: %s", nar.identifier)
    coord = nar.coordinate

    log.info(
        "Installed: %s:%s:%s (%d extensions)",
        coord.group if coord else None,
        coord.artifact if coord else None,
        coord.version if coord else None,
        nar.extension_count or 0,
    )

    # Get component details
    processors = []
    controller_services = []
    details = nipyapi.extensions.get_nar_details(nar.identifier)
    if details:
        processors = [p.type for p in (details.processor_types or [])]
        controller_services = [c.type for c in (details.controller_service_types or [])]

    return {
        "identifier": nar.identifier,
        "group": coord.group if coord else None,
        "artifact": coord.artifact if coord else None,
        "version": coord.version if coord else None,
        "state": nar.state,
        "uploaded": str(uploaded).lower(),
        "extension_count": nar.extension_count or 0,
        "processors": processors,
        "controller_services": controller_services,
    }
