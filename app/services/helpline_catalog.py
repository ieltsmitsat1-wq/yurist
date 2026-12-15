"""Default catalog of public helplines (ishonch telefonlari) shown in the bot.

Every number here was read on an official page on 14-15.12.2026; the page for each one is listed
in docs/helplines_sources.md. Add a number only together with its source in that file.
Several numbers for one organization are written as "A / B"; the bot shows each one on its own.
"""

from typing import Any

# Category keys, in the order the bot shows them. (uz, ru)
CAT_EMERGENCY = ("Favqulodda xizmatlar", "Экстренные службы")
CAT_LAW = ("Huquqni muhofaza qilish organlari", "Правоохранительные органы")
CAT_JUSTICE = ("Sudlar", "Суды")
CAT_FAMILY = ("Ayollar, bolalar va oila", "Женщины, дети и семья")
CAT_STATE = ("Davlat idoralari", "Госорганы")
CAT_MINISTRY = ("Vazirliklar", "Министерства")
CAT_AGENCY = ("Qo'mita va agentliklar", "Комитеты и агентства")
CAT_HEALTH = ("Ta'lim va sog'liq", "Образование и здоровье")
CAT_REGION = ("Hokimliklar", "Хокимияты")

# One calm emoji per category, used in the category heading. Admin-made categories get "📂".
_CATEGORY_EMOJI_BY_KEY: dict[tuple[str, str], str] = {
    CAT_EMERGENCY: "🚨",
    CAT_LAW: "👮",
    CAT_JUSTICE: "⚖️",
    CAT_FAMILY: "👨‍👩‍👧",
    CAT_STATE: "🏛",
    CAT_MINISTRY: "🏢",
    CAT_AGENCY: "🗂",
    CAT_HEALTH: "🩺",
    CAT_REGION: "🗺",
}
CATEGORY_EMOJI: dict[str, str] = {
    title: emoji for key, emoji in _CATEGORY_EMOJI_BY_KEY.items() for title in key
}
DEFAULT_CATEGORY_EMOJI = "📂"


def category_emoji(category_title: str) -> str:
    """The heading emoji for a category title in either language."""
    return CATEGORY_EMOJI.get(category_title.strip(), DEFAULT_CATEGORY_EMOJI)


# Each body sits in the section of its type. A ministry whose whole field has its own section
# (internal affairs, emergencies, health and education) sits there; every other ministry is in
# "Vazirliklar". Committees, agencies, inspections and funds are in "Qo'mita va agentliklar".
CATEGORY_ORDER: list[tuple[str, str]] = [
    CAT_EMERGENCY,
    CAT_LAW,
    CAT_JUSTICE,
    CAT_FAMILY,
    CAT_STATE,
    CAT_MINISTRY,
    CAT_AGENCY,
    CAT_HEALTH,
    CAT_REGION,
]


def _line(
    cat: tuple[str, str],
    org_uz: str,
    org_ru: str,
    phone: str,
    desc_uz: str,
    desc_ru: str,
    order: int,
) -> dict[str, Any]:
    return {
        "category_uz": cat[0],
        "category_ru": cat[1],
        "organization_uz": org_uz,
        "organization_ru": org_ru,
        "phone_number": phone,
        "description_uz": desc_uz,
        "description_ru": desc_ru,
        "order": order,
    }


_TRUST_UZ = "Ishonch telefoni"
_TRUST_RU = "Телефон доверия"

DEFAULT_HELPLINES: list[dict[str, Any]] = [
    # 1. Favqulodda xizmatlar
    _line(CAT_EMERGENCY, "Yagona favqulodda xizmat", "Единая служба экстренных вызовов", "112",
          "Yong'in, politsiya, tez yordam, gaz: bitta raqam", "Пожар, полиция, скорая, газ: один номер", 1),
    _line(CAT_EMERGENCY, "Politsiya", "Полиция", "102",
          "Jinoyat yoki huquqbuzarlik haqida xabar", "Сообщить о преступлении или правонарушении", 2),
    _line(CAT_EMERGENCY, "Tez tibbiy yordam", "Скорая медицинская помощь", "103",
          "Bepul, kecha-kunduz", "Бесплатно, круглосуточно", 3),
    _line(CAT_EMERGENCY, "Gaz avariya xizmati", "Аварийная газовая служба", "104",
          "Gaz hidi yoki gaz avariyasi", "Запах газа или авария", 4),
    _line(CAT_EMERGENCY, "Favqulodda vaziyatlar vazirligi", "Министерство по чрезвычайным ситуациям",
          "1101 / 1050", "Ishonch telefoni va qutqaruv xizmati", "Телефон доверия и спасательная служба", 5),
    _line(CAT_EMERGENCY, "Eshitish va nutqida muammosi borlar uchun dispetcherlik",
          "Диспетчерская для людей с нарушениями слуха и речи", "+998 93 501-50-54",
          "FVV xizmati", "Служба МЧС", 6),

    # 2. Huquqni muhofaza qilish organlari
    _line(CAT_LAW, "Ichki ishlar vazirligi", "Министерство внутренних дел",
          "1102 / +998 71 231-43-04 / +998 71 231-33-46",
          "IIV xodimlari ustidan shikoyat", "Жалобы на действия сотрудников ОВД", 1),
    _line(CAT_LAW, "Bosh prokuratura", "Генеральная прокуратура", "1007 / +998 71 232-10-07",
          "Qonun buzilishi, tergov ustidan shikoyat", "Нарушения закона, жалобы на следствие", 2),
    _line(CAT_LAW, "Majburiy ijro byurosi", "Бюро принудительного исполнения", "1107",
          "Sud qarorlari ijrosi, aliment, qarzlar", "Исполнение решений суда, алименты, долги", 3),
    _line(CAT_LAW, "Korrupsiyaga qarshi kurashish agentligi", "Агентство по противодействию коррупции",
          "+998 71 202-04-02 / 1253",
          "Korrupsiya haqida xabar. 1253 ishlamasa, shahar raqamiga qo'ng'iroq qiling",
          "Сообщить о коррупции. Если 1253 не отвечает, звоните на городской номер", 4),
    _line(CAT_LAW, "Davlat xavfsizlik xizmati", "Служба государственной безопасности", "1520",
          "Call-markaz", "Колл-центр", 5),
    _line(CAT_LAW, "Milliy gvardiya", "Национальная гвардия", "1215",
          "Kecha-kunduz, bepul", "Круглосуточно, бесплатно", 6),
    _line(CAT_LAW, "Bojxona qo'mitasi", "Таможенный комитет", "1108",
          "Bojxona va chegara", "Таможня и граница", 7),

    # 3. Sudlar
    _line(CAT_JUSTICE, "Oliy sud", "Верховный суд", "+998 71 207-97-37",
          "Sudlar ustidan shikoyat va taklif. Har bir sud raqami asosiy menyudagi «⚖️ Sudlar» bo'limida",
          "Жалобы и предложения по судам. Номер каждого суда в разделе «⚖️ Суды» главного меню", 1),
    _line(CAT_JUSTICE, "Oliy sud ishonch telefonlari", "Телефоны доверия Верховного суда",
          "+998 71 239-02-13 / +998 71 239-02-74",
          "Hukumat portalidagi ishonch telefonlari ro'yxatidan",
          "Из списка телефонов доверия на правительственном портале", 2),

    # 4. Ayollar, bolalar va oila
    _line(CAT_FAMILY, "Zo'ravonlikka uchragan ayollar uchun", "Помощь женщинам, пострадавшим от насилия",
          "1146", "Ijtimoiy himoya milliy agentligi. Odam savdosi qurbonlariga ham",
          "Нацагентство социальной защиты. Также для жертв торговли людьми", 1),
    _line(CAT_FAMILY, "Bolaga nisbatan zo'ravonlik", "Насилие в отношении ребёнка", "1246",
          "Ijtimoiy himoya milliy agentligi (sinov rejimida)",
          "Нацагентство социальной защиты (в тестовом режиме)", 2),
    _line(CAT_FAMILY, "Oilaviy zo'ravonlikdan jabrlanganlarga yordam",
          "Помощь пострадавшим от домашнего насилия", "1259",
          "Ichki ishlar vazirligi markazi", "Центр МВД", 3),

    # 5. Davlat idoralari
    _line(CAT_STATE, "Prezidentning Virtual qabulxonasi", "Виртуальная приёмная Президента",
          "1000 / 0-800-210-00-00", "Har qanday murojaat", "Любые обращения", 1),
    _line(CAT_STATE, "Vazirlar Mahkamasi", "Кабинет Министров",
          "+998 71 239-82-60 / +998 71 239-84-86", _TRUST_UZ, _TRUST_RU, 2),
    _line(CAT_STATE, "Inson huquqlari bo'yicha vakil (Ombudsman)",
          "Уполномоченный по правам человека (Омбудсман)", "1096 / +998 71 200-10-96",
          "Huquqlaringiz buzilgan bo'lsa", "Если нарушены ваши права", 3),
    _line(CAT_STATE, "Markaziy bank", "Центральный банк", "+998 71 200-00-44 / 0-800-200-00-44",
          "Banklar ustidan shikoyat. Du-Ju, 9:00-18:00", "Жалобы на банки. Пн-Пт, 9:00-18:00", 4),

    # 6. Vazirliklar (IIV, FVV, sog'liq va ta'lim vazirliklari o'z bo'limida)
    _line(CAT_MINISTRY, "Adliya vazirligi", "Министерство юстиции", "1008 / +998 71 207-04-43",
          "Notarius, FHDYo, huquqiy maslahat", "Нотариат, ЗАГС, правовая консультация", 1),
    _line(CAT_MINISTRY, "Kambag'allikni qisqartirish va bandlik vazirligi",
          "Министерство по сокращению бедности и занятости", "+998 71 200-06-00 / +998 71 203-01-30",
          "Mehnat huquqlari, ish haqi, bandlik", "Трудовые права, зарплата, занятость", 2),
    _line(CAT_MINISTRY, "Iqtisodiyot va moliya vazirligi", "Министерство экономики и финансов",
          "+998 71 203-31-71 / +998 71 203-50-50", _TRUST_UZ, _TRUST_RU, 3),
    _line(CAT_MINISTRY, "Tashqi ishlar vazirligi", "Министерство иностранных дел", "1164 / +998 71 239-46-35",
          "Konsullik masalalari, chet eldagi fuqarolar", "Консульские вопросы, граждане за рубежом", 4),
    _line(CAT_MINISTRY, "Mudofaa vazirligi", "Министерство обороны",
          "1530 / +998 71 269-81-50 / +998 71 269-81-77",
          "Harbiy xizmat, chaqiruv", "Военная служба, призыв", 5),
    _line(CAT_MINISTRY, "Raqamli texnologiyalar vazirligi", "Министерство цифровых технологий",
          "1199 / +998 71 238-41-07",
          "Aloqa, internet, davlat xizmatlari", "Связь, интернет, госуслуги", 6),
    _line(CAT_MINISTRY, "Investitsiyalar, sanoat va savdo vazirligi",
          "Министерство инвестиций, промышленности и торговли", "+998 71 238-50-05 / +998 71 238-51-90",
          "Investitsiya, eksport, savdo", "Инвестиции, экспорт, торговля", 7),
    _line(CAT_MINISTRY, "Qurilish va uy-joy kommunal xo'jaligi vazirligi",
          "Министерство строительства и ЖКХ", "1298 / +998 71 210-11-04",
          "Kommunal xizmatlar, qurilish", "Коммунальные услуги, строительство", 8),
    _line(CAT_MINISTRY, "Energetika vazirligi", "Министерство энергетики",
          "+998 71 231-16-61 / +998 71 231-81-18",
          "Elektr, gaz. Birinchi raqamda ichki raqam 7050",
          "Электричество, газ. На первом номере добавочный 7050", 9),
    _line(CAT_MINISTRY, "Transport vazirligi", "Министерство транспорта", "1167 / +998 71 202-22-55",
          "Transport xizmatlari", "Транспортные услуги", 10),
    _line(CAT_MINISTRY, "Qishloq xo'jaligi vazirligi", "Министерство сельского хозяйства",
          "1243 / +998 71 206-70-30 / +998 71 206-72-30",
          "Fermerlar va dehqonlar", "Фермеры и дехкане", 11),
    _line(CAT_MINISTRY, "Suv xo'jaligi vazirligi", "Министерство водного хозяйства",
          "+998 71 202-47-00 / +998 71 202-47-48", "Sug'orish suvi", "Поливная вода", 12),
    _line(CAT_MINISTRY, "Tog'-kon sanoati va geologiya vazirligi",
          "Министерство горнодобывающей промышленности и геологии", "+998 71 231-05-96",
          "Konchilik, geologiya", "Горное дело, геология", 13),
    _line(CAT_MINISTRY, "Madaniyat vazirligi", "Министерство культуры", "+998 55 502-33-75",
          _TRUST_UZ, _TRUST_RU, 14),
    _line(CAT_MINISTRY, "Sport vazirligi", "Министерство спорта", "+998 71 239-24-51 / +998 55 520-90-07",
          _TRUST_UZ, _TRUST_RU, 15),

    # 7. Qo'mita va agentliklar
    _line(CAT_AGENCY, "Soliq qo'mitasi", "Налоговый комитет",
          "1198 / +998 71 244-98-98 / +998 71 202-32-82",
          "Soliq masalalari", "Налоговые вопросы", 1),
    _line(CAT_AGENCY, "Migratsiya agentligi", "Агентство миграции", "1282 / +998 71 200-00-61",
          "Chet elda ishlash, migrantlar", "Работа за рубежом, мигранты", 2),
    _line(CAT_AGENCY, "Kadastr agentligi", "Кадастровое агентство", "1097",
          "Uy-joy va yer hujjatlari", "Документы на жильё и землю", 3),
    _line(CAT_AGENCY, "Pensiya jamg'armasi", "Пенсионный фонд", "1271",
          "Pensiya masalalari", "Пенсионные вопросы", 4),
    _line(CAT_AGENCY, "Raqobat qo'mitasi", "Комитет по конкуренции", "1159",
          "Iste'molchi huquqlari, sifatsiz tovar", "Права потребителей, некачественный товар", 5),
    _line(CAT_AGENCY, "Yoshlar ishlari agentligi", "Агентство по делам молодёжи", "1093",
          "Yoshlar masalalari", "Вопросы молодёжи", 6),
    _line(CAT_AGENCY, "O'zkomnazorat", "Узкомназорат", "1144 / +998 71 202-69-65",
          "Aloqa va internet xizmatlari ustidan shikoyat", "Жалобы на связь и интернет", 7),
    _line(CAT_AGENCY, "Ekologiya qo'mitasi", "Комитет по экологии", "1157",
          "Ekologik qoidabuzarliklar", "Экологические нарушения", 8),
    _line(CAT_AGENCY, "Statistika qo'mitasi", "Комитет по статистике", "1151 / +998 71 203-80-00",
          _TRUST_UZ, _TRUST_RU, 9),
    _line(CAT_AGENCY, "Davlat aktivlarini boshqarish agentligi", "Агентство по управлению госактивами",
          "1082 / +998 71 259-21-37", "Davlat mulki, auksionlar", "Госимущество, аукционы", 10),
    _line(CAT_AGENCY, "Turizm qo'mitasi", "Комитет по туризму",
          "1163 / +998 71 205-06-00 / +998 71 200-00-88",
          "Turistik xizmatlar", "Туристические услуги", 11),
    _line(CAT_AGENCY, "Intellektual mulk agentligi", "Агентство интеллектуальной собственности",
          "+998 71 232-50-54", "Mualliflik huquqi, patent, tovar belgisi",
          "Авторское право, патенты, товарные знаки", 12),
    _line(CAT_AGENCY, "Din ishlari bo'yicha qo'mita", "Комитет по делам религий", "+998 71 207-17-58",
          _TRUST_UZ, _TRUST_RU, 13),
    _line(CAT_AGENCY, "Elektr energiyasi, neft mahsulotlari va gazdan foydalanishni nazorat qilish inspeksiyasi",
          "Инспекция по контролю за использованием электроэнергии, нефтепродуктов и газа",
          "+998 71 208-10-19 / +998 71 208-10-15",
          "Elektr va gaz hisoblagichlari, ta'minot", "Счётчики и поставка электричества и газа", 14),
    _line(CAT_AGENCY, "Ichimlik suvidan foydalanishni nazorat qilish inspeksiyasi",
          "Инспекция по контролю за использованием питьевой воды", "+998 71 234-51-39",
          "Ichimlik suvi ta'minoti", "Снабжение питьевой водой", 15),
    _line(CAT_AGENCY, "Sanoat va konchilikda bexatar ishlarni nazorat qilish inspeksiyasi",
          "Инспекция по надзору за безопасным ведением работ в промышленности и горном деле",
          "+998 71 244-23-53", "Lift, gaz ballon, xavfli obyektlar",
          "Лифты, газовые баллоны, опасные объекты", 16),
    _line(CAT_AGENCY, "Sanoat, radiatsiya va yadro xavfsizligi qo'mitasi",
          "Комитет промышленной, радиационной и ядерной безопасности", "+998 71 203-02-39",
          _TRUST_UZ, _TRUST_RU, 17),
    _line(CAT_AGENCY, "Texnik jihatdan tartibga solish agentligi", "Агентство по техническому регулированию",
          "+998 71 202-11-01 / +998 71 202-00-11", "Standartlar, sertifikatlash",
          "Стандарты, сертификация", 18),
    _line(CAT_AGENCY, "Agrosanoat majmui ustidan nazorat qilish inspeksiyasi",
          "Инспекция по контролю в агропромышленном комплексе",
          "+998 71 202-12-47 / +998 71 202-12-48", _TRUST_UZ, _TRUST_RU, 19),
    _line(CAT_AGENCY, "Veterinariya va chorvachilikni rivojlantirish qo'mitasi",
          "Комитет ветеринарии и развития животноводства", "+998 71 202-12-00",
          "Veterinariya, chorva", "Ветеринария, животноводство", 20),
    _line(CAT_AGENCY, "O'simliklar karantini va himoyasi agentligi",
          "Агентство карантина и защиты растений", "+998 71 202-10-00 / +998 71 202-84-84",
          _TRUST_UZ, _TRUST_RU, 21),
    _line(CAT_AGENCY, "Davlat zaxiralarini boshqarish qo'mitasi",
          "Комитет по управлению государственными резервами", "+998 71 238-75-51",
          _TRUST_UZ, _TRUST_RU, 22),
    _line(CAT_AGENCY, "«O'zarxiv» agentligi", "Агентство «Узархив»", "+998 55 503-01-50",
          "Arxiv ma'lumotnomalari", "Архивные справки", 23),
    _line(CAT_AGENCY, "Kinematografiya agentligi", "Агентство кинематографии", "+998 71 277-81-44",
          _TRUST_UZ, _TRUST_RU, 24),

    # 8. Ta'lim va sog'liq
    _line(CAT_HEALTH, "Sog'liqni saqlash vazirligi", "Министерство здравоохранения",
          "1003 / +998 71 203-15-19",
          "Shifoxona va shifokorlar ustidan shikoyat. Kecha-kunduz",
          "Жалобы на больницы и врачей. Круглосуточно", 1),
    _line(CAT_HEALTH, "Farmatsevtika tarmog'ini rivojlantirish agentligi",
          "Агентство по развитию фармацевтической отрасли", "+998 55 902-22-22",
          "Dori vositalari, dorixonalar", "Лекарства, аптеки", 2),
    _line(CAT_HEALTH, "Maktabgacha va maktab ta'limi vazirligi",
          "Министерство дошкольного и школьного образования", "+998 71 202-09-09",
          "Bog'cha va maktab", "Детсад и школа", 3),
    _line(CAT_HEALTH, "Ta'lim va ilm-fan vazirligi", "Министерство образования и науки", "1006",
          "Oliy ta'lim, universitetlar", "Высшее образование, вузы", 4),
    _line(CAT_HEALTH, "Bilim va malakalarni baholash agentligi", "Агентство по оценке знаний и навыков",
          "1195", "Test sinovlari, abituriyentlar", "Тестирование, абитуриенты", 5),

    # 9. Hokimliklar
    _line(CAT_REGION, "Qoraqalpog'iston Respublikasi Vazirlar Kengashi",
          "Совет Министров Республики Каракалпакстан", "+998 61 222-26-14", _TRUST_UZ, _TRUST_RU, 1),
    _line(CAT_REGION, "Toshkent shahar hokimligi", "Хокимият города Ташкента",
          "+998 71 210-03-36 / +998 71 210-03-34", _TRUST_UZ, _TRUST_RU, 2),
    _line(CAT_REGION, "Andijon viloyati hokimligi", "Хокимият Андижанской области",
          "+998 74 225-80-00 / +998 74 223-30-31", _TRUST_UZ, _TRUST_RU, 3),
    _line(CAT_REGION, "Buxoro viloyati hokimligi", "Хокимият Бухарской области",
          "+998 65 222-22-22", _TRUST_UZ, _TRUST_RU, 4),
    _line(CAT_REGION, "Jizzax viloyati hokimligi", "Хокимият Джизакской области",
          "+998 72 226-00-11", _TRUST_UZ, _TRUST_RU, 5),
    _line(CAT_REGION, "Qashqadaryo viloyati hokimligi", "Хокимият Кашкадарьинской области",
          "+998 75 221-07-60", _TRUST_UZ, _TRUST_RU, 6),
    _line(CAT_REGION, "Navoiy viloyati hokimligi", "Хокимият Навоийской области",
          "+998 79 220-10-20", _TRUST_UZ, _TRUST_RU, 7),
    _line(CAT_REGION, "Namangan viloyati hokimligi", "Хокимият Наманганской области",
          "1056", _TRUST_UZ, _TRUST_RU, 8),
    _line(CAT_REGION, "Samarqand viloyati hokimligi", "Хокимият Самаркандской области",
          "1177 / +998 66 230-47-77", _TRUST_UZ, _TRUST_RU, 9),
    _line(CAT_REGION, "Surxondaryo viloyati hokimligi", "Хокимият Сурхандарьинской области",
          "1088 / +998 76 224-02-89 / +998 76 224-12-05", _TRUST_UZ, _TRUST_RU, 10),
    _line(CAT_REGION, "Sirdaryo viloyati hokimligi", "Хокимият Сырдарьинской области",
          "+998 67 225-29-82", _TRUST_UZ, _TRUST_RU, 11),
    _line(CAT_REGION, "Toshkent viloyati hokimligi", "Хокимият Ташкентской области",
          "+998 71 232-80-73 / +998 71 232-80-58", _TRUST_UZ, _TRUST_RU, 12),
    _line(CAT_REGION, "Farg'ona viloyati hokimligi", "Хокимият Ферганской области",
          "+998 73 244-05-23", _TRUST_UZ, _TRUST_RU, 13),
    _line(CAT_REGION, "Xorazm viloyati hokimligi", "Хокимият Хорезмской области",
          "+998 62 223-00-54 / +998 62 223-00-87", _TRUST_UZ, _TRUST_RU, 14),
]

# Rows seeded by earlier versions of the bot (service defaults and seed_helplines.py).
# A row that still matches one of these exactly was never edited, so the refresh may
# replace it with the checked catalog above. (organization_uz, phone_number)
LEGACY_DEFAULTS: frozenset[tuple[str, str]] = frozenset({
    ("Adliya vazirligi ishonch telefoni", "1008"),
    ("Biznes-ombudsman (Tadbirkorlar huquqlarini himoya qilish)", "1100"),
    ("Bojxona qo'mitasi ishonch telefoni", "1108"),
    ("Bolalar ombudsmani ishonch telefoni", "150"),
    ("Bosh prokuratura ishonch telefoni", "1007"),
    ("Davlat xavfsizlik xizmati (DXX)", "1630"),
    ("Gaz avariya dispetcherlik xizmati", "104"),
    ("Ichki ishlar vazirligi (IIV)", "102 / 1102"),
    ("Korrupsiyaga qarshi kurashish agentligi", "1084"),
    ("Mehnat inspeksiyasi ishonch telefoni", "1176 / +998 71 200-06-00"),
    ("Milliy gvardiya ishonch telefoni", "191"),
    ("Monopoliyaga qarshi kurashish qo'mitasi", "1159"),
    ("O'zbekiston Respublikasi Adliya vazirligi", "1008"),
    ("O'zbekiston Respublikasi Bosh prokuraturasi", "1007"),
    ("O'zbekiston Respublikasi Ichki ishlar vazirligi (IIV)", "102 / 1102"),
    ("O'zbekiston Respublikasi Konstitutsiyaviy sudi", "+998 71 239-01-00"),
    ("O'zbekiston Respublikasi Oliy sudi (Ishonch telefoni)", "1144 / 1161"),
    ("O'zbekiston Respublikasi Prezidenti Xalq qabulxonasi", "1000 / 0-800-210-00-00"),
    ("O'zbekiston Respublikasi Prezidentining Xalq qabulxonasi", "1000 / 0-800-210-00-00"),
    ("Oila va xotin-qizlar qo'mitasi (Zo'ravonlikka qarshi)", "1146"),
    ("Oliy Majlisning Inson huquqlari bo'yicha vakili (Ombudsman)", "1096"),
    ("Oliy sud (Call-markaz & Ishonch telefoni)", "1144 / 1161"),
    ("Oliy sud Jamoatchilik va OAV bilan aloqalar boshqarmasi", "+998 71 239-01-36"),
    ("Ombudsman (Inson huquqlari bo'yicha vakil)", "1096"),
    ("Raqobat qo'mitasi (Iste'molchilar huquqlarini himoya qilish)", "1159"),
    ("Soliq qo'mitasi ishonch telefoni", "1198"),
    ("Sudyalar oliy kengashi ishonch telefoni", "1038"),
    ("Tez tibbiy yordam", "103"),
    ("Toshkent shahar Iqtisodiy sudi", "+998 71 233-14-11"),
    ("Toshkent shahar Ma'muriy sudi", "+998 71 244-46-17"),
    ("Toshkent shahar sudi (Fuqarolik ishlari bo'yicha)", "+998 71 244-12-98"),
    ("Toshkent shahar sudi (Fuqarolik ishlari)", "+998 71 244-12-98"),
    ("Toshkent shahar sudi (Jinoyat ishlari bo'yicha)", "+998 71 244-12-88"),
    ("Xotin-qizlar va bolalarni zo'ravonlikdan himoya qilish ishonch telefoni", "1146"),
    ("Yagona favqulodda xizmat (FVV Qutqaruv)", "101 / 1050"),
})

# Shown at the top of the helplines menu, so the most needed numbers need no extra tap.
QUICK_NUMBERS: list[tuple[str, str, str]] = [
    ("112", "Favqulodda xizmat", "Экстренная служба"),
    ("102", "Politsiya", "Полиция"),
    ("103", "Tez yordam", "Скорая помощь"),
    ("1007", "Bosh prokuratura", "Генпрокуратура"),
    ("1146", "Zo'ravonlikka uchragan ayollar", "Женщинам, пострадавшим от насилия"),
    ("1000", "Prezident Virtual qabulxonasi", "Виртуальная приёмная Президента"),
]

# Emoji shown before each quick number.
QUICK_EMOJI: dict[str, str] = {
    "112": "🚨",
    "102": "👮",
    "103": "🚑",
    "1007": "⚖️",
    "1146": "🛡",
    "1000": "🏛",
}
