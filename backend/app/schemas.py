from __future__ import annotations
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: uuid.UUID
    username: str
    is_creator: bool
    is_approver: bool

    model_config = {"from_attributes": True}


class LineItemIn(BaseModel):
    sku: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    quantity: Decimal
    unit_price_paise: int
    line_total_paise: int


class LineItemOut(BaseModel):
    id: uuid.UUID
    line_order: int
    sku: Optional[str]
    description: Optional[str]
    quantity: Decimal
    unit_price_paise: int
    line_total_paise: int

    model_config = {"from_attributes": True}


class POUpdateRequest(BaseModel):
    po_number: str = Field(default="", max_length=64)
    po_date: Optional[date] = None
    vendor_name: Optional[str] = Field(default=None, max_length=255)
    document_total_paise: Optional[int] = None
    line_items: List[LineItemIn] = Field(default_factory=list)

    @field_validator("po_number", mode="before")
    @classmethod
    def clean_po_number(cls, v: Optional[str]) -> str:
        if isinstance(v, str):
            return v.strip()
        return ""


class RejectRequest(BaseModel):
    remark: str = Field(..., min_length=1, max_length=1000)

    @field_validator("remark")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Rejection reason must not be empty.")
        return cleaned


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str


class ValidationReport(BaseModel):
    is_valid: bool
    errors: List[ValidationIssue] = Field(default_factory=list)
    line_items_status: str  # "checked" | "not_checked"
    calculated_total_paise: int
    totals_match: bool


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID
    actor_username: str
    action: str
    remark: Optional[str]
    created_at: datetime


class POSummaryOut(BaseModel):
    id: uuid.UUID
    po_number: str
    po_date: Optional[date]
    vendor_name: Optional[str]
    document_total_paise: Optional[int]
    calculated_total_paise: int
    status: str
    extraction_method: str
    created_by: uuid.UUID
    creator_username: str
    created_at: datetime
    updated_at: datetime


class PODetailOut(POSummaryOut):
    has_pdf: bool
    extraction_warning: Optional[str] = None
    line_items: List[LineItemOut]
    audit_logs: List[AuditLogOut]
    validation: ValidationReport
