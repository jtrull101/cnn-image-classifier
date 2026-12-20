"""The largest image a client may upload, from the environment."""

from collections.abc import Mapping

from fastapi import HTTPException, UploadFile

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


async def read_comparison_image(file: UploadFile, limit: int) -> bytes:
    """Bound the shared image before model-specific errors can mask an upload rejection."""
    contents = await file.read(limit + 1)
    if len(contents) > limit:
        raise HTTPException(413)
    return contents
