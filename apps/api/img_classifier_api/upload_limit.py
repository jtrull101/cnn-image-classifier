"""The largest image a client may upload, from the environment."""

from collections.abc import Mapping

_VARIABLE = "IMG_CLASSIFIER_MAX_UPLOAD_BYTES"
_DEFAULT_BYTES = 10 * 1024 * 1024


class UploadLimitError(Exception):
    """The configured upload limit is unusable."""


def max_upload_bytes(env: Mapping[str, str]) -> int:
    """The upload limit in bytes set in ``env``, or the default when unset.

    Raises:
        UploadLimitError: when it is set to something other than a whole number above 0.
    """
    raw = env.get(_VARIABLE, "").strip()
    if not raw:
        return _DEFAULT_BYTES
    try:
        limit = int(raw)
    except ValueError:
        limit = 0
    if limit <= 0:
        raise UploadLimitError(f"{_VARIABLE} must be a whole number above 0")
    return limit
