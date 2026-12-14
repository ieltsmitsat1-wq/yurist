// Telegram Mini App: the client's request to the lawyer, and its payment. The server checks
// Telegram's initData on every call and talks to the payment service itself, so this page holds
// no secrets and trusts nothing it is told.
(function () {
  "use strict";

  var TEXTS = {
    uz: {
      title: "Huquqshunosga murojaat",
      lead: "To'rt qisqa qadam, huquqshunos siz bilan bog'lanadi.",
      pay_title: "To'lov",
      pay_lead: "Murojaat №{id} qabul qilindi. Endi to'lovni amalga oshiring.",
      region: "Qaysi hududdasiz?",
      visit: "Maslahatni qanday olasiz?",
      summary: "Ishingizni qisqacha yozing",
      summary_ph: "Masalan: ijara shartnomasi bo'yicha nizo, uy egasi garovni qaytarmayapti...",
      files: "Hujjat yoki rasm",
      optional: "ixtiyoriy",
      add_files: "Fayl qo'shish",
      contact: "Qachon bog'lanish qulay?",
      send: "Murojaatni yuborish",
      sending: "Yuborilmoqda...",
      remove: "O'chirish",
      chars: "{n} / {max}",
      files_hint: "Ko'pi bilan {n} ta fayl, har biri {mb} MB gacha.",
      need_summary: "Ishingizni qisqacha yozing.",
      need_contact: "Bog'lanish vaqtini tanlang.",
      too_many_files: "Fayllar soni chegarasiga yetdingiz.",
      file_too_large: "Fayl juda katta: {name}",
      file_type: "Bu turdagi faylni yuborib bo'lmaydi: {name}",
      phone_required: "Avval botda telefon raqamingizni yuboring, so'ng formani qayta oching.",
      consent_required: "Avval botda foydalanish shartlarini qabul qiling, so'ng formani qayta oching.",
      too_many_requests: "Juda tez-tez urinildi. Birozdan so'ng qayta urinib ko'ring.",
      expired: "Forma eskirgan. Botdagi tugma orqali qayta oching.",
      failed: "Yuborishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
      outside: "Bu forma Telegram ichida ochiladi. Botdagi «📝 Formani ochish» tugmasini bosing.",
      accepted: "№{id} qabul qilindi",
      exact: "Aynan shu summani o'tkazing, aks holda to'lov avtomatik tasdiqlanmaydi.",
      card: "Karta raqami",
      copy: "Nusxa olish",
      copied: "Nusxa olindi",
      how1: "Karta raqami va summadan nusxa oling.",
      how2: "Bank ilovangizda shu kartaga aynan ko'rsatilgan summani o'tkazing.",
      how3: "Shu oynaga qayting: to'lov o'zi tasdiqlanadi.",
      waiting: "To'lov kutilmoqda. Pul tushishi bilan avtomatik tasdiqlanadi.",
      paid_title: "To'lov qabul qilindi",
      paid_text: "Murojaat №{id}. Huquqshunos tez orada siz bilan bog'lanadi.",
      sent_title: "Murojaat №{id} qabul qilindi",
      sent_text: "Huquqshunos siz bilan bog'lanadi.",
      price_note: "Narx: {price}. To'lov tartibini huquqshunos aytadi.",
      timeout_title: "To'lov vaqti tugadi",
      timeout_text: "To'lov 5 daqiqa ichida tushmadi. Qayta urinib ko'ring.",
      timeout_extra: "Pulni o'tkazgan bo'lsangiz, huquqshunosga murojaat №{id} ni ayting.",
      pay_error_title: "To'lovni hozir ochib bo'lmadi",
      pay_error_text: "Birozdan so'ng qayta urinib ko'ring. Murojaatingiz №{id} saqlangan.",
      retry: "Qayta urinish",
      close: "Yopish",
      sum: "so'm"
    },
    ru: {
      title: "Обращение к юристу",
      lead: "Четыре коротких шага, и юрист свяжется с вами.",
      pay_title: "Оплата",
      pay_lead: "Обращение №{id} принято. Теперь оплатите его.",
      region: "В каком вы регионе?",
      visit: "Как получить консультацию?",
      summary: "Кратко опишите ситуацию",
      summary_ph: "Например: спор по договору аренды, хозяин не возвращает залог...",
      files: "Документ или фото",
      optional: "необязательно",
      add_files: "Добавить файл",
      contact: "Когда удобно связаться?",
      send: "Отправить обращение",
      sending: "Отправляем...",
      remove: "Удалить",
      chars: "{n} / {max}",
      files_hint: "Не больше {n} файлов, каждый до {mb} МБ.",
      need_summary: "Кратко опишите ситуацию.",
      need_contact: "Выберите время связи.",
      too_many_files: "Достигнут лимит файлов.",
      file_too_large: "Файл слишком большой: {name}",
      file_type: "Такой файл отправить нельзя: {name}",
      phone_required: "Сначала отправьте номер телефона в боте, затем откройте форму снова.",
      consent_required: "Сначала примите условия использования в боте, затем откройте форму снова.",
      too_many_requests: "Слишком много попыток подряд. Попробуйте чуть позже.",
      expired: "Форма устарела. Откройте её снова кнопкой в боте.",
      failed: "Не удалось отправить. Попробуйте чуть позже.",
      outside: "Эта форма открывается в Telegram. Нажмите «📝 Открыть форму» в боте.",
      accepted: "№{id} принято",
      exact: "Переведите именно эту сумму, иначе оплата не подтвердится автоматически.",
      card: "Номер карты",
      copy: "Копировать",
      copied: "Скопировано",
      how1: "Скопируйте номер карты и сумму.",
      how2: "В приложении банка переведите на эту карту ровно указанную сумму.",
      how3: "Вернитесь сюда: оплата подтвердится сама.",
      waiting: "Ждём оплату. Она подтвердится автоматически, как только деньги поступят.",
      paid_title: "Оплата получена",
      paid_text: "Обращение №{id}. Юрист скоро свяжется с вами.",
      sent_title: "Обращение №{id} принято",
      sent_text: "Юрист свяжется с вами.",
      price_note: "Стоимость: {price}. Порядок оплаты подскажет юрист.",
      timeout_title: "Время оплаты истекло",
      timeout_text: "Деньги не поступили за 5 минут. Попробуйте ещё раз.",
      timeout_extra: "Если вы уже перевели деньги, сообщите юристу номер обращения №{id}.",
      pay_error_title: "Не удалось открыть оплату",
      pay_error_text: "Попробуйте чуть позже. Ваше обращение №{id} сохранено.",
      retry: "Попробовать снова",
      close: "Закрыть",
      sum: "сум"
    }
  };

  var POLL_MS = 3000;
  var API = "/api/v1/webapp/lawyer-request";
  var options = JSON.parse(document.getElementById("form-options").textContent);
  var tg = window.Telegram && window.Telegram.WebApp;
  var initData = tg ? tg.initData : "";
  var lang = "uz";
  var chosenFiles = [];
  var choice = { visit: "phone", contact: null };
  var requestId = null;
  var sending = false;
  var payment = { deadline: 0, total: 0, poll: null, tick: null, busy: false };

  var $ = function (id) { return document.getElementById(id); };
  var t = function (key, vars) {
    var text = TEXTS[lang][key] || key;
    Object.keys(vars || {}).forEach(function (k) { text = text.split("{" + k + "}").join(vars[k]); });
    return text;
  };
  var haptic = function (kind) {
    if (tg && tg.HapticFeedback) { tg.HapticFeedback.notificationOccurred(kind); }
  };
  var digits = function (value) { return String(value).replace(/\D/g, ""); };
  var money = function (value) { return digits(value).replace(/\B(?=(\d{3})+(?!\d))/g, " "); };
  var cardText = function (value) {
    var raw = String(value).replace(/\s/g, "");
    return /^\d+$/.test(raw) ? raw.replace(/(\d{4})(?=\d)/g, "$1 ") : raw;
  };

  // --- screens ---------------------------------------------------------------

  function show(screen, step) {
    ["loading", "form", "pay", "done"].forEach(function (id) { $(id).hidden = id !== screen; });
    var withHeader = screen === "form" || screen === "pay";
    $("hero").hidden = !withHeader;
    syncMainButton(screen === "form");
    $("steps").hidden = !withHeader && screen !== "done";
    var bars = $("steps").children;
    for (var i = 0; i < bars.length; i++) { bars[i].className = i < step ? "on" : ""; }
    window.scrollTo(0, 0);
  }

  // Inside Telegram the form is sent with Telegram's own bottom button, like native bots;
  // the page's button stays as the fallback for clients without it.
  var mainButton = tg && tg.MainButton && tg.isVersionAtLeast && tg.isVersionAtLeast("6.0") ? tg.MainButton : null;

  function syncMainButton(visible) {
    if (!mainButton) { return; }
    $("submit").hidden = true;
    if (visible) {
      mainButton.setText(t("send"));
      mainButton.show();
    } else {
      mainButton.hideProgress();
      mainButton.hide();
    }
  }

  function setBusy(busy) {
    var button = $("submit");
    button.disabled = busy;
    button.textContent = busy ? t("sending") : t("send");
    if (!mainButton) { return; }
    if (busy) {
      mainButton.disable();
      mainButton.showProgress(false);
    } else {
      mainButton.hideProgress();
      mainButton.enable();
    }
  }

  function header(title, lead) {
    $("hero-title").textContent = title;
    $("hero-lead").textContent = lead;
  }

  function result(opts) {
    $("done-icon").textContent = opts.ok ? "✓" : "!";
    $("done-icon").className = opts.ok ? "result-icon" : "result-icon warn";
    $("done-title").textContent = opts.title || "";
    $("done-title").hidden = !opts.title;
    $("done-text").textContent = opts.text || "";
    $("done-extra").textContent = opts.extra || "";
    $("done-extra").hidden = !opts.extra;
    $("done-retry").textContent = t("retry");
    $("done-retry").hidden = !opts.retry;
    $("done-close").textContent = t("close");
    $("done-close").hidden = opts.closable === false;
    show("done", opts.step || 0);
    if (opts.step === 0) { $("steps").hidden = true; }
    if (tg && tg.disableClosingConfirmation) { tg.disableClosingConfirmation(); }
  }

  function notice(text) { result({ ok: false, text: text, step: 0, closable: !!tg }); }

  function toast(text) {
    var el = $("toast");
    el.textContent = text;
    el.className = "toast show";
    clearTimeout(el._timer);
    el._timer = setTimeout(function () { el.className = "toast"; }, 1500);
  }

  function showError(text) {
    $("error").textContent = text;
    $("error").hidden = !text;
    if (text) { haptic("error"); $("error").scrollIntoView({ behavior: "smooth", block: "center" }); }
  }

  // --- form --------------------------------------------------------------------

  function toggleGroup(container, labels, selected, onPick, className) {
    container.textContent = "";
    labels.forEach(function (label, idx) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = className;
      button.textContent = label;
      button.setAttribute("aria-pressed", String(idx === selected));
      button.addEventListener("click", function () {
        Array.prototype.forEach.call(container.children, function (el, i) {
          el.setAttribute("aria-pressed", String(i === idx));
        });
        if (tg && tg.HapticFeedback) { tg.HapticFeedback.selectionChanged(); }
        onPick(idx);
      });
      container.appendChild(button);
    });
  }

  function updateVisit() {
    var offersOffice = options.officeRegions.indexOf(Number($("region").value)) !== -1;
    $("visit-field").hidden = !offersOffice;
  }

  function updateCount() {
    $("summary-count").textContent = t("chars", { n: $("summary").value.length, max: options.maxSummary });
  }

  function sizeText(bytes) {
    return bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  function renderFiles() {
    var list = $("file-list");
    list.textContent = "";
    chosenFiles.forEach(function (file, idx) {
      var li = document.createElement("li");
      var icon = document.createElement("span");
      icon.textContent = /\.(jpe?g|png|webp|heic)$/i.test(file.name) ? "🖼" : "📄";
      var name = document.createElement("span");
      name.className = "fname";
      name.textContent = file.name;
      var size = document.createElement("span");
      size.className = "fsize";
      size.textContent = sizeText(file.size);
      var remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", t("remove"));
      remove.addEventListener("click", function () { chosenFiles.splice(idx, 1); renderFiles(); });
      li.appendChild(icon);
      li.appendChild(name);
      li.appendChild(size);
      li.appendChild(remove);
      list.appendChild(li);
    });
  }

  function addFiles(fileList) {
    showError("");
    var allowed = options.accept.split(",");
    Array.prototype.forEach.call(fileList, function (file) {
      var dot = file.name.lastIndexOf(".");
      var ext = dot === -1 ? "" : file.name.slice(dot).toLowerCase();
      if (chosenFiles.length >= options.maxFiles) { showError(t("too_many_files")); return; }
      if (allowed.indexOf(ext) === -1) { showError(t("file_type", { name: file.name })); return; }
      if (file.size > options.maxFileBytes) { showError(t("file_too_large", { name: file.name })); return; }
      chosenFiles.push(file);
    });
    renderFiles();
  }

  function renderForm(saved) {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-t]").forEach(function (el) { el.textContent = t(el.dataset.t); });
    header(t("title"), t("lead"));
    var select = $("region");
    options.regions[lang].forEach(function (name, idx) {
      var opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = name;
      select.appendChild(opt);
    });
    select.value = String(saved === null || saved === undefined ? 0 : saved);
    toggleGroup($("visit-options"), [options.visitLabels.phone[lang], options.visitLabels.office[lang]], 0,
      function (idx) { choice.visit = idx === 1 ? "office" : "phone"; }, "");
    toggleGroup($("contact-options"), options.contactTimes[lang], -1,
      function (idx) { choice.contact = idx; showError(""); }, "chip");
    $("summary").maxLength = options.maxSummary;
    $("summary").placeholder = t("summary_ph");
    $("files").accept = options.accept;
    $("files-hint").textContent = t("files_hint", {
      n: options.maxFiles, mb: Math.round(options.maxFileBytes / 1048576)
    });
    updateVisit();
    updateCount();
    show("form", 1);
  }

  function errorText(detail) {
    if (detail === "summary_required") { return t("need_summary"); }
    if (["phone_required", "consent_required", "too_many_requests", "too_many_files"].indexOf(detail) !== -1) { return t(detail); }
    if (detail === "Expired init data" || detail === "Invalid init data") { return t("expired"); }
    return t("failed");
  }

  function post(path, body) {
    body = body || new FormData();
    body.append("init_data", initData);
    return fetch(path, { method: "POST", body: body }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return { ok: res.ok, status: res.status, data: data };
      });
    });
  }

  function submit(event) {
    event.preventDefault();
    showError("");
    var summary = $("summary").value.trim();
    if (!summary) { showError(t("need_summary")); $("summary").focus(); return; }
    if (choice.contact === null) { showError(t("need_contact")); return; }

    var body = new FormData();
    body.append("region", $("region").value);
    body.append("visit", $("visit-field").hidden ? "phone" : choice.visit);
    body.append("summary", summary);
    body.append("contact_time", String(choice.contact));
    chosenFiles.forEach(function (file) { body.append("files", file, file.name); });

    if (sending) { return; }
    var reset = function () { sending = false; setBusy(false); };
    sending = true;
    setBusy(true);
    post(API, body).then(function (res) {
      if (!res.ok) { showError(errorText(res.data.detail)); reset(); return; }
      reset();
      haptic("success");
      requestId = res.data.id;
      if (res.data.payable) { startPayment(); return; }
      result({
        ok: true, step: 3,
        title: t("sent_title", { id: requestId }),
        text: t("sent_text"),
        extra: res.data.price ? t("price_note", { price: res.data.price }) : ""
      });
    }).catch(function () { showError(t("failed")); reset(); });
  }

  // --- payment -----------------------------------------------------------------

  function stopPayment() {
    clearInterval(payment.poll);
    clearInterval(payment.tick);
    payment.poll = payment.tick = null;
  }

  function startPayment() {
    stopPayment();
    show("loading", 2);
    post(API + "/" + requestId + "/payment").then(function (res) {
      if (!res.ok) { payError(res.data.detail); return; }
      handleStatus(res.data, true);
    }).catch(function () { payError(); });
  }

  function payError(detail) {
    stopPayment();
    result({
      ok: false, step: 2, retry: true,
      title: t("pay_error_title"),
      text: detail === "too_many_requests" ? t("too_many_requests") : t("pay_error_text", { id: requestId })
    });
  }

  function renderPayment(data) {
    header(t("pay_title"), t("pay_lead", { id: requestId }));
    $("pay-badge").textContent = "✓ " + t("accepted", { id: requestId });
    $("pay-amount").textContent = "";
    $("pay-amount").appendChild(document.createTextNode(money(data.amount) + " "));
    var unit = document.createElement("small");
    unit.textContent = t("sum");
    $("pay-amount").appendChild(unit);
    $("pay-sum-plain").textContent = money(data.amount);
    $("pay-card").textContent = cardText(data.card_number);
    $("copy-amount").onclick = function () { copy(digits(data.amount)); };
    $("copy-card").onclick = function () { copy(String(data.card_number).replace(/\s/g, "")); };
    payment.total = Math.max(1, data.expires_in);
    payment.deadline = Date.now() + data.expires_in * 1000;
    show("pay", 2);
    if (tg && tg.enableClosingConfirmation) { tg.enableClosingConfirmation(); }
  }

  function tick() {
    var left = Math.max(0, Math.round((payment.deadline - Date.now()) / 1000));
    $("pay-time").textContent = Math.floor(left / 60) + ":" + ("0" + (left % 60)).slice(-2);
    $("pay-bar").style.width = Math.round((left / payment.total) * 100) + "%";
  }

  function handleStatus(data, fresh) {
    if (data.status === "paid") {
      stopPayment();
      haptic("success");
      result({ ok: true, step: 3, title: t("paid_title"), text: t("paid_text", { id: requestId }) });
      return;
    }
    if (data.status === "pending") {
      if (fresh) {
        renderPayment(data);
        tick();
        payment.tick = setInterval(tick, 1000);
        payment.poll = setInterval(checkStatus, POLL_MS);
      }
      return;
    }
    stopPayment();
    haptic("warning");
    result({
      ok: false, step: 2, retry: true,
      title: t("timeout_title"),
      text: t("timeout_text"),
      extra: t("timeout_extra", { id: requestId })
    });
  }

  function checkStatus() {
    if (payment.busy || !requestId) { return; }
    payment.busy = true;
    post(API + "/" + requestId + "/payment/status").then(function (res) {
      if (res.ok && payment.poll) { handleStatus(res.data, false); }
    }).catch(function () { /* a lost poll is retried on the next tick */ }).then(function () {
      payment.busy = false;
    });
  }

  function copy(text) {
    var done = function () { toast(t("copied")); haptic("success"); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
    } else {
      fallbackCopy(text);
      done();
    }
  }

  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (e) { /* nothing more to try */ }
    document.body.removeChild(area);
  }

  // --- start -------------------------------------------------------------------

  if (tg) {
    tg.ready();
    var applyScheme = function () {
      document.documentElement.setAttribute("data-scheme", tg.colorScheme === "dark" ? "dark" : "light");
    };
    applyScheme();
    if (tg.onEvent) { tg.onEvent("themeChanged", applyScheme); }
    tg.expand();
    if (tg.setHeaderColor) { try { tg.setHeaderColor("secondary_bg_color"); } catch (e) { /* old client */ } }
    if (tg.setBackgroundColor) { try { tg.setBackgroundColor("secondary_bg_color"); } catch (e) { /* old client */ } }
  }
  if (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code === "ru") {
    lang = "ru";
  }
  if (!initData) { notice(t("outside")); return; }

  $("region").addEventListener("change", updateVisit);
  $("summary").addEventListener("input", updateCount);
  $("files").addEventListener("change", function (e) { addFiles(e.target.files); e.target.value = ""; });
  $("form").addEventListener("submit", submit);
  if (mainButton) { mainButton.onClick(function () { submit({ preventDefault: function () {} }); }); }
  $("done-retry").addEventListener("click", startPayment);
  $("done-close").addEventListener("click", function () { if (tg) { tg.close(); } });
  // coming back from the bank app: check at once instead of waiting for the next poll
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden && payment.poll) { checkStatus(); }
  });

  post(API + "/session").then(function (res) {
    if (!res.ok) { notice(errorText(res.data.detail)); return; }
    lang = res.data.lang === "ru" ? "ru" : "uz";
    if (!res.data.has_phone) { notice(t("phone_required")); return; }
    if (res.data.has_consent === false) { notice(t("consent_required")); return; }
    renderForm(res.data.region);
  }).catch(function () { notice(t("failed")); });
})();
