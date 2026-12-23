"""Payment and legal services ledger service (Safe abstraction adhering to Off-limits rule)."""

import logging
import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.service import Service
from app.db.models.transaction import Transaction
from app.db.models.user import User

logger = logging.getLogger(__name__)

# A description that holds this placeholder is the whole service card: the bot shows the
# title and that text, with the placeholder replaced by the service's price, and adds nothing.
PRICE_PLACEHOLDER = "{narx}"

CONSULTATION_TITLE_UZ = "⚖ SHAXSIY HUQUQIY KONSULTATSIYA"
CONSULTATION_TITLE_RU = "⚖ ИНДИВИДУАЛЬНАЯ ЮРИДИЧЕСКАЯ КОНСУЛЬТАЦИЯ"
CONSULTATION_PRICE = "110 000 so‘m"
CONSULTATION_CARD_UZ = (
    "Huquqiy muammongiz bo‘yicha to‘g‘ri yechim topishga yordam beramiz!\n\n"
    "Siz uchun 21 kunlik individual huquqiy konsultatsiya. "
    "Barcha maslahatlar onlayn, telefon orqali amalga oshiriladi.\n\n"
    "Konsultatsiya doirasida:\n"
    "• Huquqiy tahlil: Vaziyatingiz va mavjud hujjatlaringiz o‘rganiladi.\n"
    "• Qonuniy yechim: Muammoni hal qilishning maqbul yo‘llari tushuntiriladi.\n"
    "• Huquqiy xavflar: Ehtimoliy xatolar va ularning oqibatlari haqida ma’lumot beriladi.\n"
    "• Amaliy tavsiyalar: Keyingi harakatlaringiz bo‘yicha aniq yo‘l-yo‘riq beriladi.\n\n"
    "📌 Konsultatsiya shartlari:\n"
    "• Amal qilish muddati — 21 kun.\n"
    "• Kuniga 1 marotaba murojaat qilish imkoniyati.\n"
    "• Har bir konsultatsiya — 45 daqiqagacha.\n"
    "• To‘lov tasdiqlangach, 24 soat ichida konsultatsiya boshlanadi.\n\n"
    "💰 Xizmat narxi: {narx}\n\n"
    "🔒 Maxfiylik: Murojaatingiz va taqdim etgan ma’lumotlaringiz maxfiy saqlanadi.\n\n"
    "Huquqiy masalada taxminlarga emas, qonuniy asoslangan maslahatga tayaning. "
    "Vaziyatingizni birgalikda ko‘rib chiqib, eng maqbul yechimni aniqlashga yordam beramiz.\n\n"
    "👇 Konsultatsiyadan foydalanish uchun quyidagi to‘lov yoki bog‘lanish usulini tanlang."
)
CONSULTATION_CARD_RU = (
    "Поможем найти правильное решение вашей правовой проблемы!\n\n"
    "Индивидуальная правовая консультация на 21 день. "
    "Все консультации проходят онлайн, по телефону.\n\n"
    "В рамках консультации:\n"
    "• Правовой анализ: изучаем вашу ситуацию и имеющиеся документы.\n"
    "• Законное решение: объясняем оптимальные способы решения проблемы.\n"
    "• Правовые риски: рассказываем о возможных ошибках и их последствиях.\n"
    "• Практические рекомендации: даём чёткие указания по дальнейшим действиям.\n\n"
    "📌 Условия консультации:\n"
    "• Срок действия — 21 день.\n"
    "• Одно обращение в день.\n"
    "• Каждая консультация — до 45 минут.\n"
    "• Консультация начинается в течение 24 часов после подтверждения оплаты.\n\n"
    "💰 Стоимость услуги: {narx}\n\n"
    "🔒 Конфиденциальность: ваше обращение и предоставленные данные хранятся в тайне.\n\n"
    "В правовых вопросах опирайтесь не на догадки, а на обоснованную законом консультацию. "
    "Вместе разберём вашу ситуацию и поможем найти лучшее решение.\n\n"
    "👇 Чтобы воспользоваться консультацией, выберите способ оплаты или связи ниже."
)

# The consultation card as first seeded. A row still holding exactly this text and price was
# never edited in the admin panel, so it is safe to bring up to the card above.
_OLD_CONSULTATION_TITLE_UZ = "📞 Shaxsiy advokat konsultatsiyasi"
_OLD_CONSULTATION_PRICE = "150 000 so'm"
_OLD_CONSULTATION_DESC_UZ = (
    "Advokat bilan 45 daqiqalik yakkama-yakka muloqot (onlayn yoki ofisda).\n"
    "• Vaziyatingiz va mavjud hujjatlarning chuqur huquqiy tahlili;\n"
    "• Huquqiy xavf-xatarlarni oldindan aniqlash;\n"
    "• Muammoni hal qilishning eng samarali va qonuniy yo'llari xaritasi."
)

DEFAULT_LEGAL_SERVICES: list[dict[str, Any]] = [
    {
        "title_uz": CONSULTATION_TITLE_UZ,
        "title_ru": CONSULTATION_TITLE_RU,
        "description_uz": CONSULTATION_CARD_UZ,
        "description_ru": CONSULTATION_CARD_RU,
        "price": CONSULTATION_PRICE,
        "service_type": "consultation",
    },
    {
        "title_uz": "📑 Shartnoma auditi va huquqiy ekspertiza",
        "title_ru": "📑 Экспертиза и полный аудит договора",
        "description_uz": (
            "Oldi-sotdi, ijara, qarz, mehnat yoki tijorat shartnomalarining chuqur ekspertizasi.\n"
            "• Yashirin xavfli bandlar va noqulay majburiyatlarni aniqlash;\n"
            "• O'zbekiston qonunchiligiga zid joylarni to'g'rilash;\n"
            "• Mijoz foydasiga tuzilgan tahrir va advokat xulosasi."
        ),
        "description_ru": (
            "Глубокая юридическая экспертиза любых договоров (купли-продажи, займа, аренды, услуг).\n"
            "• Выявление скрытых ловушек, штрафов и невыгодных условий;\n"
            "• Проверка на соответствие законодательству Республики Узбекистан;\n"
            "• Внесение правок в ваших интересах и заключение адвоката."
        ),
        "price": "300 000 so'm",
        "service_type": "audit",
    },
    {
        "title_uz": "📝 Da'vo arizasi va talabnoma tuzish",
        "title_ru": "📝 Составление иска и претензии",
        "description_uz": (
            "Sudgacha hal etish talabnomasi yoki sudga rasmiy da'vo arizasi tayyorlash.\n"
            "• Qarzni undirish, yetkazilgan zararni qoplash, mulk nizolari;\n"
            "• Qonun moddalari va Oliy Sud amaliyoti bilan asoslangan hujjat;\n"
            "• Davlat boji hisob-kitobi va sudga topshirish bo'yicha ko'rsatma."
        ),
        "description_ru": (
            "Составление досудебной претензии или официального искового заявления в суд.\n"
            "• Взыскание долгов, возмещение ущерба, имущественные и трудовые споры;\n"
            "• Нормативное обоснование статьями кодексов и практикой ВС РУз;\n"
            "• Расчет госпошлины и инструкция по подаче в суд."
        ),
        "price": "500 000 so'm",
        "service_type": "claim",
    },
    {
        "title_uz": "⚖️ Sudda advokat himoyasi va vakilligi",
        "title_ru": "⚖️ Представительство и защита в суде",
        "description_uz": (
            "Fuqarolik, iqtisodiy va ma'muriy sudlarda ishingizni to'liq olib borish.\n"
            "• Ish materiallari bilan tanishish va ishonchli himoya strategiyasi;\n"
            "• Barcha sud majlislarida advokatning shaxsan ishtirok etishi;\n"
            "• Dalillar to'plash, iltimosnomalar va shikoyatlar kiritish."
        ),
        "description_ru": (
            "Полное судебное представительство в гражданских, экономических и административных судах.\n"
            "• Формирование выигрышной правовой позиции и стратегии защиты;\n"
            "• Личное участие адвоката во всех судебных заседаниях;\n"
            "• Сбор доказательств, ходатайства, апелляция и кассация."
        ),
        "price": "2 500 000 so'm",
        "service_type": "court",
    },
    {
        "title_uz": "🏢 Biznes uchun oylik yuridik hamrohlik",
        "title_ru": "🏢 Абонентское юридическое обслуживание бизнеса",
        "description_uz": (
            "Kompaniya va YaTTlar uchun to'liq yuridik autsorsing paketi (oyiga).\n"
            "• Korporativ shartnomalarni cheksiz tezkor tekshirish va tuzish;\n"
            "• Kadrlar va mehnat munosabatlari hujjatlari auditi;\n"
            "• Davlat organlari tekshiruvlarida tezkor advokat maslahati va himoyasi."
        ),
        "description_ru": (
            "Комплексный юридический аутсорсинг для компаний и ИП (в месяц).\n"
            "• Неограниченная проверка и составление коммерческих контрактов;\n"
            "• Аудит трудовых отношений и кадровой документации;\n"
            "• Защита при проверках госорганов и приоритетные консультации."
        ),
        "price": "4 000 000 so'm",
        "service_type": "retainer",
    },
]


class PaymentService:
    """Manages service catalog, transaction creation, and payment statuses safely."""

    @classmethod
    def extract_numeric_amount(cls, val: Decimal | str | float | Any) -> Decimal:
        """Safely convert string or numeric price to Decimal for transaction ledger."""
        if isinstance(val, Decimal):
            return val
        if isinstance(val, (int, float)):
            return Decimal(str(val))
        if not val:
            return Decimal("0.00")
        digits = re.findall(r"\d+", str(val))
        if digits:
            try:
                return Decimal("".join(digits))
            except Exception as e:  # noqa: BLE001
                logger.debug("Failed parsing numeric amount: %s", e)
        return Decimal("0.00")

    @classmethod
    def format_service_price(cls, price: str | Decimal | float | Any) -> str:
        """Format service price cleanly whether text or numeric."""
        if not price:
            return "Kelishuv asosida"
        if isinstance(price, (int, float, Decimal)):
            return f"{price:,.0f} so'm".replace(",", " ")
        price_str = str(price).strip()
        clean_num = price_str.replace(" ", "").replace(",", "")
        try:
            val = float(clean_num)
            return f"{val:,.0f} so'm".replace(",", " ")
        except ValueError:
            return price_str

    @classmethod
    async def get_active_services(cls, session: AsyncSession) -> Sequence[Service]:
        """Fetch all currently active legal services."""
        stmt = select(Service).where(Service.is_active.is_(True)).order_by(Service.id.asc())
        res = await session.execute(stmt)
        return res.scalars().all()

    @classmethod
    async def get_service_by_id(cls, session: AsyncSession, service_id: int) -> Service | None:
        """Fetch service by ID."""
        stmt = select(Service).where(Service.id == service_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    async def create_transaction(
        cls,
        session: AsyncSession,
        user: User,
        amount: Decimal | str | float,
        payment_method: str,
        inquiry_id: int | None = None,
        appointment_id: int | None = None,
        transaction_ref: str | None = None,
    ) -> Transaction:
        """Record a new payment transaction in pending state."""
        num_amount = cls.extract_numeric_amount(amount)
        tx = Transaction(
            user_id=user.id,
            inquiry_id=inquiry_id,
            appointment_id=appointment_id,
            amount=num_amount,
            payment_method=payment_method,
            payment_status="pending",
            transaction_ref=transaction_ref,
        )
        session.add(tx)
        await session.commit()
        await session.refresh(tx)
        logger.info(
            "Created pending transaction #%d for user #%d: amount=%s", tx.id, user.id, str(num_amount)
        )
        return tx

    @classmethod
    async def confirm_payment(
        cls,
        session: AsyncSession,
        transaction_id: int,
        transaction_ref: str | None = None,
    ) -> Transaction | None:
        """Mark transaction as completed and activate service."""
        stmt = select(Transaction).where(Transaction.id == transaction_id)
        res = await session.execute(stmt)
        tx = res.scalar_one_or_none()
        if tx and tx.payment_status != "completed":
            tx.payment_status = "completed"
            if transaction_ref and not tx.transaction_ref:
                tx.transaction_ref = transaction_ref
            await session.commit()
            await session.refresh(tx)
            logger.info("Confirmed payment for transaction #%d", tx.id)
        return tx

    @classmethod
    async def has_confirmed_office_consultation(
        cls, session: AsyncSession, user_id: int
    ) -> bool:
        """Check if user has an approved/completed transaction for office consultation."""
        from app.services.org_settings_service import OrgSettingsService

        stmt = (
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.payment_status.in_(["completed", "fulfilled"]),
            )
        )
        res = await session.execute(stmt)
        txs = res.scalars().all()
        for tx in txs:
            if OrgSettingsService.is_office_service_ref(tx.transaction_ref):
                return True
        return False

    @classmethod
    async def get_service_by_type(
        cls, session: AsyncSession, service_type: str
    ) -> Service | None:
        """Fetch first active service matching service_type."""
        stmt = (
            select(Service)
            .where(Service.service_type == service_type)
            .where(Service.is_active.is_(True))
            .limit(1)
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    def is_full_card(cls, description: str | None) -> bool:
        """True if the description is the whole service card (it holds the price placeholder)."""
        return bool(description) and PRICE_PLACEHOLDER in (description or "")

    @classmethod
    async def refresh_unedited_defaults(cls, session: AsyncSession) -> int:
        """Bring the first-seeded consultation card up to the current one.

        Only a row whose title, description and price are still exactly the old defaults is
        changed; anything the admin edited is left alone. Returns the number of rows changed.
        """
        stmt = select(Service).where(
            Service.title_uz == _OLD_CONSULTATION_TITLE_UZ,
            Service.description_uz == _OLD_CONSULTATION_DESC_UZ,
            Service.price == _OLD_CONSULTATION_PRICE,
        )
        rows = list((await session.execute(stmt)).scalars())
        for service in rows:
            service.title_uz = CONSULTATION_TITLE_UZ
            service.title_ru = CONSULTATION_TITLE_RU
            service.description_uz = CONSULTATION_CARD_UZ
            service.description_ru = CONSULTATION_CARD_RU
            service.price = CONSULTATION_PRICE
        if rows:
            await session.commit()
            logger.info("Updated %d default consultation card(s) to the new text and price.", len(rows))
        return len(rows)

    @classmethod
    async def seed_default_services(cls, session: AsyncSession) -> int:
        """Seed the default legal services catalog only when the table is completely empty.

        Once the catalog has any row, it belongs to the admin: services they edited,
        retyped or deactivated must never be re-created on restart or deploy.
        With a services sheet set up, prices come only from it, so nothing is seeded.
        """
        if settings.SERVICES_SHEET_ID:
            return 0
        res = await session.execute(select(Service.id).limit(1))
        if res.scalar_one_or_none() is not None:
            return 0

        for item in DEFAULT_LEGAL_SERVICES:
            session.add(Service(**item))
        await session.commit()
        logger.info("Services table was empty. Seeded %d default services.", len(DEFAULT_LEGAL_SERVICES))
        return len(DEFAULT_LEGAL_SERVICES)
