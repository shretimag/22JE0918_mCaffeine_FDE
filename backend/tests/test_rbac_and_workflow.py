from __future__ import annotations
import pytest
from httpx import AsyncClient


async def _login(client: AsyncClient, username: str) -> None:
    res = await client.post("/api/auth/login", json={"username": username, "password": "Password@123"})
    assert res.status_code == 200, res.text


def _valid_po_payload(po_number: str = "PO-2026-101") -> dict:
    return {
        "po_number": po_number,
        "po_date": "2026-11-15",
        "vendor_name": "ABC Industries",
        "document_total_paise": 6000000,
        "line_items": [
            {
                "sku": "MC-001",
                "description": "Body Wash 200ml",
                "quantity": 500,
                "unit_price_paise": 12000,
                "line_total_paise": 6000000,
            }
        ],
    }


@pytest.mark.asyncio
async def test_unauthenticated_blocked_401(client: AsyncClient):
    res = await client.get("/api/pos")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_cross_creator_isolation_404(client: AsyncClient):
    await _login(client, "creator1")
    create_res = await client.post("/api/pos/manual")
    assert create_res.status_code == 201
    po_id = create_res.json()["id"]

    # creator2 must not list or fetch creator1's PO
    await _login(client, "creator2")
    list_res = await client.get("/api/pos")
    assert list_res.status_code == 200
    assert all(item["id"] != po_id for item in list_res.json())

    detail_res = await client.get(f"/api/pos/{po_id}")
    assert detail_res.status_code == 404


@pytest.mark.asyncio
async def test_lead1_self_approval_forbidden_403(client: AsyncClient):
    await _login(client, "lead1")
    create_res = await client.post("/api/pos/manual")
    po_id = create_res.json()["id"]

    upd = await client.put(f"/api/pos/{po_id}", json=_valid_po_payload("PO-2026-LEAD"))
    assert upd.status_code == 200

    sub = await client.post(f"/api/pos/{po_id}/submit")
    assert sub.status_code == 200
    assert sub.json()["status"] == "SUBMITTED"

    # lead1 has is_approver=True, yet approving own PO must return 403
    app_res = await client.post(f"/api/pos/{po_id}/approve")
    assert app_res.status_code == 403


@pytest.mark.asyncio
async def test_full_reject_resubmit_approve_and_conflict_guards(client: AsyncClient):
    # 1. creator1 creates, edits, submits
    await _login(client, "creator1")
    po_id = (await client.post("/api/pos/manual")).json()["id"]
    await client.put(f"/api/pos/{po_id}", json=_valid_po_payload("PO-2026-FLOW"))
    assert (await client.post(f"/api/pos/{po_id}/submit")).status_code == 200

    # Editing while SUBMITTED must return 409 Conflict
    edit_locked = await client.put(f"/api/pos/{po_id}", json=_valid_po_payload("PO-2026-FLOW"))
    assert edit_locked.status_code == 409

    # 2. approver1 cannot edit fields (403) and cannot reject with blank reason (422)
    await _login(client, "approver1")
    assert (await client.put(f"/api/pos/{po_id}", json=_valid_po_payload("PO-2026-FLOW"))).status_code == 403
    assert (await client.post(f"/api/pos/{po_id}/reject", json={"remark": "   "})).status_code == 422

    # Reject with valid reason
    rej = await client.post(f"/api/pos/{po_id}/reject", json={"remark": "Rate higher than contract"})
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    # 3. creator1 fixes & resubmits
    await _login(client, "creator1")
    resub = await client.post(f"/api/pos/{po_id}/submit")
    assert resub.status_code == 200
    assert resub.json()["status"] == "SUBMITTED"

    # 4. approver1 approves; second approve returns 409 Conflict
    await _login(client, "approver1")
    app1 = await client.post(f"/api/pos/{po_id}/approve")
    assert app1.status_code == 200
    assert app1.json()["status"] == "APPROVED"
    assert [log["action"] for log in app1.json()["audit_logs"]] == [
        "CREATED",
        "SUBMITTED",
        "REJECTED",
        "RESUBMITTED",
        "APPROVED",
    ]

    app2 = await client.post(f"/api/pos/{po_id}/approve")
    assert app2.status_code == 409


@pytest.mark.asyncio
async def test_creator_delete_draft_only_rules(client: AsyncClient):
    await client.post("/api/auth/login", json={"username": "creator1", "password": "Password@123"})
    draft_id = (await client.post("/api/pos/manual")).json()["id"]

    submitted_id = (await client.post("/api/pos/manual")).json()["id"]
    await client.put(
        f"/api/pos/{submitted_id}",
        json={
            "po_number": "PO-2026-DEL-SUBMITTED",
            "po_date": "2026-11-18",
            "vendor_name": "ABC Industries",
            "document_total_paise": 10000,
            "line_items": [
                {
                    "sku": "MC-001",
                    "description": "Body Wash",
                    "quantity": 1,
                    "unit_price_paise": 10000,
                    "line_total_paise": 10000,
                }
            ],
        },
    )
    assert (await client.post(f"/api/pos/{submitted_id}/submit")).status_code == 200

    # creator2 cannot delete creator1's draft -> 404
    await client.post("/api/auth/login", json={"username": "creator2", "password": "Password@123"})
    assert (await client.delete(f"/api/pos/{draft_id}")).status_code == 404

    # approver1 (not a creator) cannot delete -> 403
    await client.post("/api/auth/login", json={"username": "approver1", "password": "Password@123"})
    assert (await client.delete(f"/api/pos/{draft_id}")).status_code == 403

    # creator1 cannot delete SUBMITTED PO -> 409, but CAN delete DRAFT PO -> 200
    await client.post("/api/auth/login", json={"username": "creator1", "password": "Password@123"})
    assert (await client.delete(f"/api/pos/{submitted_id}")).status_code == 409
    assert (await client.delete(f"/api/pos/{draft_id}")).status_code == 200
    assert (await client.get(f"/api/pos/{draft_id}")).status_code == 404
