"""R86: import a menu from a file.

* GET  /restaurants/{id}/menu/import/template?format=csv|xlsx   the template (header and example rows).
* POST /restaurants/{id}/menu/import/preview                    what the file would do, with each row's errors.
* POST /restaurants/{id}/menu/import                            do it (422 if any row has an error).

The template is public: it is the same fixed file for everyone (nothing of the restaurant is read), so the Kitchen
app can open it in the browser, which saves it. Preview and import: the restaurant's owner, or an admin with
partners.edit for its city.
"""
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.catalog.api.dependencies import CurrentUser, get_current_user
from core_api.modules.catalog.models.restaurant import Restaurant
from core_api.modules.catalog.service import access
from core_api.modules.catalog.service import menu_import as imp
from shared.db import get_db

router = APIRouter(prefix="/restaurants", tags=["Menu import"])
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
User = Annotated[CurrentUser, Depends(get_current_user)]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/{restaurant_id}/menu/import/template", response_class=Response)
async def template(restaurant_id: uuid.UUID, format: Literal["csv", "xlsx"] = Query(default="xlsx")) -> Response:  # noqa: A002
    body, media = (imp.template_csv(), "text/csv; charset=utf-8") if format == "csv" else (imp.template_xlsx(), XLSX)
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="menu-template.{format}"'})


def _refused(e: imp.FileError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": e.code, "message": str(e)})


async def _plan(db: AsyncSession, r: Restaurant, file: UploadFile) -> imp.Plan:
    try:
        return await imp.plan(db, r, imp.read(await file.read(imp.MAX_BYTES + 1)))
    except imp.FileError as e:
        raise _refused(e)


@router.post("/{restaurant_id}/menu/import/preview")
async def preview(restaurant_id: uuid.UUID, user: User, db: DB, file: Annotated[UploadFile, File()]) -> dict:
    """Reads the file and says what it would do. Writes nothing."""
    r = await access.manage(db, user, restaurant_id)
    return (await _plan(db, r, file)).out()


@router.post("/{restaurant_id}/menu/import")
async def import_menu(restaurant_id: uuid.UUID, user: User, db: DB, file: Annotated[UploadFile, File()]) -> dict:
    """All of the file or nothing. Dishes are matched by name, so the same file again changes nothing."""
    r = await access.manage(db, user, restaurant_id)
    # one import at a time per restaurant (a double tap must not create every dish twice)
    await db.execute(select(Restaurant.id).where(Restaurant.id == r.id).with_for_update())
    p = await _plan(db, r, file)
    if p.errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={
            "code": "IMPORT_ERRORS", "message": f"{p.errors} row(s) have errors: fix them and try again", **p.out()})
    return await imp.apply(db, r, user, p)
