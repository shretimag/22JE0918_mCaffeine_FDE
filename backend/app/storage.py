from __future__ import annotations
import logging
import re
import uuid
import httpx
from fastapi import HTTPException
from app.config import settings

logger = logging.getLogger("mcaffeine_po.storage")


def _canonical_supabase_url() -> str:
    raw = settings.SUPABASE_URL.strip().rstrip("/")
    if not raw:
        return ""
    match = re.search(r"https?://([a-z0-9-]+)(?:\.storage)?\.supabase\.co", raw, re.IGNORECASE)
    if match:
        return f"https://{match.group(1)}.supabase.co"
    return raw


async def upload_pdf_to_storage(file_bytes: bytes, original_filename: str) -> str:
    object_key = f"pos/{uuid.uuid4().hex}.pdf"
    base_url = _canonical_supabase_url()
    service_key = settings.SUPABASE_SERVICE_ROLE_KEY.strip()
    bucket = settings.SUPABASE_BUCKET.strip()

    if not base_url or not service_key:
        logger.warning("Supabase credentials not configured; returning virtual storage path.")
        return f"local-mock/{object_key}"

    upload_url = f"{base_url}/storage/v1/object/{bucket}/{object_key}"
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
        "Content-Type": "application/pdf",
        "x-upsert": "true",
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(upload_url, content=file_bytes, headers=headers)
        if resp.status_code not in (200, 201):
            logger.error("Supabase upload failed (%s) at %s: %s", resp.status_code, upload_url, resp.text)
            raise HTTPException(
                status_code=502,
                detail=f"Supabase upload failed ({resp.status_code}) at {upload_url}: {resp.text[:180]}",
            )

    return object_key


async def generate_signed_pdf_url(storage_path: str, expires_in: int = 300) -> str:
    base_url = _canonical_supabase_url()
    service_key = settings.SUPABASE_SERVICE_ROLE_KEY.strip()
    bucket = settings.SUPABASE_BUCKET.strip()

    if not base_url or not service_key:
        return f"https://example.invalid/mock-signed/{storage_path}?expires={expires_in}"

    sign_url = f"{base_url}/storage/v1/object/sign/{bucket}/{storage_path}"
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(sign_url, json={"expiresIn": expires_in}, headers=headers)
        if resp.status_code != 200:
            logger.error("Supabase sign URL failed (%s): %s", resp.status_code, resp.text)
            raise HTTPException(
                status_code=502,
                detail=f"Supabase signed URL failed ({resp.status_code}): {resp.text[:180]}",
            )

        data = resp.json()
        signed_path = data.get("signedURL") or data.get("signedUrl") or ""
        if signed_path.startswith("http"):
            return signed_path
        if not signed_path.startswith("/"):
            signed_path = f"/{signed_path}"
        if not signed_path.startswith("/storage/v1"):
            signed_path = f"/storage/v1{signed_path}"
        return f"{base_url}{signed_path}"


async def delete_pdf_from_storage(storage_path: str) -> None:
    if not storage_path or storage_path.startswith("local-mock/"):
        return
    base_url = _canonical_supabase_url()
    service_key = settings.SUPABASE_SERVICE_ROLE_KEY.strip()
    bucket = settings.SUPABASE_BUCKET.strip()
    if not base_url or not service_key:
        return

    delete_url = f"{base_url}/storage/v1/object/{bucket}/{storage_path}"
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.delete(delete_url, headers=headers)
    except Exception as exc:
        logger.warning("Best-effort storage delete failed for %s: %s", storage_path, str(exc))
