"""Catalogue for the «🤝 Ijtimoiy yordam» section: state help for women and girls, and for youth.

Every entry is written from an official page (lex.uz or gov.uz) and keeps its link, so clients
can check the details themselves. Amounts are copied as the source states them; those set in
BHM (bazaviy hisoblash miqdori) stay in BHM because its value changes over time.

To update: edit the entries below and move ``CHECKED_ON`` to the day the sources were re-read.
"""

from dataclasses import dataclass

CHECKED_ON = "14.12.2026"


@dataclass(frozen=True)
class HelpProgram:
    """One help option: who can get it, what it gives, how to apply and the official source."""

    title: dict[str, str]
    who: dict[str, str]
    gives: dict[str, tuple[str, ...]]
    how: dict[str, str]
    basis: dict[str, str]
    source_url: str


@dataclass(frozen=True)
class HelpGroup:
    """A group of programs shown as one button (e.g. women and girls)."""

    key: str
    title: dict[str, str]
    intro: dict[str, str]
    programs: tuple[HelpProgram, ...]


WOMEN = HelpGroup(
    key="women",
    title={"uz": "👩 Xotin-qizlar uchun", "ru": "👩 Для женщин и девушек"},
    intro={
        "uz": "Xotin-qizlar uchun davlat yordami va himoya imkoniyatlari. 30 yoshgacha bo'lgan qizlar "
        "«Yoshlar uchun» bo'limidagi «Yoshlar daftari»ni ham ko'rib chiqsin.",
        "ru": "Государственная помощь и защита для женщин. Девушкам до 30 лет стоит также посмотреть "
        "«Тетрадь молодёжи» в разделе «Для молодёжи».",
    },
    programs=(
        HelpProgram(
            title={"uz": "«Ayollar daftari» yordami", "ru": "Помощь по «Тетради женщин» («Ayollar daftari»)"},
            who={
                "uz": "30 yoshdan oshgan, ish, tadbirkorlik, uy-joy, davolanish yoki huquqiy yordamga muhtoj "
                "xotin-qizlar. Ayrim yordam turlari ijtimoiy reestrdagi yoki kambag'allik xavfi bor oilalar uchun.",
                "ru": "Женщины старше 30 лет, которым нужна помощь с работой, бизнесом, жильём, лечением или "
                "правовыми вопросами. Часть видов помощи — для семей из социального реестра или под риском бедности.",
            },
            gives={
                "uz": (
                    "jarrohliksiz davolanish — 22 mln so'mgacha",
                    "tibbiy tekshiruv (diagnostika) — 4,4 mln so'mgacha",
                    "uy-joyni ta'mirlash — 22 mln so'mgacha",
                    "ijara haqining 50 foizini qoplash (oylik chegara bilan)",
                    "oliy ta'lim kontraktining 50 foizigacha, 22 mln so'mdan oshmagan qismi",
                    "«Eng yaxshi ijtimoiy loyihalar» granti — 26,4 mln so'mgacha",
                    ("issiqxona, ko'chat va em-xashak, chorva va parrandachilik, uy hunarmandchiligi uskunalari "
                    "kabi yo'nalishlarda yordam"),
                ),
                "ru": (
                    "лечение без операции — до 22 млн сумов",
                    "медицинское обследование (диагностика) — до 4,4 млн сумов",
                    "ремонт жилья — до 22 млн сумов",
                    "компенсация 50% арендной платы (с месячным лимитом)",
                    "до 50% контракта за высшее образование, но не более 22 млн сумов",
                    "грант «Лучшие социальные проекты» — до 26,4 млн сумов",
                    ("помощь по направлениям: теплица, саженцы и корма, животноводство и птицеводство, "
                    "оборудование для надомного ремесла"),
                ),
            },
            how={
                "uz": "Mahallangizdagi «mahalla yettiligi»ga yoki «Inson» ijtimoiy xizmatlar markaziga murojaat "
                "qiling. Ro'yxat har yili yanvarda uyma-uy o'rganish orqali ham tuziladi.",
                "ru": "Обратитесь в «махаллинскую семёрку» (mahalla yettiligi) своей махалли или в центр "
                "социальных услуг «Inson». Списки также составляются ежегодно в январе при обходе домов.",
            },
            basis={
                "uz": "VMning 31.03.2022 yildagi 145-son qarori (2026-yil 12-maydagi 239-son qaror bilan "
                "o'zgartirilgan). Summalar Oila va xotin-qizlar qo'mitasining 05.11.2026 dagi xabaridan.",
                "ru": "Постановление КМ № 145 от 31.03.2022 (с изменениями от 12.05.2026 № 239). Суммы — из "
                "сообщения Комитета по делам семьи и женщин от 05.11.2026.",
            },
            source_url="https://gov.uz/oz/wcu/news/view/243643",
        ),
        HelpProgram(
            title={"uz": "Tazyiq va zo'ravonlikdan himoya", "ru": "Защита от притеснения и насилия"},
            who={
                "uz": "Oilada yoki boshqa joyda tazyiq va zo'ravonlikka uchragan xotin-qizlar.",
                "ru": "Женщины, пострадавшие от притеснения и насилия в семье или вне её.",
            },
            gives={
                "uz": (
                    "1146 — bepul ishonch telefoni (moddiy, ma'naviy, tibbiy va psixologik yordam)",
                    "ichki ishlar organlari beradigan himoya orderi",
                    "maxsus markazlarda bepul huquqiy maslahat, psixologik, ijtimoiy va tibbiy yordam",
                    "sudda moddiy va ma'naviy zararni undirish da'volarida davlat bojidan ozodlik",
                ),
                "ru": (
                    "1146 — бесплатный телефон доверия (материальная, моральная, медицинская и психологическая помощь)",
                    "охранный ордер (himoya orderi), который выдают органы внутренних дел",
                    ("бесплатная юридическая консультация, психологическая, социальная и медицинская помощь "
                    "в специальных центрах"),
                    "освобождение от госпошлины по искам о возмещении материального и морального вреда",
                ),
            },
            how={
                "uz": "Xavf hozir bo'lsa — 102 ga qo'ng'iroq qiling. Himoya orderi uchun ichki ishlar organiga "
                "murojaat qiling. Maslahat uchun — 1146.",
                "ru": "Если опасность сейчас — звоните 102. За охранным ордером обратитесь в органы внутренних "
                "дел. За консультацией — 1146.",
            },
            basis={
                "uz": "«Xotin-qizlarni tazyiq va zo'ravonlikdan himoya qilish to'g'risida»gi Qonun.",
                "ru": "Закон «О защите женщин от притеснения и насилия».",
            },
            source_url="https://gov.uz/oz/advice/589/document/2348",
        ),
        HelpProgram(
            title={
                "uz": "Ayollarni reabilitatsiya qilish va moslashtirish markazi",
                "ru": "Центр реабилитации и адаптации женщин",
            },
            who={
                "uz": "Zo'ravonlikdan jabrlangan xotin-qizlar va ularning voyaga yetmagan farzandlari, o'z joniga "
                "qasd qilish xavfi bor xotin-qizlar.",
                "ru": "Женщины, пострадавшие от насилия, и их несовершеннолетние дети; женщины в группе риска "
                "суицида.",
            },
            gives={
                "uz": (
                    "shoshilinch tibbiy, psixologik, ijtimoiy, pedagogik va huquqiy yordam",
                    "yordam anonim tarzda ko'rsatiladi",
                ),
                "ru": (
                    "срочная медицинская, психологическая, социальная, педагогическая и юридическая помощь",
                    "помощь оказывается анонимно",
                ),
            },
            how={
                "uz": "Rasmiy sahifada markaz manzili va telefoni ko'rsatilmagan. Yo'naltirish uchun 1146 "
                "ishonch telefoniga yoki mahallangizga murojaat qiling.",
                "ru": "На официальной странице адрес и телефон центра не указаны. Для направления позвоните "
                "на телефон доверия 1146 или обратитесь в махаллю.",
            },
            basis={
                "uz": "Prezidentning 19.05.2021 yildagi PQ-5116-son qarori.",
                "ru": "Постановление Президента ПП-5116 от 19.05.2021.",
            },
            source_url="https://gov.uz/oz/advice/589/document/2386",
        ),
    ),
)

YOUTH = HelpGroup(
    key="youth",
    title={"uz": "🧑‍🎓 Yoshlar uchun", "ru": "🧑‍🎓 Для молодёжи"},
    intro={
        "uz": "Yoshlar uchun davlat yordami: o'qish, kasb, ijara va tadbirkorlik. Summalar BHMda "
        "(bazaviy hisoblash miqdori) berilgan.",
        "ru": "Господдержка молодёжи: учёба, профессия, аренда и бизнес. Суммы указаны в БРВ "
        "(базовая расчётная величина).",
    },
    programs=(
        HelpProgram(
            title={"uz": "«Yoshlar daftari» ijtimoiy yordami", "ru": "Соцпомощь по «Тетради молодёжи»"},
            who={
                "uz": "Kambag'al oilalar reyestridagi oilalarning yoshlari (asosan 30 yoshgacha). 2026-yil "
                "1-fevraldan yordam ijtimoiy shartnoma asosida beriladi.",
                "ru": "Молодёжь из семей, включённых в реестр бедных семей (в основном до 30 лет). С 1 февраля "
                "2026 года помощь даётся по социальному контракту.",
            },
            gives={
                "uz": (
                    "kunduzgi kasbiy, bakalavr yoki magistratura kontraktining 50 foizigacha, o'quv yiliga 50 BHMgacha",
                    "A, B, D, DE toifali haydovchilik kursi — bir martalik 8 BHMgacha",
                    ("yosh oilalarga ijara haqining 50 foizi, 12 oygacha: oyiga 2 BHMgacha (Toshkent, Nukus va "
                    "viloyat markazlarida 3 BHMgacha)"),
                    "tadbirkorlik, kasb, IT va chet tili kurslari (14–30 yosh) — oyiga 4 BHMgacha, 6 oygacha",
                    "fan, sport, san'at to'garaklari — oyiga 1 BHMgacha, 6 oygacha",
                ),
                "ru": (
                    "до 50% контракта очного профобразования, бакалавриата или магистратуры, до 50 БРВ в учебный год",
                    "курсы вождения категорий A, B, D, DE — единовременно до 8 БРВ",
                    ("молодым семьям 50% арендной платы до 12 месяцев: до 2 БРВ в месяц (в Ташкенте, Нукусе и "
                    "областных центрах до 3 БРВ)"),
                    ("курсы предпринимательства, профессий, IT и иностранных языков (14–30 лет) — до 4 БРВ в месяц, "
                    "до 6 месяцев"),
                    "кружки по науке, спорту и искусству — до 1 БРВ в месяц, до 6 месяцев",
                ),
            },
            how={
                "uz": "Mahallangizdagi yoshlar yetakchisiga murojaat qiling. Ijtimoiy shartnoma Yoshlar yagona "
                "elektron platformasida tuziladi (18 yoshgacha — ota-ona yoki vasiy orqali). Shartlar: uzluksiz "
                "o'qish, yaxshi o'zlashtirish, volontyorlik va boshqalar; bajarilmasa yordam kamaytiriladi yoki "
                "to'xtatiladi.",
                "ru": "Обратитесь к молодёжному лидеру своей махалли. Соцконтракт оформляется на Единой электронной "
                "платформе молодёжи (до 18 лет — через родителя или опекуна). Условия: непрерывная учёба, хорошая "
                "успеваемость, волонтёрство и др.; при невыполнении помощь уменьшают или приостанавливают.",
            },
            basis={
                "uz": "Prezidentning 20.11.2025 yildagi PF-222-son farmoni.",
                "ru": "Указ Президента УП-222 от 20.11.2025.",
            },
            source_url="https://lex.uz/docs/7850416",
        ),
        HelpProgram(
            title={"uz": "Yosh tadbirkorlarga kredit va imtiyozlar", "ru": "Кредиты и льготы молодым предпринимателям"},
            who={
                "uz": "Biznes boshlayotgan yoshlar, kasbiy ustaxona ochmoqchi bo'lganlar va yoshlar boshqaradigan "
                "yangi fermer xo'jaliklari.",
                "ru": "Молодёжь, которая открывает бизнес или профессиональную мастерскую, и новые фермерские "
                "хозяйства под руководством молодёжи.",
            },
            gives={
                "uz": (
                    ("«Yangi avlod tadbirkorlari» sertifikati egalariga 500 BHMgacha kredit: foizi Markaziy bank "
                    "asosiy stavkasining 50 foizi, 6 oy imtiyozli davr, 3 yilgacha (mablag' doirasida)"),
                    ("tuman va shaharda kasbiy ustaxona-laboratoriya ochuvchilarga 1 200 BHMgacha foizsiz kredit, "
                    "6 oy imtiyozli davr, 3 yilgacha"),
                    ("2026-yil 1-avgustdan yoshlar boshqaradigan yangi fermer xo'jaliklariga 2 yil bepul "
                    "buxgalteriya xizmati (a'zolik badali to'langanda)"),
                ),
                "ru": (
                    ("держателям сертификата «Предприниматели нового поколения» — кредит до 500 БРВ под 50% основной "
                    "ставки ЦБ, 6 месяцев льготного периода, до 3 лет (в пределах средств)"),
                    ("открывающим профмастерскую-лабораторию в районе или городе — беспроцентный кредит до 1 200 БРВ, "
                    "6 месяцев льготного периода, до 3 лет"),
                    ("с 1 августа 2026 года новым фермерским хозяйствам под руководством молодёжи — 2 года бесплатной "
                    "бухгалтерии (при уплате членских взносов)"),
                ),
            },
            how={
                "uz": "Yoshlar ishlari agentligining tuman bo'limiga yoki mahalladagi yoshlar yetakchisiga murojaat "
                "qiling. Savollar uchun — 1093 ishonch telefoni.",
                "ru": "Обратитесь в районное подразделение Агентства по делам молодёжи или к молодёжному лидеру "
                "махалли. Вопросы — по телефону доверия 1093.",
            },
            basis={
                "uz": "Prezidentning 20.04.2026 yildagi PQ-148-son qarori.",
                "ru": "Постановление Президента ПП-148 от 20.04.2026.",
            },
            source_url="https://lex.uz/docs/-8154679",
        ),
        HelpProgram(
            title={"uz": "Yoshlar ishlari agentligi ishonch telefoni", "ru": "Телефон доверия Агентства по делам молодёжи"},
            who={
                "uz": "Yordam, imkoniyatlar yoki huquqlari buzilgani bo'yicha savoli bor yoshlar.",
                "ru": "Молодёжь с вопросами о помощи, возможностях или нарушении своих прав.",
            },
            gives={
                "uz": ("1093 — Yoshlar ishlari agentligi ishonch telefoni",),
                "ru": ("1093 — телефон доверия Агентства по делам молодёжи",),
            },
            how={
                "uz": "1093 raqamiga qo'ng'iroq qiling yoki agentlikning rasmiy sahifasi orqali murojaat yuboring.",
                "ru": "Позвоните на 1093 или отправьте обращение через официальную страницу агентства.",
            },
            basis={"uz": "Yoshlar ishlari agentligining rasmiy sahifasi.", "ru": "Официальная страница Агентства."},
            source_url="https://gov.uz/oz/yoshlar",
        ),
    ),
)

GROUPS: tuple[HelpGroup, ...] = (WOMEN, YOUTH)
