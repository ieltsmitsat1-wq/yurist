"""Database models package."""

from app.db.base import Base
from app.db.models.appointment import Appointment
from app.db.models.attachment import Attachment
from app.db.models.chat_message import ChatMessage
from app.db.models.crm import CrmLeadProfile, CrmMatter, CrmNote, CrmTask
from app.db.models.helpline import Helpline
from app.db.models.inquiry import Inquiry
from app.db.models.legal_chunk import LegalChunk
from app.db.models.mandatory_channel import MandatoryChannel
from app.db.models.org_settings import OrgSettings
from app.db.models.quick_reply import QuickReply
from app.db.models.service import Service
from app.db.models.sos import SOSRequest
from app.db.models.system_access import SystemAccess
from app.db.models.transaction import Transaction
from app.db.models.user import User

__all__ = [
    "Appointment",
    "Attachment",
    "Base",
    "ChatMessage",
    "CrmLeadProfile",
    "CrmMatter",
    "CrmNote",
    "CrmTask",
    "Helpline",
    "Inquiry",
    "LegalChunk",
    "MandatoryChannel",
    "OrgSettings",
    "QuickReply",
    "SOSRequest",
    "Service",
    "SystemAccess",
    "Transaction",
    "User",
]
