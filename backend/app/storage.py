from __future__ import annotations
import logging
import uuid
import httpx
from app.config import settings

logger = logging.getLogger("mcaffeine_po.storage")


async def upload_pdf_to_storage(file_bytes: bytes, original_filename: str) -> str:
    """Uploads PDF bytes to Supabase private bucket and returns the object storage key."""
    safe_ext = ".pdf"
    object_key = f"pos/{uuid.uuid4().hex}{safe_ext}"

    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        logger.warning("Supabase credentials not configured; returning virtual storage path.")
        return f"local-mock/{object_key}"

    upload_url = f"{settings.SUPABASE_URL}/storage/v1/object/{settings.SUPABASE_BUCKET}/{object_key}"
    headers = {
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": "application/pdf",
        "x-upsert": "true",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(upload_url, content=file_bytes, headers=headers)
        if resp.status_code not in (200, 201):
            logger.error("Supabase upload failed (%s): %s", resp.status_code, resp.text)
            raise RuntimeError("Failed to store PDF document in object storage.")

    return object_key


async def generate_signed_pdf_url(storage_path: str, expires_in: int = 300) -> str:
    """Generates a time-limited signed URL (default 5 minutes) for a private bucket object."""
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        return f"https://example.invalid/mock-signed/{storage_path}?expires={expires_in}"

    sign_url = f"{settings.SUPABASE_URL}/storage/v1/object/sign/{settings.SUPABASE_BUCKET}/{storage_path}"
    headers = {
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(sign_url, json={"expiresIn": expires_in}, headers=headers)
        if resp.status_code != 200:
            logger.error("Supabase sign URL failed (%s): %s", resp.status_code, resp.text)
            raise RuntimeError("Failed to generate signed URL for PDF document.")

        data = resp.json()
        signed_path = data.get("signedURL") or data.get("signedUrl") or ""
        if signed_path.startswith("http"):
            return signed_path
        if not signed_path.startswith("/"):
            signed_path = f"/{signed_path}"
        if not signed_path.startswith("/storage/v1"):
            signed_path = f"/storage/v1{signed_path}"
        return f"{settings.SUPABASE_URL}{signed_path}"
