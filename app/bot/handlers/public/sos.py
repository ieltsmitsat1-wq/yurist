"""Emergency Legal SOS Hotline handlers."""

import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.keyboards import sos_options_kb
from app.db.models.user import User
from app.services.org_settings_service import OrgSettingsService

logger = logging.getLogger(__name__)

router = Router(name="sos_router")
router.message.filter(F.chat.type == "private")


@router.message(F.text.in_(["🆘 Favqulodda yordam (SOS)", "🆘 Экстренная помощь (SOS)"]))
async def handle_sos_menu(message: Message, user: User | None = None) -> None:
    """Display Emergency SOS options and quick constitutional guide."""
    lang = user.language if user else "uz"
    text = (
        "🆘 <b>Shoshilinch Yuridik Yordam (SOS Hotline)</b>\n\n"
        "Siz yoki yaqinlaringiz IIB xodimlari tomonidan to'xtatilganda, "
        "tintuv yoki favqulodda huquqiy nizo yuzaga kelganda quyidagi qonuniy yo'riqnomadan foydalaning "
        "yoki zudlik bilan navbatchi huquqshunosni chaqiring."
        if lang == "uz"
        else "🆘 <b>Экстренная юридическая помощь (SOS Hotline)</b>\n\n"
        "При остановке сотрудниками правоохранительных органов, "
        "обыске или задержании выберите соответствующую инструкцию или срочно вызовите юриста."
    )
    await message.answer(text, reply_markup=sos_options_kb(lang))


@router.callback_query(F.data == "sos_guide:police")
async def handle_police_guide(callback: CallbackQuery, user: User | None = None) -> None:
    """Instant 30-second constitutional guide on police stops."""
    if not callback.message:
        return
    lang = user.language if user else "uz"
    guide = (
        "🚨 <b>IIB xodimi to'xtatganda 3 ta oltin qoida:</b>\n\n"
        "1. <b>O'zini tanishtirishni talab qiling:</b>\n"
        "Xodim lavozimi, unvoni, familiyasi va xizmat guvohnomasini ko'rsatishi shart ('Ichki ishlar to'g'risida'gi qonun, 9-modda).\n\n"
        "2. <b>Sukut saqlash huquqi:</b>\n"
        "Konstitutsiyaning 28-moddasiga binoan, o'zingizga va yaqinlaringizga qarshi ko'rsatma bermaslikka haqlisiz. Huquqshunosingiz kelmaguncha hech qanday hujjatga imzo chekmang!\n\n"
        "3. <b>Telefon qo'ng'irog'i huquqi:</b>\n"
        "Ushlanganingizdan so'ng darhol yaqinlaringizga yoki huquqshunosingizga qo'ng'iroq qilib, qayerda ekanligingizni xabar qilish huquqingiz bor."
        if lang == "uz"
        else "🚨 <b>3 правила при остановке полицией:</b>\n\n"
        "1. <b>Требуйте представиться:</b>\n"
        "Сотрудник обязан назвать должность, звание, фамилию и предъявить служебное удостоверение (Закон «Об ОВД», ст. 9).\n\n"
        "2. <b>Право на молчание:</b>\n"
        "Согласно ст. 28 Конституции РУз, никто не обязан свидетельствовать против себя и близких. Не подписывайте протоколы без юриста!\n\n"
        "3. <b>Право на один звонок:</b>\n"
        "Вы имеете право немедленно уведомить юриста или близких о месте вашего нахождения."
    )
    await callback.answer()
    await callback.message.answer(guide)


@router.callback_query(F.data == "sos_guide:raid")
async def handle_raid_guide(callback: CallbackQuery, user: User | None = None) -> None:
    """Legal guide during searches and raids."""
    if not callback.message:
        return
    lang = user.language if user else "uz"
    guide = (
        "🏢 <b>Biznes tekshiruvi va tintuv paytidagi qoidalar:</b>\n\n"
        "1. <b>Qarorni talab qiling:</b>\n"
        "Tergovchi yoki prokurorning asoslantirilgan tintuv qarori (yoki sud ajrimi) taqdim etilishi shart (JPK 157-modda).\n\n"
        "2. <b>Xolislar (Ponitiye) ishtiroki:</b>\n"
        "Tintuv kamida 2 nafar xolis guvoh ishtirokida o'tkazilishi shart. Xolislarning xolisligiga e'tibor bering.\n\n"
        "3. <b>Huquqshunos ishtirokini talab qiling:</b>\n"
        "Siz huquqshunosingiz kelguniga qadar tintuvni boshlamaslikni talab qilishga va bayonnomaga o'z e'tirozingizni yozishga haqlisiz."
        if lang == "uz"
        else "🏢 <b>Правила при обыске или проверке бизнеса:</b>\n\n"
        "1. <b>Требуйте постановление:</b>\n"
        "Следователь обязан предъявить мотивированное постановление об обыске (ст. 157 УПК РУз).\n\n"
        "2. <b>Участие понятых:</b>\n"
        "Обыск проводится с обязательным участием не менее двух понятых.\n\n"
        "3. <b>Участие юриста:</b>\n"
        "Вы вправе требовать присутствия вашего юриста и вносить возражения в протокол."
    )
    await callback.answer()
    await callback.message.answer(guide)


@router.callback_query(F.data == "sos_call_lawyer")
async def handle_sos_call(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    """Alert staff at once and show the lawyer's real contact phone."""
    if not callback.message:
        return
    from app.bot.handlers.public.inquiry import notify_admin_high_risk

    lang = user.language if user else "uz"
    if user:
        await notify_admin_high_risk(bot, user, "SOS: yuristni chaqirish tugmasi bosildi", 95)
    org = await OrgSettingsService.get_settings(session)
    phone = OrgSettingsService.phone_text(org, lang)
    hotline = (
        "🚨 <b>Shoshilinch murojaat operatorga yuborildi</b>\n\n"
        f"📞 Yurist telefoni: <b>{phone}</b>\n"
        f"⏰ Ish vaqti: {org.working_hours}\n\n"
        "<i>Telefon raqamingizni, qayerda ekaningizni va nima bo'lganini shu yerga yozing. "
        "Hayotingiz xavf ostida bo'lsa, darhol 112 yoki 102 ga qo'ng'iroq qiling.</i>"
        if lang == "uz"
        else "🚨 <b>Срочное обращение отправлено оператору</b>\n\n"
        f"📞 Телефон юриста: <b>{phone}</b>\n"
        f"⏰ График: {org.working_hours}\n\n"
        "<i>Напишите сюда ваш номер телефона, где вы находитесь и что случилось. "
        "Если есть угроза жизни, сразу звоните 112 или 102.</i>"
    )
    await callback.answer()
    await callback.message.answer(hotline)
