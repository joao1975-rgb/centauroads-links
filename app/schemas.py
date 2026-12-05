"""
Schemas Pydantic — validación de datos de entrada/salida
"""

from pydantic import BaseModel, HttpUrl, field_validator
from typing import Optional
from datetime import datetime


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------

class LinkCreate(BaseModel):
    slug: str
    target_url: HttpUrl
    name: str
    description: Optional[str] = ""
    category: Optional[str] = "general"


class LinkUpdate(BaseModel):
    target_url: Optional[HttpUrl] = None
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None
    calcula_click_id: Optional[bool] = None
    calcula_fingerprint: Optional[bool] = None


class LinkOut(BaseModel):
    id: int
    slug: str
    target_url: str
    name: str
    description: str
    category: str
    is_active: bool
    click_count: int
    created_at: datetime
    last_clicked_at: Optional[datetime] = None
    calcula_click_id: bool = False
    calcula_fingerprint: bool = False

    @field_validator("calcula_click_id", "calcula_fingerprint", mode="before")
    @classmethod
    def _nulo_es_apagado(cls, v):
        return bool(v)

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Clicks / Stats
# ---------------------------------------------------------------------------

class ClickOut(BaseModel):
    id: int
    ip: str
    user_agent: str
    referer: str
    clicked_at: datetime
    # Solo los clics por /c/<slug> (enlace con click_id). Nulos en el resto.
    click_id: Optional[str] = None
    fingerprint: Optional[str] = None

    class Config:
        from_attributes = True


class DeliveryCreate(BaseModel):
    channel: str = "whatsapp" # 'whatsapp', 'instagram', 'email', 'tiktok'

class LinkStats(BaseModel):
    link: LinkOut
    total_clicks: int
    unique_clicks: int
    deliveries_count: int
    ctr: float
    recent_clicks: list[ClickOut]
