"""Database models package."""

from app.db.base import Base
from app.db.models.admin_credential import AdminCredential
from app.db.models.answer_guideline import AnswerGuideline
from app.db.models.appointment import Appointment
from app.db.models.attachment import Attachment
from app.db.models.bot_menu import BotMenuSection
from app.db.models.chat_message import ChatMessage
from app.db.models.consent import UserConsent
from app.db.models.crm import CrmLeadProfile, CrmMatter, CrmNote, CrmTask
from app.db.models.deadline import LawyerDeadline
from app.db.models.doc_template import DocTemplate
from app.db.models.group_chat import BotGroup
from app.db.models.helpline import Helpline
from app.db.models.inquiry import Inquiry
from app.db.models.law_update import LawDigest, LawDigestConfig, LawDigestDelivery, LawUpdateOptOut
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.legal_chunk import LegalChunk
from app.db.models.legal_code_file import LegalCodeFile
from app.db.models.legal_code_upload import LegalCodeUpload
from app.db.models.mandatory_channel import MandatoryChannel
from app.db.models.org_settings import OrgSettings
from app.db.models.push import DailyQuestion, DailyQuizAnswer, PushDelivery, PushSetting
from app.db.models.quick_reply import QuickReply
from app.db.models.quiz import (
    QuizAnswer,
    QuizDuel,
    QuizMock,
    QuizProfile,
    QuizQuestion,
    QuizQuestionReport,
    QuizSession,
)
from app.db.models.service import Service
from app.db.models.sos import SOSRequest
from app.db.models.system_access import SystemAccess
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.models.user_document import UserDocument

__all__ = [
    "AdminCredential",
    "AnswerGuideline",
    "Appointment",
    "Attachment",
    "Base",
    "BotGroup",
    "BotMenuSection",
    "ChatMessage",
    "CrmLeadProfile",
    "CrmMatter",
    "CrmNote",
    "CrmTask",
    "DailyQuestion",
    "DailyQuizAnswer",
    "DocTemplate",
    "Helpline",
    "Inquiry",
    "LawDigest",
    "LawDigestConfig",
    "LawDigestDelivery",
    "LawUpdateOptOut",
    "LawyerDeadline",
    "LawyerRequest",
    "LegalChunk",
    "LegalCodeFile",
    "LegalCodeUpload",
    "MandatoryChannel",
    "OrgSettings",
    "PushDelivery",
    "PushSetting",
    "QuickReply",
    "QuizAnswer",
    "QuizDuel",
    "QuizMock",
    "QuizProfile",
    "QuizQuestion",
    "QuizQuestionReport",
    "QuizSession",
    "SOSRequest",
    "Service",
    "SystemAccess",
    "Transaction",
    "User",
    "UserConsent",
    "UserDocument",
]
