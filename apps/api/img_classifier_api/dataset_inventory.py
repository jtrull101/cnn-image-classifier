"""Bound dataset item enumeration to a single requested page."""

from pathlib import Path

from pydantic import BaseModel, Field

from img_classifier_api.pagination import page_by_name


class DatasetSummary(BaseModel):
    """Summary of a single local dataset."""

    name: str
    path: str
    num_items: int = Field(
        ..., description="Number of top-level items (files + dirs) in the dataset"
    )


class ListDatasetsResponse(BaseModel):
    """Response listing available local datasets."""

    datasets: list[DatasetSummary]
    datasets_dir: str
    total: int = Field(..., description="Number of datasets in all pages")
    next_cursor: str | None = Field(
        None, description="Pass as `cursor` to get the next page; null on the last page"
    )


def dataset_page(root: Path, limit: int, cursor: str | None, skip: int) -> ListDatasetsResponse:
    """Sort directory names before counting contents, keeping all filesystem work off-loop."""
    entries = [entry for entry in root.iterdir() if entry.is_dir()] if root.exists() else []
    page, next_cursor = page_by_name(entries, lambda entry: entry.name, limit, cursor, skip)
    return ListDatasetsResponse(
        datasets=[
            DatasetSummary(
                name=entry.name, path=str(entry), num_items=sum(1 for _ in entry.iterdir())
            )
            for entry in page
        ],
        datasets_dir=str(root),
        total=len(entries),
        next_cursor=next_cursor,
    )
