from io import BytesIO
from pathlib import PurePosixPath
from typing import Annotated, Literal
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Body, Depends, Response
from pydantic import BaseModel
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.errors import AppError
from app.modules.auth.guard import require_authenticated_actor
from app.modules.campus_adapter.delivery import MAX_BYTES

router = APIRouter(
    prefix="/api/v1/insights",
    tags=["DES-05 QA Orchestrator"],
    dependencies=[Depends(require_authenticated_actor)],
)


class PdfSummary(BaseModel):
    pages: int


class ZipSummary(BaseModel):
    count: int
    extensions: list[str]


@router.post("/file-check/{kind}")
def inspect_file(
    kind: Literal["pdf", "zip"],
    content: Annotated[bytes, Body(media_type="application/octet-stream")],
    response: Response,
) -> PdfSummary | ZipSummary:
    response.headers["Cache-Control"] = "private, no-store"
    if len(content) > MAX_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "文件超过 25 MiB")
    try:
        with BytesIO(content) as stream:
            if kind == "pdf":
                return PdfSummary(pages=len(PdfReader(stream).pages))
            with ZipFile(stream) as archive:
                files = [
                    PurePosixPath(item.filename)
                    for item in archive.infolist()
                    if not item.is_dir() and not item.filename.startswith("__MACOSX/")
                ]
                extensions = {path.suffix[1:].lower() for path in files if path.suffix}
                return ZipSummary(count=len(files), extensions=sorted(extensions))
    except (PyPdfError, BadZipFile, ValueError, OSError) as exc:
        raise AppError(422, "UNREADABLE_FILE", f"无法读取 {kind.upper()}") from exc
