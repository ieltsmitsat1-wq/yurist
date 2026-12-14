"""Terms of use and personal data consent texts shown before the bot can be used.

Draft wording; it must be checked by a lawyer before launch. Changing the substance of the
terms means raising ``TERMS_VERSION`` in ``app.services.consent_service``: everyone is then
asked to accept the new version on their next message.
"""

LANGS: tuple[str, ...] = ("uz", "ru")

# Short notice with the buttons. Kept well under Telegram's 4096-character limit.
PROMPT: dict[str, str] = {
    "uz": (
        "📜 <b>Foydalanish shartlari va shaxsiy ma'lumotlarga rozilik</b>\n\n"
        "Botdan foydalanish uchun quyidagilarga roziligingiz kerak:\n\n"
        "• Bot ismingiz, Telegram ID'ingiz, telefon raqamingiz, tanlagan tilingiz va hududingizni, "
        "yozgan va ovozli xabarlaringizni hamda yuborgan hujjat va rasmlaringizni saqlaydi va "
        "qayta ishlaydi.\n"
        "• Maqsad: savolingizga huquqiy ma'lumot berish, hujjat tayyorlash, huquqshunos bilan "
        "bog'lash, xizmat va to'lovlarni bajarish.\n"
        "• Savollaringiz javob tayyorlash uchun sun'iy intellekt xizmatlariga (Google, OpenAI, "
        "Anthropic) yuboriladi; pasport, JShShIR, telefon va karta raqamlari ulardan oldin "
        "yashiriladi. To'lovlar to'lov xizmati orqali o'tadi. Ba'zi xizmatlar serverlari "
        "O'zbekistondan tashqarida joylashgan.\n"
        "• Bot javoblari umumiy huquqiy ma'lumot bo'lib, advokat maslahati o'rnini bosmaydi.\n"
        "• Roziligingizni istalgan vaqtda /rozilik buyrug'i orqali qaytarib olishingiz mumkin.\n\n"
        "To'liq matnni «📄 To'liq shartlar» tugmasi orqali o'qing. "
        "«✅ Roziman» tugmasini bosib, shartlarni qabul qilasiz. "
        "Rozi bo'lmasangiz, botdan foydalana olmaysiz."
    ),
    "ru": (
        "📜 <b>Условия использования и согласие на обработку персональных данных</b>\n\n"
        "Чтобы пользоваться ботом, нужно ваше согласие:\n\n"
        "• Бот хранит и обрабатывает ваше имя, Telegram ID, номер телефона, выбранный язык и регион, "
        "ваши текстовые и голосовые сообщения, а также отправленные документы и фото.\n"
        "• Цель: дать правовую информацию по вашему вопросу, подготовить документ, связать с "
        "юристом, оказать услуги и провести оплату.\n"
        "• Для подготовки ответа вопросы передаются сервисам искусственного интеллекта (Google, "
        "OpenAI, Anthropic); номера паспорта, ПИНФЛ, телефона и карт перед этим скрываются. "
        "Оплата проходит через платёжный сервис. Серверы некоторых сервисов находятся за "
        "пределами Узбекистана.\n"
        "• Ответы бота носят общий справочный характер и не заменяют консультацию адвоката.\n"
        "• Согласие можно отозвать в любой момент командой /rozilik.\n\n"
        "Полный текст откройте кнопкой «📄 Полный текст». "
        "Нажимая «✅ Согласен», вы принимаете условия. "
        "Без согласия пользоваться ботом нельзя."
    ),
}

FULL_TERMS: dict[str, str] = {
    "uz": (
        "📄 <b>«Yurist» Telegram boti: foydalanish shartlari va shaxsiy ma'lumotlarni qayta "
        "ishlashga rozilik</b>\n\n"
        "<b>1. Umumiy qoidalar</b>\n"
        "1.1. Ushbu shartlar «Yurist» Telegram boti, uning mini-ilovalari va ular orqali "
        "ko'rsatiladigan xizmatlardan (keyingi o'rinlarda – Bot) foydalanish tartibini belgilaydi.\n"
        "1.2. Bot egasi va shaxsiy ma'lumotlar operatori – «Yurist» boti ma'muriyati (keyingi "
        "o'rinlarda – Operator).\n"
        "1.3. «✅ Roziman» tugmasini bosish orqali siz ushbu shartlarni to'liq o'qib, qabul "
        "qilganingizni va O'zbekiston Respublikasining «Shaxsga doir ma'lumotlar to'g'risida»gi "
        "Qonuniga muvofiq shaxsiy ma'lumotlaringizni qayta ishlashga ixtiyoriy, aniq va xabardor "
        "roziligingizni bildirasiz. Rozilik elektron shaklda olinadi: qabul qilingan sana, vaqt va "
        "shartlar versiyasi saqlanadi.\n"
        "1.4. Rozilik bermasangiz, Bot xizmatlaridan foydalana olmaysiz.\n\n"
        "<b>2. Qayta ishlanadigan ma'lumotlar</b>\n"
        "• Telegram ID, ism, foydalanuvchi nomi (username);\n"
        "• telefon raqami, tanlangan til va hudud;\n"
        "• Botga yozgan matnli va ovozli xabarlaringiz, savollaringiz va ularga berilgan javoblar;\n"
        "• yuborgan hujjatlar, rasmlar va fayllar (shartnomalar, jarima qarorlari va boshqalar);\n"
        "• murojaatlar, ish holati, uchrashuvlar va muddatlar haqidagi ma'lumotlar;\n"
        "• to'lovlar tarixi (summa, sana, holat). Karta ma'lumotlari Bot tomonidan saqlanmaydi.\n"
        "Iltimos, savol uchun zarur bo'lmagan maxsus ma'lumotlarni (sog'liq, diniy e'tiqod va "
        "boshqalar) yubormang.\n\n"
        "<b>3. Qayta ishlash maqsadlari</b>\n"
        "• savollaringizga huquqiy ma'lumot berish va hujjatlar loyihasini tayyorlash;\n"
        "• sizni huquqshunos bilan bog'lash, murojaat va ishingizni yuritish;\n"
        "• pullik xizmatlarni ko'rsatish va to'lovlarni amalga oshirish;\n"
        "• eslatmalar va siz yoqgan bildirishnomalarni yuborish;\n"
        "• Bot sifatini oshirish, suiiste'mol va firibgarlikning oldini olish.\n\n"
        "<b>4. Uchinchi shaxslarga uzatish</b>\n"
        "4.1. Javob va hujjat tayyorlash uchun savollaringiz, ovozli xabarlaringiz va hujjatlaringiz "
        "matni sun'iy intellekt xizmatlariga (Google Gemini, OpenAI, Anthropic Claude) uzatiladi. "
        "Uzatishdan oldin pasport, JShShIR, telefon va bank karta raqamlari avtomatik "
        "yashiriladi.\n"
        "4.2. To'lovlar to'lov xizmati operatori orqali amalga oshiriladi; unga faqat to'lov uchun "
        "zarur ma'lumotlar beriladi.\n"
        "4.3. Ma'lumotlar xosting (server) xizmatida saqlanadi. Yuqoridagi xizmatlarning ayrim "
        "serverlari O'zbekistondan tashqarida joylashgan. «✅ Roziman» tugmasini bosib, siz "
        "ma'lumotlaringizning shu maqsadlarda transchegaraviy uzatilishiga ham aniq rozilik "
        "bildirasiz.\n"
        "4.4. Qonunda belgilangan hollardan tashqari, ma'lumotlaringiz boshqa shaxslarga "
        "sotilmaydi va berilmaydi.\n\n"
        "<b>5. Saqlash muddati va himoya</b>\n"
        "5.1. Ma'lumotlar qayta ishlash maqsadlariga erishilguncha yoki roziligingiz qaytarib "
        "olinguncha saqlanadi, agar qonun boshqa muddatni talab qilmasa.\n"
        "5.2. Operator ma'lumotlarni ruxsatsiz kirish, o'zgartirish va tarqatishdan himoya qilish "
        "uchun tashkiliy va texnik choralar ko'radi.\n\n"
        "<b>6. Sizning huquqlaringiz</b>\n"
        "• qanday ma'lumotlaringiz va qanday maqsadda qayta ishlanayotganini bilish;\n"
        "• noto'g'ri ma'lumotlarni tuzattirish;\n"
        "• roziligingizni istalgan vaqtda /rozilik buyrug'i orqali qaytarib olish va "
        "ma'lumotlaringizni yo'q qilishni talab qilish.\n"
        "Rozilik qaytarib olingach, Bot siz uchun ishlashni to'xtatadi va ma'lumotlaringiz qonunda "
        "belgilangan tartib va muddatda yo'q qilinadi.\n\n"
        "<b>7. Bot javoblari</b>\n"
        "7.1. Bot javoblari, shu jumladan sun'iy intellekt yordamida tayyorlanganlari, umumiy "
        "huquqiy ma'lumot hisoblanadi va advokat yoki huquqshunosning shaxsiy maslahati o'rnini "
        "bosmaydi.\n"
        "7.2. Muhim qaror qabul qilishdan yoki hujjatni rasmiy idoraga topshirishdan oldin "
        "mutaxassis bilan maslahatlashing.\n\n"
        "<b>8. Foydalanuvchi majburiyatlari</b>\n"
        "Botdan qonunga xilof maqsadlarda foydalanmaslik, boshqa shaxslarning ma'lumotlarini "
        "ularning roziligisiz yubormaslik va to'g'ri ma'lumot berish.\n\n"
        "<b>9. Shartlarning o'zgarishi</b>\n"
        "Shartlar o'zgarganda Bot sizdan yangi tahrirga rozilik so'raydi. Yangi tahrirni qabul "
        "qilmaguningizcha Bot siz uchun ishlamaydi.\n\n"
        "<b>10. Bog'lanish</b>\n"
        "Savollar va ma'lumotlarni yo'q qilish so'rovlari uchun Bot orqali huquqshunosga murojaat "
        "qiling (/murojaat)."
    ),
    "ru": (
        "📄 <b>Telegram-бот «Yurist»: условия использования и согласие на обработку персональных "
        "данных</b>\n\n"
        "<b>1. Общие положения</b>\n"
        "1.1. Настоящие условия определяют порядок использования Telegram-бота «Yurist», его "
        "мини-приложений и оказываемых через них услуг (далее – Бот).\n"
        "1.2. Владелец Бота и оператор персональных данных – администрация бота «Yurist» "
        "(далее – Оператор).\n"
        "1.3. Нажимая «✅ Согласен», вы подтверждаете, что полностью прочитали и принимаете "
        "условия, и даёте добровольное, конкретное и информированное согласие на обработку ваших "
        "персональных данных в соответствии с Законом Республики Узбекистан «О персональных "
        "данных». Согласие даётся в электронной форме: сохраняются дата, время и версия условий.\n"
        "1.4. Без согласия пользоваться услугами Бота нельзя.\n\n"
        "<b>2. Какие данные обрабатываются</b>\n"
        "• Telegram ID, имя, имя пользователя (username);\n"
        "• номер телефона, выбранный язык и регион;\n"
        "• ваши текстовые и голосовые сообщения, вопросы и ответы на них;\n"
        "• отправленные документы, фото и файлы (договоры, постановления о штрафах и др.);\n"
        "• сведения об обращениях, статусе дела, встречах и сроках;\n"
        "• история платежей (сумма, дата, статус). Данные карт Бот не хранит.\n"
        "Пожалуйста, не отправляйте специальные данные (о здоровье, религиозных убеждениях и т. п.), "
        "если они не нужны для вопроса.\n\n"
        "<b>3. Цели обработки</b>\n"
        "• предоставление правовой информации и подготовка проектов документов;\n"
        "• связь с юристом, ведение обращений и дела;\n"
        "• оказание платных услуг и проведение оплаты;\n"
        "• отправка напоминаний и включённых вами уведомлений;\n"
        "• улучшение качества Бота, предотвращение злоупотреблений и мошенничества.\n\n"
        "<b>4. Передача третьим лицам</b>\n"
        "4.1. Для подготовки ответов и документов текст вопросов, голосовые сообщения и документы "
        "передаются сервисам искусственного интеллекта (Google Gemini, OpenAI, Anthropic Claude). "
        "Перед передачей номера паспорта, ПИНФЛ, телефона и банковских карт автоматически "
        "скрываются.\n"
        "4.2. Оплата проводится через оператора платёжного сервиса; ему передаются только данные, "
        "необходимые для платежа.\n"
        "4.3. Данные хранятся у хостинг-провайдера. Часть серверов перечисленных сервисов находится "
        "за пределами Узбекистана. Нажимая «✅ Согласен», вы также даёте явное согласие на "
        "трансграничную передачу данных для этих целей.\n"
        "4.4. Кроме случаев, предусмотренных законом, ваши данные не продаются и не передаются "
        "другим лицам.\n\n"
        "<b>5. Срок хранения и защита</b>\n"
        "5.1. Данные хранятся до достижения целей обработки или до отзыва согласия, если закон не "
        "требует иного срока.\n"
        "5.2. Оператор принимает организационные и технические меры для защиты данных от "
        "несанкционированного доступа, изменения и распространения.\n\n"
        "<b>6. Ваши права</b>\n"
        "• знать, какие данные и с какой целью обрабатываются;\n"
        "• требовать исправления неточных данных;\n"
        "• в любой момент отозвать согласие командой /rozilik и потребовать уничтожения данных.\n"
        "После отзыва согласия Бот перестаёт работать для вас, а данные уничтожаются в порядке и "
        "сроки, установленные законом.\n\n"
        "<b>7. Ответы Бота</b>\n"
        "7.1. Ответы Бота, в том числе подготовленные с помощью искусственного интеллекта, носят "
        "общий справочный характер и не заменяют индивидуальную консультацию адвоката или юриста.\n"
        "7.2. Перед принятием важного решения или подачей документа в госорган посоветуйтесь со "
        "специалистом.\n\n"
        "<b>8. Обязанности пользователя</b>\n"
        "Не использовать Бот в противоправных целях, не отправлять данные других лиц без их "
        "согласия и указывать достоверные сведения.\n\n"
        "<b>9. Изменение условий</b>\n"
        "При изменении условий Бот попросит согласие на новую редакцию. Пока вы её не примете, Бот "
        "для вас не работает.\n\n"
        "<b>10. Контакты</b>\n"
        "По вопросам и запросам на уничтожение данных обратитесь к юристу через Бот (/murojaat)."
    ),
}

BUTTONS: dict[str, dict[str, str]] = {
    "uz": {
        "accept": "✅ Roziman",
        "decline": "❌ Rozi emasman",
        "full": "📄 To'liq shartlar",
        "other_lang": "🇷🇺 Русский",
        "withdraw": "↩️ Rozilikni qaytarib olish",
        "withdraw_yes": "Ha, qaytarib olaman",
        "withdraw_no": "Yo'q, bekor qilish",
    },
    "ru": {
        "accept": "✅ Согласен",
        "decline": "❌ Не согласен",
        "full": "📄 Полный текст",
        "other_lang": "🇺🇿 O'zbekcha",
        "withdraw": "↩️ Отозвать согласие",
        "withdraw_yes": "Да, отозвать",
        "withdraw_no": "Нет, отмена",
    },
}

MESSAGES: dict[str, dict[str, str]] = {
    "uz": {
        "accepted": "✅ Rahmat! Shartlar qabul qilindi.",
        "declined": (
            "Shartlarni qabul qilmaguningizcha bot ishlamaydi. Fikringiz o'zgarsa, /start bosing."
        ),
        "blocked_alert": "Avval foydalanish shartlarini qabul qiling.",
        "stale_alert": "Shartlar yangilangan. Iltimos, yangi tahrirni o'qing.",
        "status": (
            "📜 Siz foydalanish shartlarini (tahrir: {version}) {date} da qabul qilgansiz.\n\n"
            "To'liq matn: «📄 To'liq shartlar». Roziligingizni qaytarib olsangiz, bot siz uchun "
            "ishlamay qoladi."
        ),
        "withdraw_confirm": (
            "Roziligingizni qaytarib olmoqchimisiz? Shundan so'ng bot siz uchun ishlamaydi va "
            "ma'lumotlaringiz qonunda belgilangan tartibda yo'q qilinadi."
        ),
        "withdrawn": (
            "↩️ Roziligingiz qaytarib olindi. Bot endi siz uchun ishlamaydi. "
            "Qayta foydalanish uchun /start bosing."
        ),
        "withdraw_cancelled": "Rozilik o'z kuchida qoldi.",
        "group": "Savol berishdan oldin bot bilan shaxsiy chatda foydalanish shartlarini qabul qiling.",
    },
    "ru": {
        "accepted": "✅ Спасибо! Условия приняты.",
        "declined": "Пока вы не примете условия, бот не работает. Если передумаете, нажмите /start.",
        "blocked_alert": "Сначала примите условия использования.",
        "stale_alert": "Условия обновились. Пожалуйста, прочитайте новую редакцию.",
        "status": (
            "📜 Вы приняли условия использования (редакция: {version}) {date}.\n\n"
            "Полный текст: «📄 Полный текст». Если отозвать согласие, бот перестанет для вас работать."
        ),
        "withdraw_confirm": (
            "Отозвать согласие? После этого бот перестанет для вас работать, а данные будут "
            "уничтожены в порядке, установленном законом."
        ),
        "withdrawn": (
            "↩️ Согласие отозвано. Бот больше не работает для вас. Чтобы снова пользоваться, "
            "нажмите /start."
        ),
        "withdraw_cancelled": "Согласие остаётся в силе.",
        "group": "Прежде чем задать вопрос, примите условия использования в личном чате с ботом.",
    },
}
