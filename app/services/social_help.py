"""Catalogue for the «🤝 Ijtimoiy yordam» section: state help for women, youth, low-income families,
people with disabilities, the elderly and the unemployed.

Every entry is written from official pages (lex.uz or gov.uz) and lists each of them as a source,
so clients can check every detail themselves. Amounts are copied as the source states them; those set in
BHM (bazaviy hisoblash miqdori) stay in BHM because its value changes over time.

To update: edit the entries below and move ``CHECKED_ON`` to the day the sources were re-read.
"""

from dataclasses import dataclass

CHECKED_ON = "14.12.2026"


@dataclass(frozen=True)
class Source:
    """An official page a card's facts come from, with what was taken from it."""

    label: dict[str, str]
    url: str


@dataclass(frozen=True)
class HelpProgram:
    """One help option: who can get it, what it gives, how to apply and the official source."""

    title: dict[str, str]
    who: dict[str, str]
    gives: dict[str, tuple[str, ...]]
    how: dict[str, str]
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class HelpGroup:
    """A group of programs shown as one button (e.g. women and girls)."""

    key: str
    title: dict[str, str]
    intro: dict[str, str]
    programs: tuple[HelpProgram, ...]
    sources: tuple[Source, ...] = ()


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
            sources=(
                Source(
                    {"uz": "VMning 31.03.2022 yildagi 145-son qarori — «Ayollar daftari» tartibi, kimga va qanday murojaat", "ru": "Постановление КМ № 145 от 31.03.2022 — порядок «Тетради женщин», кому и как обращаться"},
                    "https://lex.uz/acts/-5932671",
                ),
                Source(
                    {"uz": "VMning 12.05.2026 yildagi 239-son qarori — 145-son qarorga o'zgartishlar", "ru": "Постановление КМ № 239 от 12.05.2026 — изменения в постановление № 145"},
                    "https://lex.uz/docs/8189870",
                ),
                Source(
                    {"uz": "Xotin-qizlar qo'mitasi, 05.11.2026 — yordam miqdorlari va yo'nalishlari", "ru": "Комитет по делам женщин, 05.11.2026 — суммы и направления помощи"},
                    "https://gov.uz/oz/wcu/news/view/243643",
                ),
            ),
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
            sources=(
                Source(
                    {"uz": "O'RQ-561-son Qonun (02.09.2019) — himoya orderi va himoya choralari", "ru": "Закон № ЗРУ-561 от 02.09.2019 — охранный ордер и меры защиты"},
                    "https://lex.uz/docs/-4494709",
                ),
                Source(
                    {"uz": "gov.uz qo'llanmasi — 1146 ishonch telefoni, bepul yordam, davlat boji", "ru": "Справочник gov.uz — телефон 1146, бесплатная помощь, госпошлина"},
                    "https://gov.uz/oz/advice/589/document/2348",
                ),
            ),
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
            sources=(
                Source(
                    {"uz": "PQ-5116-son qaror (19.05.2021) — reabilitatsiya markazlari tashkil etilgan", "ru": "Постановление № ПП-5116 от 19.05.2021 — создание центров реабилитации"},
                    "https://lex.uz/docs/-5426644",
                ),
                Source(
                    {"uz": "gov.uz qo'llanmasi — markaz kimga va qanday yordam beradi", "ru": "Справочник gov.uz — кому и как помогает центр"},
                    "https://gov.uz/oz/advice/589/document/2386",
                ),
            ),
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
            sources=(
                Source(
                    {"uz": "PF-222-son farmon (20.11.2025) — barcha yordam turlari, miqdorlar va murojaat tartibi", "ru": "Указ № УП-222 от 20.11.2025 — все виды помощи, суммы и порядок обращения"},
                    "https://lex.uz/docs/7850416",
                ),
            ),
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
            sources=(
                Source(
                    {"uz": "PQ-148-son qaror (20.04.2026) — kreditlar va buxgalteriya xizmati", "ru": "Постановление № ПП-148 от 20.04.2026 — кредиты и бухгалтерские услуги"},
                    "https://lex.uz/docs/-8154679",
                ),
            ),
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
            sources=(
                Source(
                    {"uz": "Yoshlar ishlari agentligining gov.uz sahifasi — 1093 raqami", "ru": "Страница Агентства по делам молодёжи на gov.uz — номер 1093"},
                    "https://gov.uz/oz/yoshlar",
                ),
            ),
        ),
    ),
)

FAMILIES = HelpGroup(
    key="families",
    title={"uz": "👨‍👩‍👧 Kam ta'minlangan oilalar", "ru": "👨‍👩‍👧 Малообеспеченные семьи"},
    intro={
        "uz": "2026-yil 1-fevraldan kam ta'minlangan oilalarga yordam yagona «Ijtimoiy reyestr» orqali "
        "beriladi. Avval reyestrga kiring, keyin nafaqa va boshqa yordam shu asosda tayinlanadi.",
        "ru": "С 1 февраля 2026 года помощь малообеспеченным семьям оказывается через единый «Социальный "
        "реестр». Сначала семью включают в реестр, затем по нему назначают пособия и другую помощь.",
    },
    sources=(
        Source(
            {"uz": "PF-258-son farmon (26.12.2025)", "ru": "Указ № УП-258 от 26.12.2025"},
            "https://lex.uz/docs/-7952180",
        ),
    ),
    programs=(
        HelpProgram(
            title={"uz": "«Ijtimoiy reyestr»ga kirish", "ru": "Включение в «Социальный реестр»"},
            who={
                "uz": "Har bir a'zoga to'g'ri keladigan o'rtacha daromadi minimal iste'mol xarajatlarining "
                "1,5 baravaridan kam bo'lgan oilalar. Reyestrda uch toifa bor: «davlat ta'minotidagi oila» "
                "(a'zolari mehnatga layoqatsiz yoki cheklangan), «kambag'al oila» (a'zolari ishlay oladi) va "
                "«kambag'allik chegarasidagi oila» (daromad 1–1,5 baravar).",
                "ru": "Семьи, у которых средний доход на одного члена меньше 1,5 минимальных потребительских "
                "расходов. В реестре три категории: «семья на государственном обеспечении» (члены "
                "нетрудоспособны или ограниченно трудоспособны), «бедная семья» (члены могут работать) и "
                "«семья на черте бедности» (доход от 1 до 1,5 минимальных расходов).",
            },
            gives={
                "uz": (
                    "bolalar nafaqasi yoki moddiy yordam (keyingi kartochkada)",
                    "«davlat ta'minotidagi oila»ga: 7–10 kVt quyosh paneli uchun 100 BHMgacha subsidiya",
                    ("«davlat ta'minotidagi oila»ga: 75 BHMgacha oilaviy tadbirkorlik krediti, 4 yilgacha, "
                    "1 yil imtiyozli davr bilan, foizi davlat byudjetidan qoplanadi"),
                    "rad javobidan tuman apellyatsiya kengashiga shikoyat qilish huquqi",
                ),
                "ru": (
                    "детское пособие или материальная помощь (см. следующую карточку)",
                    "«семье на государственном обеспечении»: субсидия до 100 БРВ на солнечную панель 7–10 кВт",
                    ("«семье на государственном обеспечении»: кредит на семейное предпринимательство до 75 БРВ, "
                    "до 4 лет, с льготным периодом 1 год, проценты покрывает госбюджет"),
                    "право обжаловать отказ в районном апелляционном совете",
                ),
            },
            how={
                "uz": "Mahalladagi ijtimoiy xodimga, «Inson» ijtimoiy xizmatlar markaziga yoki davlat xizmatlari "
                "markaziga murojaat qiling. Ariza my.gov.uz yoki «Ijtimoiy karta» ilovasi orqali ham beriladi. "
                "Bir oila oyiga bir marta ariza bera oladi.",
                "ru": "Обратитесь к социальному работнику махалли, в центр социальных услуг «Inson» или в центр "
                "госуслуг. Заявление можно подать и через my.gov.uz или приложение «Ijtimoiy karta». "
                "Одна семья может подать одно заявление в месяц.",
            },
            sources=(
                Source(
                    {"uz": "PF-258-son farmon (26.12.2025) — reyestr toifalari va «davlat ta'minotidagi oila» uchun yordam", "ru": "Указ № УП-258 от 26.12.2025 — категории реестра и помощь «семье на государственном обеспечении»"},
                    "https://lex.uz/docs/-7952180",
                ),
                Source(
                    {"uz": "VMning 29.01.2026 yildagi 35-son qarori — ariza berish tartibi va muddatlari", "ru": "Постановление КМ № 35 от 29.01.2026 — порядок и сроки подачи заявления"},
                    "https://lex.uz/docs/-8027513",
                ),
            ),
        ),
        HelpProgram(
            title={"uz": "Bolalar nafaqasi va moddiy yordam", "ru": "Детское пособие и материальная помощь"},
            who={
                "uz": "«Ijtimoiy reyestr»ga kiritilgan oilalar. Oilaga bolalar nafaqasi yoki moddiy yordam "
                "tayinlanadi.",
                "ru": "Семьи, включённые в «Социальный реестр». Семье назначается детское пособие или "
                "материальная помощь.",
            },
            gives={
                "uz": (
                    "3 yoshgacha bitta bola uchun — oyiga 386 000 so'm",
                    "3 yoshdan 18 yoshgacha bitta bola uchun — oyiga 295 000 so'm",
                    "ikkinchi bola uchun qo'shimcha — 177 000 so'm",
                    "uchinchi va keyingi har bir bola uchun qo'shimcha — 118 000 so'm",
                    "moddiy yordam — oyiga 450 000 so'm",
                    ("«kambag'al oila»ga 6 oyga tayinlanadi, mehnatga layoqatli a'zolar rasmiy ishlashi sharti "
                    "bilan; shart bajarilmasa to'lov to'xtaydi"),
                    "«davlat ta'minotidagi oila»ga ish shartisiz, toifada turguncha to'lanadi",
                    "«kambag'allik chegarasidagi oila»ga 6 oy, daromadga qarab miqdorning 75 yoki 50 foizi",
                ),
                "ru": (
                    "на одного ребёнка до 3 лет — 386 000 сумов в месяц",
                    "на одного ребёнка от 3 до 18 лет — 295 000 сумов в месяц",
                    "доплата за второго ребёнка — 177 000 сумов",
                    "доплата за третьего и каждого следующего ребёнка — 118 000 сумов",
                    "материальная помощь — 450 000 сумов в месяц",
                    ("«бедной семье» — на 6 месяцев при условии официальной работы трудоспособных членов; "
                    "если условие не выполнено, выплата прекращается"),
                    "«семье на государственном обеспечении» — без условия о работе, пока семья в этой категории",
                    "«семье на черте бедности» — 6 месяцев, 75% или 50% суммы в зависимости от дохода",
                ),
            },
            how={
                "uz": "Oila «Ijtimoiy reyestr»ga kiritilgach nafaqa toifaga qarab tayinlanadi. Savol bo'lsa, "
                "mahalladagi ijtimoiy xodimga yoki «Inson» markaziga murojaat qiling.",
                "ru": "После включения семьи в «Социальный реестр» пособие назначается по категории. С вопросами "
                "обращайтесь к социальному работнику махалли или в центр «Inson».",
            },
            sources=(
                Source(
                    {"uz": "PF-115-son farmon (23.06.2026) — 01.07.2026 dan nafaqa va moddiy yordam miqdorlari", "ru": "Указ № УП-115 от 23.06.2026 — суммы пособия и материальной помощи с 01.07.2026"},
                    "https://lex.uz/docs/-8283656",
                ),
                Source(
                    {"uz": "PF-258-son farmon (26.12.2025) — toifalar bo'yicha to'lash muddati va shartlari", "ru": "Указ № УП-258 от 26.12.2025 — сроки и условия выплаты по категориям"},
                    "https://lex.uz/docs/-7952180",
                ),
            ),
        ),
    ),
)


DISABILITY = HelpGroup(
    key="disability",
    title={"uz": "♿ Nogironlik va keksalik", "ru": "♿ Инвалидность и пожилой возраст"},
    intro={
        "uz": "Nogironligi bor shaxslar, ularning oilalari va mehnat stajisiz qolgan keksalar uchun yordam.",
        "ru": "Помощь людям с инвалидностью, их семьям и пожилым людям без трудового стажа.",
    },
    programs=(
        HelpProgram(
            title={"uz": "Nogironligi bor shaxslar uchun imtiyozlar", "ru": "Льготы для людей с инвалидностью"},
            who={
                "uz": "Nogironligi belgilangan shaxslar va nogironligi bor bolalarning ota-onalari (vasiylari).",
                "ru": "Лица с установленной инвалидностью и родители (опекуны) детей с инвалидностью.",
            },
            gives={
                "uz": (
                    "protez-ortopediya buyumlari va reabilitatsiya vositalari bepul",
                    "sanatoriyga bepul yo'llanma",
                    "I–II guruh va 16 yoshgacha nogironligi bor bolaning ota-onasiga bepul to'xtash joyi",
                    "soliq imtiyozlari",
                    "oliy ta'limga qabulda 2 foizlik kvota va bepul kirish testi",
                    "I–II guruhdagi talabalarga stipendiya",
                    "I–II guruhga haftasiga 36 soatgacha ish vaqti va 30 kunlik ta'til",
                    "parvarish qiluvchi vasiyga nafaqa",
                ),
                "ru": (
                    "бесплатные протезно-ортопедические изделия и средства реабилитации",
                    "бесплатная путёвка в санаторий",
                    "бесплатная парковка для I–II группы и родителей детей с инвалидностью до 16 лет",
                    "налоговые льготы",
                    "квота 2% при поступлении в вуз и бесплатный вступительный тест",
                    "стипендия студентам I–II группы",
                    "рабочая неделя до 36 часов и отпуск 30 дней для I–II группы",
                    "пособие опекуну, осуществляющему уход",
                ),
            },
            how={
                "uz": "Protez, reabilitatsiya vositasi va sanatoriy uchun Ijtimoiy himoya milliy agentligining "
                "tumandagi bo'limiga yoki «Inson» markaziga murojaat qiling. Har bir imtiyoz shartlarini "
                "manba sahifasida tekshiring.",
                "ru": "За протезами, средствами реабилитации и путёвкой обращайтесь в районное отделение "
                "Национального агентства социальной защиты или в центр «Inson». Условия каждой льготы "
                "проверьте на странице источника.",
            },
            sources=(
                Source(
                    {"uz": "O'RQ-641-son Qonun (15.10.2020) — nogironligi bo'lgan shaxslarning huquqlari", "ru": "Закон № ЗРУ-641 от 15.10.2020 — права лиц с инвалидностью"},
                    "https://lex.uz/docs/-5049511",
                ),
                Source(
                    {"uz": "gov.uz qo'llanmasi — imtiyozlar ro'yxati", "ru": "Справочник gov.uz — перечень льгот"},
                    "https://gov.uz/oz/advice/590/document/3125",
                ),
            ),
        ),
        HelpProgram(
            title={"uz": "Mehnat stajisiz qolganlarga nafaqa", "ru": "Пособия людям без трудового стажа"},
            who={
                "uz": "Pensiya olish uchun yetarli mehnat staji bo'lmagan shaxslar.",
                "ru": "Люди, у которых нет трудового стажа, достаточного для пенсии.",
            },
            gives={
                "uz": (
                    ("yoshga doir nafaqa: erkaklar 65 yoshdan, ayollar 60 yoshdan, bolaligidan nogironligi bor "
                    "farzandning onasi 55 yoshdan"),
                    "I va II guruh nogironligi bo'yicha nafaqa",
                    "18 yoshgacha nogironligi bor bolani parvarish qilish uchun nafaqa",
                    "boquvchisini yo'qotganlik nafaqasi (vafotdan keyin 6 oy ichida murojaat qilinadi)",
                ),
                "ru": (
                    ("пособие по возрасту: мужчинам с 65 лет, женщинам с 60 лет, матерям детей с инвалидностью "
                    "с детства — с 55 лет"),
                    "пособие по инвалидности I и II группы",
                    "пособие по уходу за ребёнком с инвалидностью до 18 лет",
                    "пособие по потере кормильца (обратиться в течение 6 месяцев после смерти)",
                ),
            },
            how={
                "uz": "Davlat xizmatlari markaziga yoki my.gov.uz orqali ariza bering, uni «Inson» markazi ko'rib "
                "chiqadi. Manba sahifasida miqdorlar ko'rsatilmagan, ularni «Inson» markazidan aniqlang. Rad "
                "javobi ustidan sudga shikoyat qilish mumkin.",
                "ru": "Подайте заявление в центр госуслуг или через my.gov.uz, его рассмотрит центр «Inson». "
                "На странице источника суммы не указаны, уточните их в центре «Inson». Отказ можно обжаловать "
                "в суде.",
            },
            sources=(
                Source(
                    {"uz": "VMning 23.03.2023 yildagi 119-son qarori — nafaqa turlari va tayinlash tartibi", "ru": "Постановление КМ № 119 от 23.03.2023 — виды пособий и порядок назначения"},
                    "https://lex.uz/docs/6411319",
                ),
                Source(
                    {"uz": "gov.uz qo'llanmasi — yosh chegaralari, murojaat va shikoyat", "ru": "Справочник gov.uz — возрастные пороги, обращение и обжалование"},
                    "https://gov.uz/oz/advice/64/document/1884",
                ),
            ),
        ),
    ),
)


UNEMPLOYED = HelpGroup(
    key="unemployed",
    title={"uz": "💼 Ishsizlar uchun", "ru": "💼 Для безработных"},
    intro={
        "uz": "Ishini yo'qotganlar va ish qidirayotganlar uchun davlat yordami.",
        "ru": "Государственная помощь потерявшим работу и ищущим её.",
    },
    programs=(
        HelpProgram(
            title={"uz": "Ishsizlik nafaqasi", "ru": "Пособие по безработице"},
            who={
                "uz": "Mehnat organida ishsiz deb rasman tan olingan shaxslar.",
                "ru": "Люди, официально признанные безработными в органе по труду.",
            },
            gives={
                "uz": (
                    ("so'nggi 12 oyda ishini yo'qotganlarga — o'rtacha ish haqining 50 foizi, eng kam ish "
                    "haqidan kam va respublika o'rtacha ish haqidan ko'p emas"),
                    "1 yildan ortiq tanaffusdan keyin ish qidirayotganlarga — eng kam ish haqi miqdorida",
                    "birinchi marta ish qidirayotganlarga — eng kam ish haqining kamida 75 foizi",
                    "12 oy ichida ko'pi bilan 26 hafta to'lanadi, soliq solinmaydi",
                    "kasbga o'qish davrida stipendiya",
                ),
                "ru": (
                    ("потерявшим работу за последние 12 месяцев — 50% средней зарплаты, не меньше минимальной "
                    "и не больше средней по республике"),
                    "ищущим работу после перерыва более 1 года — в размере минимальной зарплаты",
                    "впервые ищущим работу — не менее 75% минимальной зарплаты",
                    "выплачивается не более 26 недель в течение 12 месяцев, налогом не облагается",
                    "стипендия на время профессионального обучения",
                ),
            },
            how={
                "uz": "Yashash joyingizdagi tuman (shahar) mehnat organiga murojaat qilib, ishsiz sifatida "
                "ro'yxatdan o'ting. Nafaqa olayotganda kamida ikki haftada bir marta u yerga kelish kerak.",
                "ru": "Обратитесь в районный (городской) орган по труду по месту жительства и встаньте на учёт "
                "как безработный. Пока получаете пособие, нужно приходить туда не реже раза в две недели.",
            },
            sources=(
                Source(
                    {"uz": "O'RQ-642-son «Aholi bandligi to'g'risida»gi Qonun (20.10.2020), 51–58-moddalar", "ru": "Закон № ЗРУ-642 «О занятости населения» от 20.10.2020, статьи 51–58"},
                    "https://lex.uz/docs/5055690",
                ),
                Source(
                    {"uz": "gov.uz qo'llanmasi — miqdorlar, muddat va ro'yxatdan o'tish", "ru": "Справочник gov.uz — суммы, сроки и постановка на учёт"},
                    "https://gov.uz/oz/advice/554/document/2202",
                ),
            ),
        ),
    ),
)


GROUPS: tuple[HelpGroup, ...] = (WOMEN, YOUTH, FAMILIES, DISABILITY, UNEMPLOYED)
