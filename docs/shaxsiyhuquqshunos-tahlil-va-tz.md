# @shaxsiyhuquqshunos_bot — to'liq tahlil va texnik topshiriq (TZ)

Tahlil sanasi: 2026-12-08. Manba: Telegram Desktop orqali botni qo'lda sinash (chat tarixi 19.10–08.12.2026, Mini App'ning barcha bo'limlari, buyruqlar ro'yxati, bot profili).

---

## 0. Qisqa xulosa

`@shaxsiyhuquqshunos_bot` ("Shaxsiy huquqshunos", Huquqshunos Iqboljon Alijonov brendi) — oddiy savol-javob bot emas, balki **Telegram ichidagi super-app**: bot + Telegram Mini App (WebApp). Oylik foydalanuvchilar: **49 867** (profilda). 9 tilda ishlaydi. 5 ta katta yo'nalish:

1. **Huquqiy yordam** — AI yurist (24/7), hujjat tayyorlash, jarima ballarini bekor qilish, huquqshunos topish (lead-marketplace).
2. **Biznes va moliya** — investor/hamkor topish, Jobish (ish/xodim), shaxsiy/oilaviy/biznes moliya hisobi, soliq maslahatchisi, xodimlar boshqaruvi (HR/CRM).
3. **Ta'lim** — talaba, o'quvchi/abituriyent (test, duel, reyting, esse, milliy sertifikat mock), ustoz, universitet.
4. **Mening hujjatlarim** — yuborilgan/olingan fayllar arxivi.
5. **Loyihani qo'llab-quvvatlash** — donat (Payme, Click, Uzum, Oson, karta).

Monetizatsiya 8 xil:
- huquqshunoslar obunasi ($49–199/oy);
- huquqshunos topish komissiyasi (19 000 so'm; `/premium` da 100 000 so'm deb yozilgan);
- **umumiy Premium obunasi** (29 000/hafta, 99 000/oy, 990 000/yil; 15 ta faol do'st taklif qilinsa bepul);
- **soliq obunasi** (39 000/hafta, 149 000/oy, 1 490 000/yil);
- xodimlar bo'limi obunasi (59 000–999 000 so'm/oy);
- mock test (10 000 so'm);
- test obunasi (limitlar);
- donat.

---

## 1. Bot profili va kirish

| Element | Kuzatilgan |
|---|---|
| Username | `@shaxsiyhuquqshunos_bot`, nomi "shaxsiyhuquqshunos" |
| Profil tavsifi (description) | "Huquqiy maslahat 24/7: savol yozing, javob qonun moddasi bilan. Huquqshunos Iqboljon Alijonov. UZ · RU · EN · TR · AR · 中文" |
| Profil | "Add to Group" mavjud (guruhga qo'shsa bo'ladi), "Bot Privacy Policy", 12 ta shared link |
| "What can this bot do?" (start oldidan) | Video/rasm + matn: ish haqi, aliment/meros, qarz/uy-joy/jarima, jinoyat ishi, migratsiya, biznes va soliq; "Har javob qonun moddasi bilan", "Ovozli xabar ham bo'ladi", "Ariza va shartnoma tayyorlaydi", "Huquqshunos topadi", "50 000+", "Maslahat bepul", 6 til |
| Menyu tugmasi | Chap pastda "Menyu" → Mini App ochiladi |
| Buyruqlar (`/`) | `/start`, `/yordam` (24/7 huquqiy yordam), `/biznes` (Biznes va moliya), `/talim` (Ta'lim), `/hujjatlarim` (Mening hujjatlarim), `/komak` (Loyihani qo'llab-quvvatlash), `/til` (Til / Язык) |

### 1.1. /start oqimi (tarixdan)
1. **Kanalga majburiy obuna** (19.10 holati): "Bepul huquqiy maslahat @bektoshkhatamov kanali a'zolari uchun" + "Kanalga o'tish / Перейти в канал" tugmasi. Matn ikki tilda (UZ + RU).
2. Obunadan keyin: "Siz bilan huquqshunos Iqboljon Alijonov gaplashmoqda…" (shaxsiy huquqshunos personasi).
3. **Rol tanlash**: "Men fuqaroman" / "Men huquqshunosman" (keyinchalik "Huquqshunos / sudya / tergovchi").
4. Fuqaro → "Xo'p. Savolingizni yozing."
5. 07.12 dan: "Raxmat, Diyorbek! Endi platformadan to'liq foydalanishingiz mumkin" — ismga murojaat, emoji.
6. Rol tanlash xabari **barcha tillarda** ketma-ket chiqadi (UZ lotin, UZ kirill, RU, AR, ZH…).

### 1.2. Telefon raqam darvozasi (muhim)
Hozirgi holatda **deyarli har qanday harakat** (erkin savol, hujjat so'rash, jarima savoli, soliq savoli) oldidan bot telefon raqamni so'raydi:
> "Raqamni pastdagi tugma orqali yuboring, shunda huquqshunos siz bilan albatta bog'lana oladi. «Raqamimni yuborish» tugmasini bosing."

- Reply-keyboard: **"📱 Raqamimni yuborish"** (`request_contact`).
- Soliq bo'limida: "qo'lda yozish mumkin emas, shunda raqamingiz to'g'riligi tasdiqlanadi" — faqat Telegram kontakti qabul qilinadi.
- 19.10 da raqamsiz javob bergan edi → keyin **lead yig'ish** uchun darvoza qo'shilgan.

---

## 2. Mini App (WebApp) — to'liq xarita

Header: "Shaxsiy huquqshunos · Asosiy menyu", o'ng yuqorida **mavzu almashtirgich**: Yorug' / Iliq / Tungi (3 tema).

```
Asosiy menyu
├── Huquqiy yordam
│   ├── Huquqshunos topish
│   ├── Hujjatlar (tilxat, ariza, shartnoma)
│   ├── Jarima ballarini bekor qilish
│   └── Huquqshunos / sudya / tergovchi sifatida ro'yxatdan o'tish
│       ├── Huquqshunos  → 8 slaydli taqdimot → tarif → oferta → to'lov
│       ├── Sudya
│       └── Tergovchi
├── Biznes va moliya
│   ├── Biznes: investor va hamkor
│   ├── Jobish (ish yoki xodim topish)
│   ├── Moliya (Shaxsiy / Korxona hamyonlari)
│   ├── Soliq maslahatchisi
│   └── Xodimlar boshqaruvi (topshiriq, davomat, KPI)
├── Ta'lim
│   ├── Talaba
│   ├── O'quvchi / abituriyent (Bugun · Ustozlar · Ko'rsatkichlar · Yana)
│   ├── Ustoz
│   └── Universitet
├── Mening hujjatlarim
├── Loyihani qo'llab-quvvatlash
└── Til (9 til)
```

**Arxitektura kuzatuvi:** Mini App ichidagi ko'p bo'limlar aslida **botdagi chat oqimining veb-ko'rinishi** (header + "Menyu" tugmasi + chat lenta + input + 📎 biriktirish + yuborish). Ya'ni bitta backend dialog-dvigateli, ikki interfeys: Telegram chat va WebApp chat. Bir qismi esa haqiqiy veb-ekranlar (Moliya, O'quvchi dashboard, Milliy sertifikat, slaydlar, til, tariflar).

---

## 3. Bo'limlar bo'yicha batafsil tahlil

### 3.1. Huquqiy yordam — AI yurist
- Erkin matn yoki **ovozli xabar** qabul qiladi (STT).
- Javob uslubi (19.10 dagi namunadan): "Oila, mehnat, uy-joy, meros, qarz, jinoyat va ma'muriy ishlar, aliment, soliq, migratsiya — har qanday huquqiy masala bo'yicha maslahat beraman: qonun nima deydi, nima qilish kerak, qayerga murojaat qilish kerak. Kerak bo'lsa, huquqshunos sizga o'zi bog'lanadi. Holatingizni bir-ikki jumlada yozing."
- Va'da: har javob **qonun moddasi** bilan (lex.uz havolalari).
- Reply-tugma: "🧑‍⚖️ 24/7 huquqiy yordam".

### 3.2. Huquqshunos topish (lead-generatsiya)
- Matn: "Ishingiz bo'yicha huquqshunos topish. Shu yerdagi maslahat bepul — har doim. Huquqshunos topib berish — **19 000 so'm**, faqat huquqshunos topilib, ishingizni qabul qilganidan KEYIN to'lanadi (shartlar — /oferta)."
- **4 qadamli** forma: 1-qadam telefon raqam (tugma yoki qo'lda), keyingilari (kuzatilmadi, slayddan: yo'nalish, hudud, masala, byudjet).
- "▶️ Qanday ishlaydi?" — video/taqdimot havolasi.
- "⬇️ Pastdagi tugma orqali shu bo'limga tez o'tishingiz mumkin" — reply-keyboard qisqa yo'li.

### 3.3. Hujjat tayyorlash
- "Sizga qanday hujjat tayyorlaymiz? Hujjat turini yozing (tilxat, tushuntirish xati, ariza, shikoyat, shartnoma, kelishuv, ishonchnoma, pretenziya…) yoki nima uchun kerakligini oddiy so'z bilan ayting — matn yoki ovozli xabar, bor hujjat yoki rasmlarni ham yuborsangiz bo'ladi. Turini o'zim tanlab, kerakli narsalarni aniqlab, tayyor loyihani yuboraman."
- Kirish: matn, ovoz, rasm, fayl. Chiqish: tayyor hujjat loyihasi (ehtimol .docx/.pdf).
- "📁 Mening hujjatlarim" tugmasi bilan bog'langan.

### 3.4. Jarima ballarini bekor qilish
- "Bu bo'limda jarima, jarima ballari va yo'l harakati qoidalari bo'yicha ishlaymiz. 📎 Jarima qarori yoki bayonnomani (rasm yoki PDF) yuboring, yoki savolingizni yozing. Men qisqa xulosa beraman: bekor qilish imkoni bormi, muddat qancha qoldi. Keyin shikoyat arizasini shu yerning o'zida yozib beraman."
- Rasm/PDF OCR + tahlil → xulosa (imkoniyat, muddat) → shikoyat arizasi generatsiyasi.
- "◀️ Bo'limdan chiqish" tugmasi.

### 3.5. Huquqshunos / sudya / tergovchi ro'yxatdan o'tish (B2B)
Tanlov: Huquqshunos / Sudya / Tergovchi. Huquqshunos uchun "Qanday ishlaydi" — **8 slaydli** WebApp taqdimot:

| # | Slayd | Mazmuni |
|---|---|---|
| 1 | Huquqshunosning ish quroli Telegram ichida | 6 ta vosita: Ish tahlili, Qarshi tomon hujjati, Majlisga tayyorgarlik, Hujjat loyihasi, Muddatlar, Mijozlar |
| 2 | Ish tahlili | Delo materiallari (PDF) yuboriladi → "Ish tahlili tayyor": Fabula, Kvalifikatsiya, Dalillar, Buzilishlar (soni bilan ⚠), Himoya pozitsiyalari, Ish rejasi, Sud amaliyoti |
| 3 | Qarshi tomon hujjati | Da'vo arizasi PDF → "Zaif joylar" (masalan: da'vo muddati o'tgan, dalillar yetarli emas, hisob-kitobda xato) → "E'tiroz loyihasini tayyorla" → `E'tiroz loyihasi.docx` |
| 4 | Muddatlar | "Sud majlisi 25.11, soat 10:00" deb yoziladi → eslatmalar: 3 kun oldin, 1 kun oldin, o'sha kuni |
| 5 | Mijozlar | Huquqshunos filtr qo'yadi (yo'nalish, hudud, mijoz byudjeti) → "Yangi mijoz taklifi" kartasi (yo'nalish, hudud, masala, byudjet) → Qabul qilish / Rad etish |
| 6 | Maxfiylik | Materiallarni hech kim o'qimaydi; xohlasa fayl shifrlanadi va 30 kundan keyin o'chadi; shifrlanmagan hujjat ham so'rov bo'yicha o'chiriladi |
| 7 | Narx | Light $49 (1 hudud, 2 mijoz) · Standart $99 (5 mijoz) · **Pro $149 (10 mijoz, "ko'p huquqshunoslar tanlovi")** · Max $199/oy (30 mijoz) · "yoki bepul boshlash". Obuna farqi: barcha vositalar cheklovsiz + mijozlar filtr bo'yicha keladi |
| 8 | Oferta | Obuna tarifi mijoz va hudud soniga bog'liq; mijozga **24 soat** ichida javob; qaytarish faqat sabab bilan; mijoz ishini o'zi olib boradi, boshqaga o'tkazish — obuna bekor; platforma huquqshunos–mijoz shartnomasiga taraf emas. Checkbox "Oferta shartlariga roziman" → "💳 To'lovga o'tish" |

Keyin: guvohnoma (litsenziya) yuboriladi → tekshiruv → to'lov.

### 3.6. Biznes: investor va hamkor
- Shartlar (sinov varianti): platforma faqat loyiha egasi va investorni tanishtiradi; pul platformadan o'tmaydi; maslahat/baho bermaydi, ma'lumot to'g'riligini kafolatlamaydi; **NDA**: olingan ma'lumot uchinchi shaxsga berilmaydi; ulush sotish (aksiya/ulush taklifi) kartalari qabul qilinmaydi; kontakt ochilgach shartnomani huquqshunos orqali tuzish tavsiya etiladi.
- Tugmalar: ✅ Roziman / ❌ Rad etaman / ◀️ Orqaga; "Taqdimotni ko'rish".
- Keyin anketa: "Ismingiz (familiya bilan)" → …

### 3.7. Jobish (ish yoki xodim)
- "Ish qidirsangiz, rezyume yarating. Xodim kerak bo'lsa, vakansiya joylang. Hammasi bepul."
- E'lonlar moderatsiya qilinadi (qoidaga zid e'lon chiqmaydi); telefon raqami yashirin — ikki tomon rozi bo'lgandagina ochiladi; ishga joylash uchun oldindan pul so'rash taqiqlangan.
- "✅ Roziman, boshlash".

### 3.8. Moliya (shaxsiy / oila / biznes buxgalteriya)
- "Qaysi hisobni yuritasiz?" → Shaxsiy / Korxona.
- Hamyon turlari: **Shaxsiy** (faqat sizning), **Oila** (oila a'zolari o'z telefonidan yozadi, hammasi bitta hisobga tushadi), **Biznes** (kafe, do'kon, xizmat: savdo, xarid, ijara, nasiya daftari).
- "Hamyonlar va sozlamalar": hamyonlar ro'yxati, yangi hamyon, **"Kechki hisobot 21:00 — har kuni kun yakuni chatga keladi"** (Yoqiq/O'chiq).
- "Yangi yozuv" formasi: tur — Chiqim, Kirim, Qarz berdim, Qarz oldim, Qarzimni qaytarishdi, Qarzimni to'ladim; summa (so'm); 14 kategoriya — oziq-ovqat, transport, kommunal, uy, bolalar, salomatlik, kiyim, aloqa, ta'lim, dam olish, ijara, ish haqi, soliq, tovar xaridi, boshqa; izoh; sana (Bugun/Kecha); Saqlash.
- Va'da: oylik grafik, toifalar bo'yicha taqsimot, qarzlar ro'yxati.

### 3.9. Soliq maslahatchisi
- Va'da: eng foydali soliq rejimini tanlash; soliqni qonuniy kamaytirish sxemalari — raqamlar bilan (oyiga/yiliga tejash); har sxema riski va kamaytirish yo'li. "Birinchi natijani bir daqiqada olasiz."
- Toifalar: Korxona va xodimlar solig'i · YaTT yoki O'zband solig'i · Jismoniy shaxslar solig'i · "Qanday ishlaydi?" (taqdimot).
- Toifa ichida: misol savollar, "Savolingizni yozing yoki ovozli xabar yuboring", tugmalar Boshqa mavzu · 💎 Obuna · Orqaga.
- Birinchi savoldan keyin **profil anketasi**: yosh (raqam) → hudud (14 ta: Toshkent shahri, Toshkent viloyati, Samarqand, Buxoro, Andijon, Farg'ona, Namangan, Qashqadaryo, Surxondaryo, Xorazm, Navoiy, Jizzax, Sirdaryo, Qoraqalpog'iston, Boshqa davlat) → telefon (faqat kontakt tugmasi).
- Obuna (💎) mavjud — pullik daraja.

### 3.10. Xodimlar boshqaruvi (HR SaaS)
Slaydli taqdimot ("Butun jamoangiz bitta Telegram ichida. Alohida ilova kerak emas"):
- **Topshiriqlar**: rahbar "Ali, savdo hisobotini juma 18:00 gacha topshir" deb yozadi → xodimga karta (nom, muddat, Qabul qilaman/Rad etaman) → "Muddatga 2 soat qoldi" eslatma → rahbarga "Ali topshiriqni muddatida bajardi".
- **Davomat**: "Faqat ish joyida — tugma faqat hudud ichida ishlaydi" (geolokatsiya/geofence) → xodim "Keldim" → "Keldingiz 08:57, ofis" → rahbarga kunlik hisobot (keldi / kechikdi / kelmadi).
- **Ish grafigi**: PDF/rasm yuklanadi → "12 xodimning grafigi o'zgaradi" (Tasdiqlash/Bekor) → har xodimga shaxsiy grafigi.
- **Hujjatlar**: xodimlar yuborgan fayllar avtomatik papkalarga (Topshiriq fayllari, xodim bo'yicha, Shartnomalar, Muhimlar) + qidiruv.
- Ijtimoiy isbot: 220+ korxona, 50 000+ oylik foydalanuvchi, 340+ xodim bitta korxonada.
- **Narx** (oyiga): 10 xodim 59 000 · 20 — 99 000 · **50 — 199 000 (tavsiya)** · 100 — 399 000 · 200 — 599 000 · cheksiz 999 000 so'm; yillik to'lovda 2 oy bepul; "5 xodim bilan bepul boshlash".
- Holat ekrani: "Siz hali Xodimlar bo'limida ro'yxatdan o'tmagansiz" → "Korxona qo'shish" yoki taklifni chatda qabul qilish.

### 3.11. Ta'lim
**Talaba**: "O'qishingizga yordamchi — kurs va fan bo'yicha mavzular, testlar va duellar, savol-javob, amaliy keyslar va slaydlar." Ism-familiya bilan ro'yxatdan o'tish.

**O'quvchi / abituriyent** — to'liq WebApp dashboard, pastki tab-bar:
- *Bugun*: profil, Dars jadvali ("Hali guruhingiz yo'q" → Ustoz topish), O'zlashtirish ko'rsatkichlari (Test yechish), Mashq qilish: Test yechish · Duel · Reyting · Esse; banner "Milliy sertifikat testlari".
- *Ustozlar*: ustoz kartalari (ism, fan, "2 000 o'quvchi tayyorlagan", kurs sanasi) → kursga so'rov.
- *Ko'rsatkichlar*: shu hafta yechilgan, to'g'ri javoblar %, o'tgan hafta bilan solishtirish, mashq kunlari 1/7, 14 kunlik ustunli grafik (o'tgan hafta vs bu hafta), Test/Duel/Esse statistikasi.
- *Yana*: Milliy sertifikat testlari, "Testlar, duel, esse", "Ustoz sifatida ro'yxatdan o'tish".

**Testlar dvigateli** (chat orqali):
- Avval reyting uchun **taxallus** (2–20 belgi).
- Fan tanlash: Huquq (UzBMB), Ona tili va adabiyot (Milliy sertifikat), Tarix (O'zbekiston tarixi), Matematika (Milliy sertifikat); fanni istalgan vaqt almashtirish, reyting/obuna har fan uchun alohida.
- Rejimlar: Umumiy testlar · Mavzulashtirilgan testlar (bir yoki bir nechta hujjat/mavzu tanlab multi-select: Konstitutsiya, Fuqarolik k., Jinoyat k., Jinoyat-prots. k., Ma'muriy javobgarlik k., Mehnat k., Oila k., Budjet k., Soliq k., Saylov k., Referendum qonuni, Siyosiy partiyalar, Davlat madhiyasi, Vijdon erkinligi, Notariat, Sudlar, Adliya organlari, Prokuratura, Ombudsman, Normativ-huquqiy hujjatlar, Fuqarolik (fuqaroligi), Murojaatlar, Jamoat birlashmalari, Xalqaro shartnomalar, Inson huquqlari, O'zini o'zi boshqarish, Mahalliy hokimiyat, Iste'molchilar huquqlari, Mualliflik huquqi, Tabiatni muhofaza qilish, Huquqiy ong (farmon), Vazirlar Mahkamasi, 8/9/10/11-sinf darsliklari… → "▶️ Boshlash (N)", "🧹 Tozalash") · Duel chaqiruv (tasodifiy raqib yoki do'st) · Reyting · Sozlamalar · Obuna va limitlar · Fanni almashtirish · Qanday ishlaydi.
- Profil satri: haftalik limit (umumiy 0/120 · mavzulashtirilgan 0/120 · duel 0/2), taxallus, ⭐ ball (hafta), 🔥 streak kun, 🏆 o'rin (#1253/#1253), daraja (Oson; keyingisiga 0/5 ketma-ket to'g'ri).
- Savol: "1/30 · Konstitutsiya · ⭐ 0", 4 variant A–D tugmalari, "⏹ To'xtatish".
- Javobdan keyin: ✅/❌, "+1 ball", 💡 izoh (modda matni qisqacha), 📖 manba (hujjat, modda, qism), 🔗 lex.uz havola, "Keyingisi ▶️", "⚠️ Xato savol" (shikoyat), "Ofarin, mukammal!" kabi motivatsiya.

**Milliy sertifikat mock testlari**: "Haqiqiy imtihon kabi mock test — rasmiy format, javoblar varag'i, vaqt, taxminiy 75 ballik natija, daraja va har savol izohi". **Bitta mock: 10 000 so'm.** Fanlar va variantlar: Matematika (3 var., 45 savol, 150 daq), Fizika (1, 45, 150), Kimyo (1, 43, 180), Biologiya (1, 43, 180), Geografiya (1, 45, 150), Tarix (3, 45, 90), Huquqshunoslik (3, 45, 90), Ona tili va adabiyot (3, 44, 180), Rus tili va adabiyoti (1, 44, 180), Boshlang'ich ta'lim o'qituvchilari (1, 90, 180). Izoh: natija Rasch modeliga taqlid qilib hisoblangan taxminiy ball.

**Ustoz**: "Guruhlar, davomat, uy vazifalari va oylik to'lovlar bir joyda. O'z sahifangizni to'ldirasiz: o'quvchilar sizni «Ustozlar» ro'yxatida ko'radi va kursingizga so'rov yuboradi." Ro'yxatdan o'tish chatda, keyin ustoz ilovasi ochiladi.

**Universitet**: "Platformaga ulangan universitetlar" (masalan, Profi University — dars jadvali, davomat, talabalar). Talaba koordinator havolasi orqali kiradi; xodim — rahbar orqali Xodimlar bo'limiga.

### 3.12. Mening hujjatlarim
"Men yuborgan: N ta / Menga kelgan: N ta" → ikki papka + "Bosh menyu". Bot yaratgan va foydalanuvchi yuborgan barcha fayllar arxivi.

### 3.13. Loyihani qo'llab-quvvatlash (donat)
- Matn: loyiha yosh, foydali; "Hozir loyiha do'stlari: 43".
- Tugmalar: 10 000 / 25 000 / 50 000 / 100 000 so'm (Payme, Click, Uzum, Oson, karta — tashqi havola), "Boshqa summa", **"Yaqinimdan to'lashni so'rash"** (boshqa odamga to'lov havolasini yuborish), "Do'stlar ro'yxati" (donorlar), "Keyingi safar", "Orqaga".

### 3.14. Til
O'zbekcha (lotin), Ўзбекча (kirill), Qaraqalpaqsha, Қарақалпақша, Русский, English, Türkçe, العربية (RTL), 中文 — **9 til**.

---

## 4. Avtomatik (push) kontent — retensiya mexanikasi

| Turi | Chastota (tarixdan) | Format |
|---|---|---|
| **Haftalik huquqiy xabarlar** | Har dushanba (02.11, 09.11, 16.11, 23.11, 30.11) | "Salom, {Ism}🎉! O'tgan haftada bo'lgan asosiy huquqiy o'zgarishlar…": 4–6 punkt, har birida qalin sarlavha, "Eslatma:" izoh, 🔗 lex.uz havola; yakunda "Savolingiz bo'lsa, shu yerga yozavering. Shaxsiy huquqshunosingiz doimo yoningizda". Tugmalar: "🔕 Haftalik xabarni o'chirish", "📱 Ilovada davom etish" |
| **Kunlik savol** (viktorina) | Kun ora (juft kunlar) | "🎯 Kunlik savol · {Kodeks}" + 4 variant + A/B/C/D tugmalar; javobdan keyin ✅/❌, to'g'ri javob, modda izohi, manba, lex.uz, "Daraja: ●○○ 🔥 0/3", "➕ Yana savol" |
| **Bilasizmi?** | Kun ora (toq kunlar) | "💡 Bilasizmi? · {Kodeks}" + qisqa fakt + "Manba: N-modda" + lex.uz; tugma "🎯 Test yechib ko'ray" |
| O'chirish | — | Har birida "🔕 Kunlik savollarni o'chirish" |
| Moliya kechki hisobot | Har kuni 21:00 (yoqilsa) | Kun yakuni |
| Muddat eslatmalari (huquqshunos) | 3 kun, 1 kun, o'sha kuni | — |
| Topshiriq eslatmalari (xodimlar) | Muddatdan 2 soat oldin | — |

---

## 5. UX/texnik naqshlar (takrorlash kerak bo'lganlar)

1. **Ko'p tilli xabar**: muhim xabarlar ikki tilda bitta xabarda (UZ + RU).
2. **Inline + reply klaviatura**: inline — tanlov; reply — "bo'limga tez o'tish" ("⬇️ Pastdagi tugma orqali shu bo'limga tez o'tishingiz mumkin").
3. **"Tanlandi" eho**: tugma bosilganda foydalanuvchi nomidan "Tanlandi: …" xabari ko'rsatiladi (chat tarixini o'qilishi oson).
4. **WebApp ↔ chat sinxron**: Mini App ichidagi chat va Telegram chat bir xil tarix.
5. **Taqdimot slaydlari** har murakkab bo'lim uchun ("Qanday ishlaydi?") — animatsion chat-demolar bilan.
6. **Ism bilan murojaat**, emoji, "shaxsiy huquqshunos" personasi.
7. **Gamifikatsiya**: ball, streak 🔥, daraja, reyting o'rni, haftalik limit, duel.
8. **Lex.uz** — har bir huquqiy faktning manbasi (modda + havola).
9. **Lead darvozasi**: kontakt (`request_contact`) majburiy.
10. **Kanal obunasi darvozasi** (`getChatMember`).
11. **Mavzu**: 3 tema, Telegram themeParams bilan.
12. **"Xato savol"** — kontent sifati uchun foydalanuvchi feedback.

---

## 5A. Telefon raqam ulashilgandan keyingi sinov (2026-12-08, 2-bosqich)

### 5A.1. Raqam qabul qilish oqimi
1. "Raqamimni yuborish" → Telegram tasdiq oynasi → kontakt yuboriladi.
2. Bot: "Rahmat, raqamingiz qabul qilindi. Agar huquqshunos sizga boshqa raqamda bog'lanishi qulay bo'lsa, uni shu yerda yozib yuboring. Yo'q bo'lsa, «Davom etish» tugmasini bosing."
3. Noto'g'ri matn yozilsa: "Bu raqamga o'xshamadi. Raqamni (+998…) yozing yoki «Davom etish» tugmasini bosing."
4. Boshqa oqimda: "Raqamingiz tasdiqlandi."

### 5A.2. Huquqshunos topish — to'liq 4 qadam
| Qadam | Savol | Variantlar |
|---|---|---|
| 1 | Telefon | Kontakt tugmasi yoki qo'lda; keyin "muqobil raqam" yoki "Davom etish" |
| 2a | "Ish qayerda ko'rilyapti? Davlatni tanlang" | O'zbekiston · Rossiya · Turkiya · AQSH · Yevropa |
| 2b | "Viloyatni tanlang" | 14 ta hudud (Toshkent shahri … Qoraqalpog'iston Respublikasi) |
| 3 | "Yozishmadan tushunganimcha, ishingiz: …  Huquqshunosni shu ish bo'yicha topamizmi?" | ✅ Shu ish / ✏️ Boshqa ish → "Yangi ishning mazmunini 2-3 jumlada yozing (ovozli ham bo'ladi)" |
| 4 | "Bu ish uchun huquqshunosga qancha to'lay olasiz? … Huquqshunos aynan shu summaga topiladi; hamkorlar natijaga qarab foizga ishlamaydi." + oferta eslatmasi (maslahat bepul, huquqshunos topish 19 000 so'm, faqat ish qabul qilingandan keyin) | 500$ · 1000$ gacha · 2000$ gacha · 3000$ gacha · 4000$ gacha · 💎 5000$ va yuqori · ✏️ O'z narxim → valyuta: so'm / dollar / yevro |

3-qadamda bot foydalanuvchining **oldingi barcha xabarlarini** (turli bo'limlardagi) birlashtirib "ish" sifatida ko'rsatadi. Shuning uchun "Boshqa ish" tugmasi bor.
4-qadamdan keyin so'rov haqiqiy huquqshunoslarga yuboriladi. Sinov shu yerda to'xtatildi.

### 5A.3. Investor / hamkor (ro'yxatdan o'tgandan keyin)
- "Raqamingiz tasdiqlandi" → "Investor va g'oya egasini tanishtirish. Hozirgi rol: Loyiha egasi".
- Menyu: 🔄 Rolni almashtirish · 🪪 Mening kartam · 🔎 Kartalarni ko'rish · 💡 Qiziqishlarim · ❓ Qanday ishlaydi?
- Karta formati (1/3 sahifalash): "💼 Investor / hamkor", Hududlar, Mablag' diapazoni (masalan, 5 ming $ gacha), Sohalar (IT va texnologiya, Savdo, Xizmat ko'rsatish, Turizm va umumiy ovqatlanish, Qishloq xo'jaligi, Qurilish va ko'chmas mulk…), Hissa turi (Kapital), O'zi haqida, Shartlari, Ism/yosh/hudud, "✅ Telefon Telegram orqali tasdiqlangan. Platformada: N kun", "Kontakt ochilgan: N".
- Tugmalar: 💡 Menga qiziq · ➡️ Keyingi · 🏠 Menyu.

### 5A.4. Hujjat so'rovi — asinxron javob
"Savolingizni qabul qildim. Hozir holatingizni aniq tahlil qilib, mutaxassislar fikrini ham olib, javobni shu yerga yozaman. Tayyor bo'lishi bilan yuboraman, biroz kuting." Bu javob navbatga qo'yilishini (ehtimol odam/huquqshunos tekshiruvi bilan) ko'rsatadi. 8 daqiqada natija kelmadi.

### 5A.5. Soliq obunasi
| Tarif | Narx | Nima beradi |
|---|---|---|
| Bepul | 0 | Kuniga 3 ta savol, qisqa yo'nalish va taxminiy tejash |
| Soliq Start | 39 000 so'm / 1 hafta | Cheksiz savol-javob + 1 ta to'liq hisob (oylik/yillik tejash, risklar, qadamlar) |
| Soliq Pro | 149 000 so'm / 1 oy | Cheksiz savol va cheksiz to'liq hisob: har bir sxema bo'yicha tartib, risk, uni kamaytirish, raqamlardagi foyda |
| Soliq Pro Yillik | 1 490 000 so'm / 1 yil | 2 oy tekin |
Premium egalariga bonus: Premium → Soliq Start darajasi, Premium Plus → to'liq Soliq Pro.

### 5A.6. `/premium` — umumiy obuna (buyruqlar menyusida yo'q, yashirin buyruq)
"Shaxsiy Huquqshunos Premium": cheklovsiz savollar 24/7; hujjat va vaziyat tahlili; "Huquqshunos topish" (**100 000 so'm**) davr ichida 1 marta bepul.
| Variant | Narx |
|---|---|
| 🎁 Bepul (= Premium) | 15 ta faol do'st taklif qilish |
| Light | 29 000 so'm / 1 hafta |
| Premium | 99 000 so'm / 1 oy |
| Premium Plus | 990 000 so'm / 1 yil (2 oy tekin) |

**Referal (bepul Premium)**: shaxsiy havola `https://t.me/shaxsiyhuquqshunos_bot?start=pref_<user_id>`. Do'st havola orqali kirib, **telefonini yuborsa va kanalga a'zo bo'lsa** — hisoblanadi. 15 ta faol = 1 oy Premium; keyingi oy jami 30, keyin 45…; do'stlar chiqib ketsa Premium vaqtincha yopiladi (to'xtagan kunlar qo'shiladi). Ekran: "Hali yoqilmagan · Hisob: 0/15". Tugmalar: 📤 Do'stlarga yuborish (switch_inline/share) · 📋 Havolani nusxalash · 🔄 Yangilash · ◀️ Tariflar.

> Nomuvofiqlik: "Huquqshunos topish" narxi bir joyda 19 000 so'm (oferta matni), `/premium` da 100 000 so'm deb ko'rsatilgan.

### 5A.7. Topilgan xatolar (o'z botingizda takrorlamaslik uchun)
1. **FSM holati bo'limlar orasida "yopishib" qoladi**: avval ochilgan Investor anketasi (ism → telefon) yakunlanmagani uchun keyingi barcha bo'limlarda (erkin savol, jarima) bot faqat "Raqamni yuboring" deb javob berdi.
2. **`/start` va `/yordam` holatni tozalamaydi**: "Huquqshunos topish" 4-qadamida qolganda erkin savol byudjet sifatida qabul qilinib, "qaysi valyutada?" deb so'raldi.
3. **"Davom etish" sikli**: raqam qabul qilingandan keyin "Davom etish" bosilganda yana raqam so'raldi.
4. **3-qadam xulosasi**: turli bo'limlardagi barcha xabarlar bitta "ish" deb yig'ilgan (soliq + maosh + jarima savollari aralash).
5. **Javob kelmasligi**: hujjat, jarima va soliq savollariga 5–8 daqiqada javob kelmadi; foydalanuvchiga holat yoki taxminiy vaqt ko'rsatilmaydi.
6. Narx nomuvofiqligi (19 000 / 100 000 so'm).

**TZ uchun xulosa:** har bir bo'limga kirishda FSM holati tozalanishi kerak; `/start`, `/menu` va har qanday bo'lim tugmasi istalgan holatdan chiqarishi kerak; telefon bir marta tasdiqlangach, qayta so'ralmasligi kerak; uzoq ishlov berishda "typing…" ko'rsatilishi va taxminiy vaqt yoki navbat raqami berilishi kerak.

---

## 6. Tekshirib bo'lmagan qismlar (halol qayd)

Telefon raqam ulashildi (foydalanuvchi ruxsati bilan). Lekin quyidagilar baribir sinalmadi: oferta, to'lov va haqiqiy huquqshunoslarga so'rov yuborilmadi, ayrim javoblar esa umuman kelmadi:
- AI javoblarining sifati va uzunligi: hujjat, jarima va soliq savollariga 5–8 daqiqada javob kelmadi (5A.4, 5A.7).
- Hujjat generatsiyasi natijasi (.docx/.pdf), jarima qarori OCR natijasi, ovozli xabar.
- Huquqshunos topish 4-qadamidan keyingi bosqich (huquqshunos taklifi, 19 000 so'm to'lovi), huquqshunos litsenziya tekshiruvi, to'lov sahifalari.
- Jobish, Talaba va Ustoz anketalarining davomi.
- Sudya va tergovchi oqimlari (huquqshunosnikiga o'xshash deb taxmin qilinadi).
- Duel, Reyting, Esse ichki ekranlari, test obunasi narxi.
- Guruhda (Add to Group) qanday ishlashi.
- Moliya grafigi (summa maydoniga yozish Mini App'da ishlamadi — yozuv saqlanmadi).

Sinov davomida qilingan harakatlar: "Test" nomli shaxsiy hamyon yaratildi; testda "Tester01" taxallusi qo'yildi va 1 ta Konstitutsiya savoliga javob berildi; botga 4 ta sinov savoli yuborildi (javobsiz, raqam so'radi). Hech qanday raqam, oferta yoki to'lov yuborilmadi.

---

# TEXNIK TOPSHIRIQ (TZ)

## 1. Maqsad
Telegram ichida ishlaydigan, **bitta huquqshunosning shaxsiy boti** bo'lgan "shaxsiy huquqshunos" super-ilovasini yaratish. Bot bepul AI huquqiy maslahat (qonun moddasi bilan) orqali auditoriya yig'adi va mijozlarni shu huquqshunosga yo'naltiradi. Daromad manbalari: huquqshunos xizmatlari, B2B (korxonalar, ustozlar) va B2C (mock testlar, obuna).

> Muhim cheklov: platformada **boshqa huquqshunoslar ro'yxatdan o'tmaydi**. Huquqshunoslar marketplace'i, huquqshunos tariflari, huquqshunos ofertasi va litsenziya tekshiruvi yo'q. Botda yagona huquqshunos bor — bot egasi.

## 2. Foydalanuvchi rollari
| Rol | Tavsif |
|---|---|
| Mehmon | /start bosgan, hali kanal/telefon tasdiqlamagan |
| Fuqaro (B2C) | Asosiy foydalanuvchi: savol, hujjat, jarima, moliya, test |
| Huquqshunos (bot egasi) | Yagona huquqshunos: murojaatlarni qabul qiladi, mijozlar bilan ishlaydi, admin panelga kiradi |
| Investor / Loyiha egasi | Biznes bo'limi ishtirokchilari |
| Ish izlovchi / Ish beruvchi | Jobish |
| Korxona rahbari / Xodim | Xodimlar boshqaruvi |
| O'quvchi / Talaba / Ustoz / Universitet koordinatori | Ta'lim |
| Moderator | E'lonlar, "xato savol" shikoyatlari |
| Admin | Hammasi + kontent, tariflar, broadcast, statistika |

## 3. Arxitektura (loyihangiz stekiga moslab)
- **Bot**: Python 3.12, Aiogram 3.x, FSM — Redis.
- **API**: FastAPI (Mini App uchun REST + Telegram WebApp `initData` HMAC tekshiruvi).
- **Mini App**: Next.js + Tailwind + Shadcn, Telegram WebApp SDK (themeParams, BackButton, MainButton, HapticFeedback).
- **DB**: PostgreSQL + pgvector (RAG), SQLAlchemy 2.0 async.
- **AI**: Gemini (asosiy) / boshqa model fallback; Gemini multimodal STT (ovoz), OCR (rasm/PDF); RAG — Lex.uz bazasi.
- **Fon vazifalar**: Redis-asosidagi scheduler (kunlik savol, haftalik xabar, 21:00 hisobot, muddat eslatmalari).
- **Fayl saqlash**: S3-mos (shifrlash ixtiyoriy, TTL 30 kun).
- **To'lovlar**: Payme, Click, Uzum, Oson, karta (to'lov modullari — alohida, ruxsat bilan).
- **Admin panel**: Next.js (mavjud `admin/`).

## 4. Funksional talablar

### F1. Onboarding
- F1.1 `/start` → (sozlamada yoqilgan bo'lsa) kanalga obuna tekshiruvi `getChatMember`; obuna bo'lmasa "Kanalga o'tish" + "Tekshirish".
- F1.2 Til avtomatik `language_code` dan, keyin `/til` orqali o'zgartirish (9 til, AR uchun RTL).
- F1.3 Rol tanlash yo'q: barcha foydalanuvchilar mijoz sifatida kiradi. Huquqshunos (bot egasi) roli admin tomonidan `ADMIN_IDS`/DB orqali beriladi, botda "Men huquqshunosman" tugmasi bo'lmaydi.
- F1.4 Telefon darvozasi: `request_contact` reply-tugma; faqat o'z kontakti (`contact.user_id == from.id`) qabul qilinadi; qo'lda yozilgan raqam rad etiladi (sozlanadigan: qaysi harakatlar uchun majburiy).
- F1.5 Profil: ism, telefon, yosh, hudud (14 + "Boshqa davlat"), til, rol(lar).
- F1.6 Bot buyruqlari: `/start /yordam /biznes /talim /hujjatlarim /komak /til /oferta` — `setMyCommands` har til uchun.
- F1.7 Bot description / short description har til uchun.

### F2. AI huquqiy maslahat
- F2.1 Kirish: matn, ovoz (STT), rasm, PDF, DOCX.
- F2.2 RAG: Lex.uz kodekslari va qonunlari (pgvector), javobda **modda raqami + lex.uz havola** majburiy; manba topilmasa — "aniq modda topilmadi" deyish, o'ylab topmaslik.
- F2.3 Javob tuzilmasi: qonun nima deydi → nima qilish kerak → qayerga murojaat → kerak bo'lsa huquqshunos taklifi.
- F2.4 Kontekst: dialog tarixi (oxirgi N xabar), bo'lim konteksti (jarima/soliq/hujjat).
- F2.5 Murakkab holat aniqlansa → "Huquqshunosga murojaat" tugmasi (F5).
- F2.6 Limit va abuse himoyasi (rate-limit, uzunlik limiti).

### F3. Hujjat generatsiyasi
- F3.1 Turlari: tilxat, tushuntirish xati, ariza, shikoyat, shartnoma, kelishuv, ishonchnoma, pretenziya, e'tiroz, da'vo arizasi (kengaytiriladigan shablonlar ro'yxati).
- F3.2 AI turini aniqlaydi, yetishmagan maydonlarni ketma-ket so'raydi (FSM).
- F3.3 Chiqish: DOCX (+PDF), "Mening hujjatlarim"ga saqlanadi.

### F4. Jarima ballari
- F4.1 Qaror/bayonnoma rasm yoki PDF → OCR → maydonlar (sana, modda, summa, organ).
- F4.2 Xulosa: bekor qilish imkoniyati, shikoyat muddatidan qancha qoldi.
- F4.3 Shikoyat arizasi generatsiyasi (F3 orqali).

### F5. Huquqshunosga murojaat (yagona huquqshunos)
- F5.1 Mijoz qadamlari: telefon (tasdiqlangan bo'lsa o'tkazib yuboriladi) → hudud → ishning qisqa mazmuni (matn/ovoz/fayl; xulosa faqat shu murojaatdagi xabarlardan tuziladi, F18.3) → qulay aloqa vaqti/usuli.
- F5.2 Murojaat darhol huquqshunosga yetkaziladi: Telegram'da (huquqshunos chati yoki xizmat guruhi) karta (ism, telefon, hudud, ish xulosasi, ilovalar) + tugmalar: Qabul qilaman / Rad etaman / Qo'ng'iroq qildim.
- F5.3 Mijozga holat xabarlari: "Qabul qilindi", "Huquqshunos siz bilan bog'lanadi", "Rad etildi" (sabab bilan, ixtiyoriy).
- F5.4 Konsultatsiya narxi va to'lovi (ixtiyoriy, admin'da sozlanadi): bepul yoki pullik konsultatsiya; to'lov havolasi.
- F5.5 Murojaatlar tarixi admin panelda (holatlar: yangi / qabul / bog'lanildi / yopildi / rad).
- F5.6 Ish vaqtidan tashqari kelgan murojaatga avtomatik javob ("ertaga 9:00 dan keyin bog'lanadi").

### F6. Huquqshunos ish vositalari (faqat bot egasi uchun, admin rolida)
Ro'yxatdan o'tish, tariflar, oferta va litsenziya tekshiruvi **yo'q**. Vositalar faqat bot egasiga ochiq:
- F6.1 **Ish tahlili**: delo PDF'lar → Fabula, Kvalifikatsiya, Dalillar, Buzilishlar, Himoya pozitsiyalari, Ish rejasi, Sud amaliyoti.
- F6.2 **Qarshi tomon hujjati**: zaif joylar ro'yxati + e'tiroz loyihasi DOCX.
- F6.3 **Majlisga tayyorgarlik**: savollar, nutq tezislari.
- F6.4 **Muddatlar**: erkin matndan sana/vaqt ajratish → eslatmalar (−3 kun, −1 kun, o'sha kuni).
- F6.5 **Mijozlar**: F5 murojaatlari asosida mijoz kartalari va ishlar ro'yxati.
- F6.6 Maxfiylik: faylni shifrlash opsiyasi, 30 kunda avto-o'chirish, so'rov bo'yicha o'chirish.

### F7. Biznes: investor va hamkor
- F7.1 Shartlar (NDA, platforma pul o'tkazmaydi, ulush kartalari taqiqi) → Roziman/Rad.
- F7.2 Anketa: ism, rol (investor/loyiha egasi/hamkor), soha, summa, hudud, tavsif.
- F7.3 Moderatsiyadan keyin kartalar lentasi; o'zaro qiziqishda kontakt ochiladi.

### F8. Jobish
- F8.1 Rezyume va vakansiya yaratish (FSM forma).
- F8.2 Moderatsiya, telefon yashirin — ikki tomon rozi bo'lsa ochiladi.
- F8.3 Oldindan pul so'rash taqiqi + shikoyat.
- F8.4 Qidiruv/filtr (hudud, soha, maosh).

### F9. Moliya
- F9.1 Hamyon turlari: shaxsiy, oila (taklif havolasi orqali a'zolar), biznes.
- F9.2 Yozuv: tur (chiqim, kirim, qarz berdim, qarz oldim, qarzimni qaytarishdi, qarzimni to'ladim), summa, kategoriya (14 ta + maxsus), izoh, sana.
- F9.3 Ovoz/matn orqali tez yozish ("taksiga 20 ming").
- F9.4 Hisobotlar: oylik grafik, kategoriyalar ulushi, qarzlar ro'yxati.
- F9.5 Kunlik 21:00 hisobot (yoqish/o'chirish).

### F10. Soliq maslahatchisi
- F10.1 Toifalar: korxona+xodimlar, YaTT/o'zband, jismoniy shaxs.
- F10.2 Profil (yosh, hudud, telefon) → AI hisob-kitob: rejimlarni solishtirish, oylik/yillik tejash raqamlari, risklar.
- F10.3 Pullik obuna (💎) — chuqur tahlil limitlari.

### F11. Xodimlar boshqaruvi
- F11.1 Korxona yaratish, xodimlarni taklif havolasi bilan qo'shish.
- F11.2 Topshiriqlar: erkin matndan (kim, nima, muddat) ajratish, qabul/rad, eslatma, bajarildi hisobot.
- F11.3 Davomat: "Keldim/Ketdim" — Telegram live location bilan geofence tekshiruvi; kunlik hisobot (keldi/kechikdi/kelmadi).
- F11.4 Ish grafigi: PDF/rasm → OCR → har xodimga grafik, rahbar tasdig'i.
- F11.5 Hujjatlar: avtomatik papkalash va qidiruv.
- F11.6 KPI: topshiriqlar muddatida bajarilishi, davomat.
- F11.7 Tariflar xodim soniga qarab (6 bosqich), 5 xodimgacha bepul, yillikda 2 oy bepul.

### F12. Ta'lim
- F12.1 Rollar: talaba, o'quvchi/abituriyent, ustoz, universitet.
- F12.2 Test dvigateli: fanlar; umumiy va mavzulashtirilgan (multi-select hujjatlar/darsliklar); 30 savollik sessiya; A–D; javobdan keyin izoh + modda + lex.uz; "Xato savol" shikoyati; To'xtatish.
- F12.3 Gamifikatsiya: ball, haftalik ball, streak, daraja (Oson→…, 5 ketma-ket to'g'ri), reyting (taxallus 2–20 belgi), duel (tasodifiy/do'st), haftalik limitlar (bepul: 120/120/2), obuna — limitlarni oshirish.
- F12.4 Ko'rsatkichlar: haftalik solishtirish, 14 kunlik grafik.
- F12.5 Esse: mavzu → foydalanuvchi matni → AI baholash mezonlar bo'yicha.
- F12.6 Milliy sertifikat mock: fan/variant, savollar soni, taymer, javoblar varag'i, Rasch-ga taqlid taxminiy ball, har savol izohi; bitta mock 10 000 so'm.
- F12.7 Ustoz: profil sahifasi, guruhlar, dars jadvali, davomat, uy vazifasi, oylik to'lov kuzatuvi, o'quvchi so'rovlari.
- F12.8 Universitet: koordinator havolasi orqali talabalarni ulash, jadval, davomat.

### F13. Mening hujjatlarim
- Yuborilgan/olingan fayllar, qidiruv, qayta yuklash, o'chirish.

### F14. Push kontent
- F14.1 Haftalik huquqiy yangiliklar (dushanba, sozlanadigan vaqt): admin yoki AI-yordamchi tayyorlaydi (Lex.uz yangi hujjatlaridan), moderator tasdiqlaydi; shaxsiy ism bilan.
- F14.2 Kunlik savol / "Bilasizmi?" navbatma-navbat; javob statistikasi.
- F14.3 Har bir turni alohida o'chirish/yoqish.
- F14.4 Broadcast navbati, Telegram limitlariga rioya (~25 xabar/s), bloklaganlarni belgilash.

### F14A. Premium, obunalar va referal
- F14A.1 Umumiy Premium: Light (hafta), Premium (oy), Premium Plus (yil, 2 oy tekin); imtiyozlar: cheksiz savol, hujjat va vaziyat tahlili, davr ichida 1 marta huquqshunos bilan bepul konsultatsiya (F5).
- F14A.2 Bo'lim obunalari (masalan, Soliq Start/Pro/Yillik). Premium ularga bonus daraja beradi.
- F14A.3 Bepul limitlar (masalan, soliq: kuniga 3 savol) va limit tugaganda tarif taklifi.
- F14A.4 Referal: `start=pref_<id>`; do'st faqat telefon + kanal a'zoligi bo'lsa "faol" hisoblanadi; 15/30/45… pog'onalar; do'st chiqib ketsa Premium muzlatiladi; "Do'stlarga yuborish", "Havolani nusxalash", "Yangilash".
- F14A.5 `/premium` buyrug'i.

### F18. Dialog holati (FSM) qoidalari — raqobatchidagi xatolardan kelib chiqib
- F18.1 Har bir bo'lim tugmasi va `/start`, `/menu`, slash-buyruqlar istalgan FSM holatini tozalaydi.
- F18.2 Telefon bir marta tasdiqlangach `users.phone_verified=true`, qayta so'ralmaydi.
- F18.3 Bo'limlar konteksti ajratilgan: murojaat xulosasi faqat shu bo'limdagi xabarlardan tuziladi.
- F18.4 Uzoq ishlov berishda `sendChatAction(typing)` + navbat holati; SLA buzilsa foydalanuvchiga xabar.
- F18.5 Narxlar bitta manbadan (admin), barcha matnlarda bir xil.

### F15. Donat
- Summalar (10/25/50/100 ming), boshqa summa, to'lov provayderlari havolalari, "Yaqinimdan so'rash" (ulashiladigan havola), donorlar ro'yxati, "Keyingi safar" (eslatmani kechiktirish).

### F16. Mini App
- Asosiy menyu (§2 dagi daraxt), 3 tema, til, BackButton integratsiyasi.
- Chat-ko'rinish komponenti (bot dialogini WebApp ichida ko'rsatish, 📎 biriktirish, ovoz).
- Slaydli "Qanday ishlaydi?" taqdimotlari (CMS'dan).
- Moliya, O'quvchi dashboard, Mock test, Tariflar ekranlari.
- `initData` server tomonda tekshiriladi.

### F17. Guruh rejimi
- Bot guruhga qo'shilsa: mention yoki reply orqali savolga javob; xodimlar/ustoz guruhlari bilan integratsiya.

## 5. Admin panel
- Dashboard: DAU/MAU, yangi foydalanuvchilar, telefon ulushi, konversiyalar (savol → huquqshunosga murojaat → konsultatsiya/to'lov), daromad (manba bo'yicha).
- Foydalanuvchilar: qidiruv, rol, blok, tarix.
- Murojaatlar (huquqshunos ish stoli): holat (yangi/qabul/bog'lanildi/yopildi/rad), izohlar, javob vaqti statistikasi.
- Kontent: test savollari (import, "xato savol" shikoyatlari navbati), Bilasizmi, haftalik xabar muharriri, hujjat shablonlari, slaydlar.
- Tariflar va narxlar (Premium, bo'lim obunalari, konsultatsiya narxi), foydalanuvchi ofertasi matnlari (har til).
- Broadcast (segment: til, hudud, rol).
- E'lonlar moderatsiyasi (Jobish, Investor).
- AI loglari va sifat bahosi.

## 6. Ma'lumotlar modeli (asosiy jadvallar)
`users`, `user_roles`, `user_profiles`, `consents` (oferta/shartlar, vaqt, versiya), `channel_checks`, `conversations`, `messages`, `attachments`, `documents`, `doc_templates`, `legal_sources` (+ `legal_chunks` vector), `fines_cases`, `leads` (huquqshunosga murojaatlar), `lead_events` (holat tarixi), `cases` (huquqshunos ishlari), `deadlines`, `reminders`, `investor_profiles`, `deals_cards`, `job_resumes`, `job_vacancies`, `job_matches`, `wallets`, `wallet_members`, `transactions`, `categories`, `tax_profiles`, `companies`, `employees`, `tasks`, `attendance`, `geofences`, `schedules`, `company_files`, `subjects`, `topics`, `questions`, `quiz_sessions`, `quiz_answers`, `question_reports`, `ratings`, `streaks`, `duels`, `essays`, `mock_exams`, `mock_attempts`, `teachers`, `groups`, `group_members`, `universities`, `subscriptions`, `payments`, `donations`, `broadcasts`, `push_settings`.

## 7. Nofunksional talablar
- Javob vaqti: oddiy savol ≤ 10 s, fayl tahlili ≤ 60 s (progress xabari bilan).
- 50 000+ MAU, 100+ RPS cho'qqi; webhook rejimi.
- Shaxsiy ma'lumotlar: O'zbekiston "Shaxsga doir ma'lumotlar to'g'risida"gi qonuniga muvofiqlik (huquqshunos bilan tekshirilsin), shifrlash, saqlash muddatlari, o'chirish so'rovi.
- Huquqshunos materiallari: at-rest shifrlash, 30 kunlik TTL.
- Loglarda telefon/parol maskalanishi.
- AI: manbasiz huquqiy fakt chiqarmaslik (RAG-guard), disclaimer.
- i18n: barcha matnlar lokalizatsiya fayllarida, 9 til, RTL.
- Testlar: pytest, mypy, ruff (AGENTS.md).

## 8. Bosqichlar (tavsiya)
| Bosqich | Tarkib |
|---|---|
| MVP (1) | Onboarding, telefon darvozasi, AI maslahat + RAG + ovoz, hujjat generatsiyasi, jarima tahlili, Mening hujjatlarim, til, Mini App menyu, admin asoslari |
| 2 | Huquqshunosga murojaat (F5) + huquqshunos ish vositalari (F6), Premium/to'lov, haftalik xabar, kunlik savol/Bilasizmi |
| 3 | Test dvigateli, reyting, duel, mock testlar |
| 4 | Moliya, soliq maslahatchisi |
| 5 | Xodimlar boshqaruvi, Jobish, Investor |
| 6 | Ustoz, universitet, guruh rejimi |

## 9. Qabul mezonlari (namuna)
- Fuqaro savol yozsa (matn/ovoz), javobda kamida bitta haqiqiy modda va ishlaydigan lex.uz havola bo'ladi.
- Jarima qarori rasmini yuborganda xulosa + shikoyat DOCX olinadi.
- Mijoz murojaat yuborganda huquqshunosga 10 soniya ichida karta (ism, telefon, xulosa, ilovalar) keladi; huquqshunos "Qabul qilaman" bosganda mijozga holat xabari boradi.
- Botda "Men huquqshunosman" / huquqshunos ro'yxatdan o'tish oqimi mavjud emas.
- Haftalik xabarni o'chirgan foydalanuvchiga keyingi dushanba xabar bormaydi.
- Test javobidan keyin izoh, manba va "Xato savol" tugmasi chiqadi; shikoyat admin navbatiga tushadi.
- Davomat "Keldim" tugmasi geofence tashqarisida rad etiladi.
- Mini App `initData` imzosiz so'rovni rad etadi.
