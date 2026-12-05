"""Shared reporting calendar and scope for confirmed management records."""

from datetime import date, datetime, timedelta

from sqlalchemy import Select, select

from . import classification_reporting
from .models import Area, Hazard, Status
from .settings import get_settings


def offset() -> timedelta:
    return timedelta(hours=get_settings().site_utc_offset_h)


def site_date(utc: datetime) -> date:
    return (utc + offset()).date()


def received_at(hazard: Hazard) -> datetime:
    """UTC confirmation time, with creation time for confirmed legacy rows missing that timestamp."""
    return hazard.confirmed_at or hazard.created_at


def confirmed_query(area: str, category: str, level: str) -> Select[tuple[Hazard]]:
    query = select(Hazard).where(Hazard.status != Status.DRAFT)
    if area:
        query = query.join(Hazard.area).where(Area.code == area)
    if category:
        query = query.where(classification_reporting.category_filter(category))
    if level:
        query = query.where(Hazard.risk_level == level)
    return query
