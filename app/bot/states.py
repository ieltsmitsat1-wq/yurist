"""FSM states for multi-step bot sections."""

from aiogram.fsm.state import State, StatesGroup


class DocumentDraftStates(StatesGroup):
    waiting_request = State()
    waiting_answers = State()


class AnswerReviewStates(StatesGroup):
    waiting_fix = State()


class CalculatorStates(StatesGroup):
    waiting_aliment_income = State()
    waiting_penalty_debt = State()
    waiting_penalty_days = State()
    waiting_claim_date = State()


class CaseRoadmapStates(StatesGroup):
    waiting_problem = State()


class FineStates(StatesGroup):
    waiting_input = State()


class LawyerRequestStates(StatesGroup):
    waiting_region = State()
    waiting_format = State()
    waiting_summary = State()
    waiting_contact_time = State()


class LawyerToolStates(StatesGroup):
    collecting = State()


class AnswerTuningStates(StatesGroup):
    """/sozlash: lawyer tests answers and teaches the bot."""

    waiting_question = State()
    reviewing = State()
    waiting_instruction = State()


class QuizStates(StatesGroup):
    waiting_nickname = State()
