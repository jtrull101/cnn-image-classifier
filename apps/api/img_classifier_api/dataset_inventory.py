"""Bound dataset item enumeration to a single requested page."""

from os import scandir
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
    names: list[str] = []
    if root.exists():
        with scandir(root) as entries:
            names = [entry.name for entry in entries if entry.is_dir()]
    page, next_cursor = page_by_name(names, str, limit, cursor, skip)
    return ListDatasetsResponse(
        datasets=[
            DatasetSummary(
                name=entry.name, path=str(entry), num_items=sum(1 for _ in entry.iterdir())
            )
            for entry in map(root.joinpath, page)
        ],
        datasets_dir=str(root),
        total=len(names),
        next_cursor=next_cursor,
    )
