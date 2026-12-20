"""Report batch progress and failures by position without accepting upload names."""

from fastapi import HTTPException

from img_classifier_api.websocket_manager import WebSocketManager


async def report_success(manager: WebSocketManager, batch_id: str, index: int, total: int) -> None:
    """Broadcast the one-based position of a successfully processed image."""
    await manager.send_batch_progress(batch_id, index + 1, total)


def failure_message(index: int, cause: Exception) -> str:
    """Identify the failed item by position without including the submitted name."""
    outcome = "refused" if isinstance(cause, HTTPException) else "failed"
    return f"Batch item {index + 1} {outcome}: {cause}"
