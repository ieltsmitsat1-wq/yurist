"""Catalog rows that earlier versions of the bot seeded, kept so a refresh can tell them apart.

A row in the database that still matches one of these exactly (all fields) was never edited by an
admin, so the startup refresh may replace it with the current catalog. Do not edit by hand: append
the outgoing catalog here whenever DEFAULT_HELPLINES changes.
"""

# (category_uz, category_ru, organization_uz, organization_ru, phone_number,
#  description_uz, description_ru, order)
CatalogRow = tuple[str, str, str, str, str, str, str, int]

# Catalog of 14.12.2026 (PR #13), 7 categories, 36 rows.
CATALOG_2026_12_14: frozenset[CatalogRow] = frozenset({
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Yagona favqulodda xizmat', 'Единая служба экстренных вызовов', '112', "Yong'in, politsiya, tez yordam, gaz: bitta raqam", 'Пожар, полиция, скорая, газ: один номер', 1),
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Politsiya', 'Полиция', '102', 'Jinoyat yoki huquqbuzarlik haqida xabar', 'Сообщить о преступлении или правонарушении', 2),
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Tez tibbiy yordam', 'Скорая медицинская помощь', '103', 'Bepul, kecha-kunduz', 'Бесплатно, круглосуточно', 3),
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Gaz avariya xizmati', 'Аварийная газовая служба', '104', 'Gaz hidi yoki gaz avariyasi', 'Запах газа или авария', 4),
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Favqulodda vaziyatlar vazirligi', 'Министерство по чрезвычайным ситуациям', '1101 / 1050', 'Ishonch telefoni', 'Телефон доверия', 5),
    ('Favqulodda xizmatlar', 'Экстренные службы', 'Eshitish va nutqida muammosi borlar uchun dispetcherlik', 'Диспетчерская для людей с нарушениями слуха и речи', '+998 93 501-50-54', 'FVV xizmati', 'Служба МЧС', 6),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Ichki ishlar vazirligi', 'Министерство внутренних дел', '1102', 'IIV xodimlari ustidan shikoyat', 'Жалобы на действия сотрудников ОВД', 1),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Bosh prokuratura', 'Генеральная прокуратура', '1007 / +998 71 232-10-07', 'Qonun buzilishi, tergov ustidan shikoyat', 'Нарушения закона, жалобы на следствие', 2),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Korrupsiyaga qarshi kurashish agentligi', 'Агентство по противодействию коррупции', '+998 71 202-04-02 / 1253', "Korrupsiya haqida xabar. 1253 ishlamasa, shahar raqamiga qo'ng'iroq qiling", 'Сообщить о коррупции. Если 1253 не отвечает, звоните на городской номер', 3),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Davlat xavfsizlik xizmati', 'Служба государственной безопасности', '1520', 'Call-markaz', 'Колл-центр', 4),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Milliy gvardiya', 'Национальная гвардия', '1215', 'Kecha-kunduz, bepul', 'Круглосуточно, бесплатно', 5),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Mudofaa vazirligi', 'Министерство обороны', '1530', 'Call-markaz', 'Колл-центр', 6),
    ('Huquqni muhofaza organlari', 'Правоохранительные органы', 'Majburiy ijro byurosi', 'Бюро принудительного исполнения', '1107', 'Sud qarorlari ijrosi, aliment, qarzlar', 'Исполнение решений суда, алименты, долги', 7),
    ('Sud va huquqiy yordam', 'Суд и правовая помощь', 'Oliy sud', 'Верховный суд', '+998 71 207-97-37', 'Ishonch telefoni', 'Телефон доверия', 1),
    ('Sud va huquqiy yordam', 'Суд и правовая помощь', 'Adliya vazirligi', 'Министерство юстиции', '1008', 'Notarius, FHDYo, huquqiy maslahat', 'Нотариат, ЗАГС, правовая консультация', 2),
    ('Sud va huquqiy yordam', 'Суд и правовая помощь', "Inson huquqlari bo'yicha vakil (Ombudsman)", 'Уполномоченный по правам человека (Омбудсман)', '1096 / +998 71 200-10-96', "Huquqlaringiz buzilgan bo'lsa", 'Если нарушены ваши права', 3),
    ('Ayollar, bolalar, oila', 'Женщины, дети, семья', "Zo'ravonlikka uchragan ayollar uchun", 'Помощь женщинам, пострадавшим от насилия', '1146', 'Ijtimoiy himoya milliy agentligi. Odam savdosi qurbonlariga ham', 'Нацагентство социальной защиты. Также для жертв торговли людьми', 1),
    ('Ayollar, bolalar, oila', 'Женщины, дети, семья', "Bolaga nisbatan zo'ravonlik", 'Насилие в отношении ребёнка', '1246', 'Ijtimoiy himoya milliy agentligi (sinov rejimida)', 'Нацагентство социальной защиты (в тестовом режиме)', 2),
    ('Ayollar, bolalar, oila', 'Женщины, дети, семья', "Oilaviy zo'ravonlikdan jabrlanganlarga yordam", 'Помощь пострадавшим от домашнего насилия', '1259', 'Ichki ishlar vazirligi markazi', 'Центр МВД', 3),
    ('Ayollar, bolalar, oila', 'Женщины, дети, семья', 'Yoshlar ishlari agentligi', 'Агентство по делам молодёжи', '1093', 'Ishonch telefoni', 'Телефон доверия', 4),
    ('Davlat idoralari', 'Госорганы', 'Prezidentning Virtual qabulxonasi', 'Виртуальная приёмная Президента', '1000 / 0-800-210-00-00', 'Har qanday murojaat', 'Любые обращения', 1),
    ('Davlat idoralari', 'Госорганы', "Soliq qo'mitasi", 'Налоговый комитет', '1198 / +998 71 244-98-98', 'Soliq masalalari', 'Налоговые вопросы', 2),
    ('Davlat idoralari', 'Госорганы', "Bojxona qo'mitasi", 'Таможенный комитет', '1108', 'Bojxona va chegara', 'Таможня и граница', 3),
    ('Davlat idoralari', 'Госорганы', 'Migratsiya agentligi', 'Агентство миграции', '1282 / +998 71 200-00-61', 'Chet elda ishlash, migrantlar', 'Работа за рубежом, мигранты', 4),
    ('Davlat idoralari', 'Госорганы', 'Kadastr agentligi', 'Кадастровое агентство', '1097', 'Uy-joy va yer hujjatlari', 'Документы на жильё и землю', 5),
    ('Davlat idoralari', 'Госорганы', "Pensiya jamg'armasi", 'Пенсионный фонд', '1271', 'Pensiya masalalari', 'Пенсионные вопросы', 6),
    ('Davlat idoralari', 'Госорганы', 'Markaziy bank', 'Центральный банк', '+998 71 200-00-44 / 0-800-200-00-44', 'Banklar ustidan shikoyat. Du-Ju, 9:00-18:00', 'Жалобы на банки. Пн-Пт, 9:00-18:00', 7),
    ('Davlat idoralari', 'Госорганы', 'Raqamli texnologiyalar vazirligi', 'Министерство цифровых технологий', '1199', 'Aloqa, internet, davlat xizmatlari', 'Связь, интернет, госуслуги', 8),
    ('Davlat idoralari', 'Госорганы', "Ekologiya qo'mitasi", 'Комитет по экологии', '1157', 'Ekologik qoidabuzarliklar', 'Экологические нарушения', 9),
    ("Ish, biznes, iste'mol", 'Работа, бизнес, потребители', "Kambag'allikni qisqartirish va bandlik vazirligi", 'Министерство по сокращению бедности и занятости', '+998 71 200-06-00', 'Mehnat huquqlari, ish haqi, bandlik', 'Трудовые права, зарплата, занятость', 1),
    ("Ish, biznes, iste'mol", 'Работа, бизнес, потребители', "Raqobat qo'mitasi", 'Комитет по конкуренции', '1159', "Iste'molchi huquqlari, sifatsiz tovar", 'Права потребителей, некачественный товар', 2),
    ("Ish, biznes, iste'mol", 'Работа, бизнес, потребители', "Qurilish va uy-joy kommunal xo'jaligi vazirligi", 'Министерство строительства и ЖКХ', '1298', 'Kommunal xizmatlar, qurilish', 'Коммунальные услуги, строительство', 3),
    ("Ish, biznes, iste'mol", 'Работа, бизнес, потребители', 'Transport vazirligi', 'Министерство транспорта', '1167', 'Transport xizmatlari', 'Транспортные услуги', 4),
    ("Ish, biznes, iste'mol", 'Работа, бизнес, потребители', "Qishloq xo'jaligi vazirligi", 'Министерство сельского хозяйства', '1243', 'Fermerlar va dehqonlar', 'Фермеры и дехкане', 5),
    ("Ta'lim va sog'liq", 'Образование и здоровье', "Sog'liqni saqlash vazirligi", 'Министерство здравоохранения', '1003', 'Shifoxona va shifokorlar ustidan shikoyat', 'Жалобы на больницы и врачей', 1),
    ("Ta'lim va sog'liq", 'Образование и здоровье', "Ta'lim va ilm-fan vazirligi", 'Министерство образования и науки', '1006', "Maktab, oliy ta'lim", 'Школа, высшее образование', 2),
})

PREVIOUS_CATALOG_ROWS: frozenset[CatalogRow] = CATALOG_2026_12_14
