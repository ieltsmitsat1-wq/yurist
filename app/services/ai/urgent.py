"""Dangerous situations: detention, criminal case, violence, a court hearing within days.

The client gets fixed first steps instead of an AI answer, and staff are alerted at once.
"""

import re

from app.services.ai.personal_inquiry import _normalize

# Matched against lowercase text without apostrophes ("qo'lga" -> "qolga").
_URGENT_RE = re.compile(
    # detention, search
    r"\b(?:ushlab\s+(?:turishibdi|ketishdi)|hibsga|qolga\s+olish?(?:di|gan|moqchi)|qolga\s+olin|qamab\s+qoy|qamamoqchi|qamoqqa\s+ol|tintuv)"
    r"|\b(?:ушлаб\s+(?:туришибди|кетишди)|ҳибсга|қўлга\s+олишди|қамаб\s+қўй|тинтув)"
    # "зарплату задержали" is a late salary, so a person must be named
    r"|\b(?:меня|мужа|сына|брата|отца|его|нас)\s+задержал|\bзадержал\w*\s+(?:меня|мужа|сына|брата|отца|его|нас)\b"
    r"|\b(?:арестова|обыск)"
    # criminal case
    r"|\b(?:jinoyat\s+ishi|tergovchi|so?roqqa\s+chaqir|жиноят\s+иши|терговчи)"
    r"|\b(?:уголовн\w+\s+дел|следовател|на\s+допрос)"
    # violence, threats
    r"|\b(?:zoravonlik|kaltakla|meni\s+ur(?:di|yapti|adi)|tahdid\s+qil|qorqitish|oldirmoqchi)"
    r"|\b(?:зўравонлик|калтакла|таҳдид\s+қил|избива|избил|угрожа|насили)"
    r"|\badvokat\s+kerak\s+tezda|\btezda\s+advokat\s+kerak"
    # court today or in the next days
    r"|\b(?:bugun|ertaga|indinga)\b.{0,30}\bsud(?:im|imiz|\s+majlis\w*|\s+bor|\s+boladi|ga\s+chaqir\w*)\b"
    r"|\bsud(?:im|imiz|\s+majlis\w*)?\s+(?:bugun|ertaga|indinga)\b"
    r"|\b(?:сегодня|завтра|послезавтра)\b.{0,30}\bсуд\b"
    r"|\bсуд\s+(?:сегодня|завтра|послезавтра)\b"
)

_STEPS: dict[str, str] = {
    "uz": (
        "🚨 Vaziyatingiz shoshilinch ko'rinadi. Hozir shularni qiling:\n\n"
        "1. Hayotingiz yoki sog'lig'ingiz xavf ostida bo'lsa, darhol 112 yoki 102 raqamiga qo'ng'iroq qiling. "
        "Zo'ravonlikka uchragan ayollar uchun: 1146.\n"
        "2. Ushlangan yoki so'roqqa chaqirilgan bo'lsangiz, advokat kelishini talab qiling. "
        "Advokatsiz ko'rsatma bermang va hujjatga imzo qo'ymang.\n"
        "3. Sud yaqin bo'lsa, chaqiruv qog'ozi va hujjatlaringizni tayyorlab, sud sanasini yozing.\n"
        "4. Telefon raqamingizni va qayerda ekaningizni yozing (guruhda emas, shaxsiy chatda).\n\n"
        "Murojaatingiz operatorga shoshilinch deb yuboriladi."
    ),
    "ru": (
        "🚨 Похоже, ситуация срочная. Сделайте сейчас следующее:\n\n"
        "1. Если есть угроза жизни или здоровью, сразу звоните 112 или 102. "
        "Женщинам, пострадавшим от насилия: 1146.\n"
        "2. Если вас задержали или вызвали на допрос, требуйте адвоката. "
        "Без адвоката не давайте показаний и ничего не подписывайте.\n"
        "3. Если скоро суд, подготовьте повестку и документы и напишите дату заседания.\n"
        "4. Напишите номер телефона и где вы находитесь (не в группе, а в личном чате).\n\n"
        "Ваше обращение будет передано оператору как срочное."
    ),
}


def is_urgent(text: str) -> bool:
    """True when the message describes a dangerous situation."""
    return bool(text) and _URGENT_RE.search(_normalize(text)) is not None


def urgent_steps(lang: str | None) -> str:
    return _STEPS["ru" if lang == "ru" else "uz"]
