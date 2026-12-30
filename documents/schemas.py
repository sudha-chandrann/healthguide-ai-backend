from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DocumentListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1, le=10000)
    page_size: int = Field(default=20, ge=1, le=100)
    status: Literal["pending", "processing", "completed", "failed"] | None = None


class UploadForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(default="", max_length=255)


class TitleUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(max_length=255)