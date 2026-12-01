"""Layer 2: GovInfo Compilation of Presidential Documents package listings.

Packages are upserted. The checkpoint moves to the run's start time only in the
same transaction that stores the packages, so a failed load never skips data.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_factory
from app.models.executive import GovInfoPackage
from app.normalize.dates import normalize_date
from app.normalize.executive_common import aware_datetime, read_staging, save_source_state
from app.pipelines.govinfo_presidential import SOURCE_NAME, STAGING_PATH
from app.schemas.executive import GovInfoPackageRaw, GovInfoSnapshot

logger = logging.getLogger(__name__)
_CHUNK = 2000


def package_values(package: GovInfoPackageRaw, collection: str) -> dict[str, Any]:
    modified = aware_datetime(package.lastModified)
    if modified is None:
        raise ValueError(f"govinfo package {package.packageId} has an unreadable lastModified")
    return {
        "package_id": package.packageId,
        "collection": collection,
        "title": package.title,
        "doc_class": package.docClass,
        "date_issued": normalize_date(package.dateIssued),
        "last_modified": modified,
    }


async def load_govinfo_presidential(path: Path = STAGING_PATH) -> int:
    try:
        snapshot = GovInfoSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("govinfo staging is invalid") from exc
    rows = [package_values(package, snapshot.collection) for package in snapshot.packages]

    async with async_session_factory() as session:
        async with session.begin():
            for start in range(0, len(rows), _CHUNK):
                stmt = pg_insert(GovInfoPackage).values(rows[start : start + _CHUNK])
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["package_id"],
                        set_={key: stmt.excluded[key] for key in rows[0] if key != "package_id"},
                    )
                )
            await save_source_state(session, SOURCE_NAME, checkpoint=snapshot.fetched_at)
    logger.info("govinfo %s: loaded %d packages", snapshot.collection, len(rows))
    return len(rows)
