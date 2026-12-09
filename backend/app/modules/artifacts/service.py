"""Artifact metadata in PostgreSQL, bytes in `ArtifactStorage`. The caller owns the transaction."""

import asyncio
import re
import unicodedata
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.chat import Artifact
from app.modules.artifacts.storage import ArtifactStorage

_SLUG_PART_MAX = 40


def _slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:_SLUG_PART_MAX].strip("-")


def artifact_filename(role_title: str, company_name: str) -> str:
    """`prospect-<role>-<company>.html`: ASCII letters, digits and hyphens only."""
    parts = [p for p in (_slug(role_title), _slug(company_name)) if p]
    return "-".join(["prospect", *parts] if parts else ["prospect", "document"]) + ".html"


def artifact_not_found() -> NotFoundError:
    return NotFoundError(title="Artifact not found")


class ArtifactService:
    def __init__(self, session: AsyncSession, storage: ArtifactStorage) -> None:
        self.session = session
        self.storage = storage

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        run_id: uuid.UUID,
        data: bytes,
        mime_type: str,
        title: str,
        filename: str,
    ) -> Artifact:
        """Store the file under a server-generated key and add its metadata row."""
        artifact_id = uuid.uuid4()
        key = f"{user_id}/{artifact_id}.html"
        stored = await asyncio.to_thread(self.storage.put, key, data)
        artifact = Artifact(
            id=artifact_id,
            user_id=user_id,
            run_id=run_id,
            type="document",
            title=title[:300],
            filename=filename,
            mime_type=mime_type,
            storage_key=stored.key,
            size_bytes=stored.size,
            sha256=stored.sha256,
        )
        self.session.add(artifact)
        try:
            await self.session.flush()
            await self.session.refresh(artifact)
        except BaseException:
            # The row never existed: do not leave an orphan file behind.
            await asyncio.to_thread(self.storage.delete, key)
            raise
        return artifact

    async def get_owned(self, user_id: uuid.UUID, artifact_id: uuid.UUID) -> Artifact:
        artifact = (
            await self.session.execute(
                select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
            )
        ).scalar_one_or_none()
        if artifact is None:
            raise artifact_not_found()
        return artifact

    async def read(self, artifact: Artifact) -> bytes:
        try:
            return await asyncio.to_thread(self.storage.open, artifact.storage_key)
        except FileNotFoundError:
            raise artifact_not_found() from None
