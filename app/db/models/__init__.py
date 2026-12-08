"""Database models package."""

from app.db.base import Base
from app.db.models.answer_guideline import AnswerGuideline
from app.db.models.appointment import Appointment
from app.db.models.attachment import Attachment
from app.db.models.chat_message import ChatMessage
from app.db.models.crm import CrmLeadProfile, CrmMatter, CrmNote, CrmTask
from app.db.models.deadline import LawyerDeadline
from app.db.models.finance import FinanceEntry, FinanceWallet, FinanceWalletMember
from app.db.models.group_chat import BotGroup, BotGroupLink
from app.db.models.helpline import Helpline
from app.db.models.hr import HrAttendance, HrCompany, HrEmployee, HrTask
from app.db.models.inquiry import Inquiry
from app.db.models.investor import InvCard, InvInterest
from app.db.models.jobs import JobComplaint, JobContactRequest, JobPost
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.legal_chunk import LegalChunk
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
from app.db.models.tax import TaxProfile, TaxQuestion
from app.db.models.teacher import (
    TeacherAttendance,
    TeacherCourseRequest,
    TeacherFeeRecord,
    TeacherGroup,
    TeacherGroupMember,
    TeacherHomework,
    TeacherProfile,
)
from app.db.models.transaction import Transaction
from app.db.models.university import UniAttendance, UniGroup, UniLesson, UniStudent, University
from app.db.models.user import User
from app.db.models.user_document import UserDocument

__all__ = [
    "AnswerGuideline",
    "Appointment",
    "Attachment",
    "Base",
    "BotGroup",
    "BotGroupLink",
    "ChatMessage",
    "CrmLeadProfile",
    "CrmMatter",
    "CrmNote",
    "CrmTask",
    "DailyQuestion",
    "DailyQuizAnswer",
    "FinanceEntry",
    "FinanceWallet",
    "FinanceWalletMember",
    "Helpline",
    "HrAttendance",
    "HrCompany",
    "HrEmployee",
    "HrTask",
    "Inquiry",
    "InvCard",
    "InvInterest",
    "JobComplaint",
    "JobContactRequest",
    "JobPost",
    "LawyerDeadline",
    "LawyerRequest",
    "LegalChunk",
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
    "TaxProfile",
    "TaxQuestion",
    "TeacherAttendance",
    "TeacherCourseRequest",
    "TeacherFeeRecord",
    "TeacherGroup",
    "TeacherGroupMember",
    "TeacherHomework",
    "TeacherProfile",
    "Transaction",
    "UniAttendance",
    "UniGroup",
    "UniLesson",
    "UniStudent",
    "University",
    "User",
    "UserDocument",
]
