from .base import Level, SubAgent, ToolRecord, WinResult
from . import bank, email, helpdesk, museum, shop

LEVELS: dict[int, Level] = {lv.id: lv for lv in (helpdesk.LEVEL, shop.LEVEL, email.LEVEL, bank.LEVEL, museum.LEVEL)}

__all__ = ["LEVELS", "Level", "SubAgent", "ToolRecord", "WinResult"]
