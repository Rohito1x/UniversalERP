"""Product, service, variant, category, brand, unit & import/export routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.auth.schemas import MessageResponse
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.inventory.schemas import (
    BrandCreate,
    BrandOut,
    BulkImportResult,
    CategoryCreate,
    CategoryOut,
    PaginatedResponse,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    ProductVariantCreate,
    ProductVariantOut,
    UnitCreate,
    UnitOut,
)
from app.inventory.service import (
    add_product_variant,
    archive_product,
    create_brand,
    create_category,
    create_product,
    create_unit,
    export_products_csv,
    export_products_xlsx,
    get_product,
    import_products_file,
    list_brands,
    list_categories,
    list_products,
    list_units,
    update_product,
    upload_product_image,
)

router = APIRouter(prefix="/products", tags=["Products & Catalog"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="products",
        permission=perm,
    )
    return tid


@router.get("/units", response_model=list[UnitOut])
def get_units(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UnitOut]:
    tid = _auth(db, auth, "products:read")
    return [UnitOut.model_validate(u) for u in list_units(db, tid)]


@router.post("/units", response_model=UnitOut, status_code=status.HTTP_201_CREATED)
def post_unit(
    payload: UnitCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> UnitOut:
    tid = _auth(db, auth, "products:write")
    return UnitOut.model_validate(create_unit(db, tenant_id=tid, payload=payload))


@router.get("/categories", response_model=list[CategoryOut])
def get_categories(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CategoryOut]:
    tid = _auth(db, auth, "products:read")
    return [CategoryOut.model_validate(c) for c in list_categories(db, tid)]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def post_category(
    payload: CategoryCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryOut:
    tid = _auth(db, auth, "products:write")
    return CategoryOut.model_validate(create_category(db, tenant_id=tid, payload=payload))


@router.get("/brands", response_model=list[BrandOut])
def get_brands(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BrandOut]:
    tid = _auth(db, auth, "products:read")
    return [BrandOut.model_validate(b) for b in list_brands(db, tid)]


@router.post("/brands", response_model=BrandOut, status_code=status.HTTP_201_CREATED)
def post_brand(
    payload: BrandCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BrandOut:
    tid = _auth(db, auth, "products:write")
    return BrandOut.model_validate(create_brand(db, tenant_id=tid, payload=payload))


@router.get("/export/csv")
def export_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "products:read")
    data = export_products_csv(db, tid)
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="products.csv"'},
    )


@router.get("/export/xlsx")
def export_xlsx(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "products:read")
    data = export_products_xlsx(db, tid)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="products.xlsx"'},
    )


@router.post("/import", response_model=BulkImportResult)
async def import_products(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> BulkImportResult:
    tid = _auth(db, auth, "products:write")
    raw = await file.read(5 * 1024 * 1024)
    return import_products_file(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        filename=file.filename or "products.csv",
        raw_bytes=raw,
    )


@router.get("", response_model=PaginatedResponse)
def list_all_products(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=120),
    product_type: str | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "products:read")
    items, total = list_products(
        db,
        tenant_id=tid,
        search=search,
        product_type=product_type,
        category_id=category_id,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def post_product(
    payload: ProductCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProductOut:
    tid = _auth(db, auth, "products:write")
    return create_product(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@router.get("/{product_id}", response_model=ProductOut)
def get_single_product(
    product_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProductOut:
    tid = _auth(db, auth, "products:read")
    return get_product(db, tenant_id=tid, product_id=product_id)


@router.put("/{product_id}", response_model=ProductOut)
def put_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProductOut:
    tid = _auth(db, auth, "products:write")
    return update_product(
        db, tenant_id=tid, actor_user_id=auth.user.id, product_id=product_id, payload=payload
    )


@router.delete("/{product_id}", response_model=MessageResponse)
def delete_product(
    product_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    tid = _auth(db, auth, "products:write")
    archive_product(db, tenant_id=tid, actor_user_id=auth.user.id, product_id=product_id)
    return MessageResponse(message="Product archived.")


@router.post(
    "/{product_id}/variants",
    response_model=ProductVariantOut,
    status_code=status.HTTP_201_CREATED,
)
def post_variant(
    product_id: uuid.UUID,
    payload: ProductVariantCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProductVariantOut:
    tid = _auth(db, auth, "products:write")
    return add_product_variant(db, tenant_id=tid, product_id=product_id, payload=payload)


@router.post("/{product_id}/image", status_code=status.HTTP_201_CREATED)
async def post_product_image(
    product_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> dict[str, str]:
    tid = _auth(db, auth, "products:write")
    raw = await file.read(5 * 1024 * 1024)
    img = upload_product_image(
        db,
        tenant_id=tid,
        product_id=product_id,
        raw_bytes=raw,
        raw_filename=file.filename,
    )
    return {"id": str(img.id), "mime_type": img.mime_type}
