// Telegram Mini App: the client's request to the lawyer. The server checks Telegram's
// initData on every call, so this page holds no secrets and trusts nothing it is told.
(function () {
  "use strict";

  var TEXTS = {
    uz: {
      title: "👤 Huquqshunosga murojaat",
      lead: "Formani to'ldiring, huquqshunos siz bilan bog'lanadi.",
      region: "Qaysi hududdasiz?",
      visit: "Maslahatni qanday olishni xohlaysiz?",
      summary: "Ishingizni qisqacha yozing",
      files: "Hujjat yoki rasm (ixtiyoriy)",
      add_files: "📎 Fayl qo'shish",
      contact: "Siz bilan qachon va qanday bog'lanish qulay?",
      send: "Yuborish",
      sending: "Yuborilmoqda...",
      sent: "✅ Murojaatingiz №{id} huquqshunosga yuborildi. Tasdiq va keyingi qadamlar chatda.",
      remove: "O'chirish",
      chars: "{n} / {max} belgi",
      files_hint: "Ko'pi bilan {n} ta fayl, har biri {mb} MB gacha.",
      need_summary: "Ishingizni qisqacha yozing.",
      need_contact: "Bog'lanish vaqtini tanlang.",
      too_many_files: "Fayllar soni chegarasiga yetdingiz.",
      file_too_large: "Fayl juda katta: {name}",
      file_type: "Bu turdagi faylni yuborib bo'lmaydi: {name}",
      phone_required: "Avval botda telefon raqamingizni yuboring, so'ng formani qayta oching.",
      too_many_requests: "Murojaatlar juda tez-tez yuborildi. Birozdan so'ng qayta urinib ko'ring.",
      expired: "Forma eskirgan. Botdagi tugma orqali qayta oching.",
      failed: "Murojaatni yuborishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
      outside: "Bu forma Telegram ichida ochiladi. Botdagi «📝 Formani ochish» tugmasini bosing."
    },
    ru: {
      title: "👤 Обращение к юристу",
      lead: "Заполните форму, и юрист свяжется с вами.",
      region: "В каком вы регионе?",
      visit: "Как вам удобнее получить консультацию?",
      summary: "Кратко опишите ситуацию",
      files: "Документ или фото (необязательно)",
      add_files: "📎 Добавить файл",
      contact: "Когда и как с вами удобнее связаться?",
      send: "Отправить",
      sending: "Отправляем...",
      sent: "✅ Ваше обращение №{id} отправлено юристу. Подтверждение и дальнейшие шаги — в чате.",
      remove: "Удалить",
      chars: "{n} / {max} символов",
      files_hint: "Не больше {n} файлов, каждый до {mb} МБ.",
      need_summary: "Кратко опишите ситуацию.",
      need_contact: "Выберите время связи.",
      too_many_files: "Достигнут лимит файлов.",
      file_too_large: "Файл слишком большой: {name}",
      file_type: "Такой файл отправить нельзя: {name}",
      phone_required: "Сначала отправьте номер телефона в боте, затем откройте форму снова.",
      too_many_requests: "Слишком много обращений подряд. Попробуйте чуть позже.",
      expired: "Форма устарела. Откройте её снова кнопкой в боте.",
      failed: "Не удалось отправить обращение. Попробуйте чуть позже.",
      outside: "Эта форма открывается в Telegram. Нажмите «📝 Открыть форму» в боте."
    }
  };

  var options = JSON.parse(document.getElementById("form-options").textContent);
  var tg = window.Telegram && window.Telegram.WebApp;
  var initData = tg ? tg.initData : "";
  var lang = "uz";
  var chosenFiles = [];

  var $ = function (id) { return document.getElementById(id); };
  var t = function (key, vars) {
    var text = TEXTS[lang][key] || key;
    Object.keys(vars || {}).forEach(function (k) { text = text.split("{" + k + "}").join(vars[k]); });
    return text;
  };

  function showNotice(text) {
    $("form").hidden = true;
    $("notice").textContent = text;
    $("notice").hidden = false;
  }

  function showError(text) {
    $("error").textContent = text;
    $("error").hidden = !text;
    if (text && tg && tg.HapticFeedback) { tg.HapticFeedback.notificationOccurred("error"); }
  }

  function radioGroup(container, name, labels, checkedIdx) {
    container.textContent = "";
    labels.forEach(function (label, idx) {
      var row = document.createElement("label");
      row.className = "choice";
      var input = document.createElement("input");
      input.type = "radio";
      input.name = name;
      input.value = String(idx);
      input.checked = idx === checkedIdx;
      var span = document.createElement("span");
      span.textContent = label;
      row.appendChild(input);
      row.appendChild(span);
      container.appendChild(row);
    });
  }

  function checkedValue(name) {
    var input = document.querySelector('input[name="' + name + '"]:checked');
    return input ? input.value : null;
  }

  function updateVisit() {
    var idx = Number($("region").value);
    var offersOffice = options.officeRegions.indexOf(idx) !== -1;
    $("visit-field").hidden = !offersOffice;
  }

  function updateCount() {
    $("summary-count").textContent = t("chars", { n: $("summary").value.length, max: options.maxSummary });
  }

  function renderFiles() {
    var list = $("file-list");
    list.textContent = "";
    chosenFiles.forEach(function (file, idx) {
      var li = document.createElement("li");
      var name = document.createElement("span");
      name.textContent = file.name;
      var remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = t("remove");
      remove.addEventListener("click", function () { chosenFiles.splice(idx, 1); renderFiles(); });
      li.appendChild(name);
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

  function render(saved) {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-t]").forEach(function (el) { el.textContent = t(el.dataset.t); });
    var select = $("region");
    options.regions[lang].forEach(function (name, idx) {
      var opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = name;
      select.appendChild(opt);
    });
    select.value = String(saved === null || saved === undefined ? 0 : saved);
    radioGroup($("visit-options"), "visit", [options.visitLabels.phone[lang], options.visitLabels.office[lang]], 0);
    radioGroup($("contact-options"), "contact_time", options.contactTimes[lang], -1);
    $("summary").maxLength = options.maxSummary;
    $("files").accept = options.accept;
    $("files-hint").textContent = t("files_hint", {
      n: options.maxFiles, mb: Math.round(options.maxFileBytes / 1048576)
    });
    updateVisit();
    updateCount();
    $("form").hidden = false;
  }

  function errorText(detail) {
    var known = ["phone_required", "too_many_requests", "too_many_files", "summary_required"];
    if (detail === "summary_required") { return t("need_summary"); }
    if (known.indexOf(detail) !== -1) { return t(detail); }
    if (detail === "Expired init data" || detail === "Invalid init data") { return t("expired"); }
    return t("failed");
  }

  function post(path, body) {
    return fetch(path, { method: "POST", body: body }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return { ok: res.ok, data: data };
      });
    });
  }

  function submit(event) {
    event.preventDefault();
    showError("");
    var summary = $("summary").value.trim();
    if (!summary) { showError(t("need_summary")); return; }
    var contact = checkedValue("contact_time");
    if (contact === null) { showError(t("need_contact")); return; }

    var body = new FormData();
    body.append("init_data", initData);
    body.append("region", $("region").value);
    body.append("visit", $("visit-field").hidden ? "phone" : (checkedValue("visit") === "1" ? "office" : "phone"));
    body.append("summary", summary);
    body.append("contact_time", contact);
    chosenFiles.forEach(function (file) { body.append("files", file, file.name); });

    var button = $("submit");
    button.disabled = true;
    button.textContent = t("sending");
    post("/api/v1/webapp/lawyer-request", body).then(function (res) {
      if (res.ok) {
        if (tg && tg.HapticFeedback) { tg.HapticFeedback.notificationOccurred("success"); }
        showNotice(t("sent", { id: res.data.id }));
        setTimeout(function () { if (tg) { tg.close(); } }, 2500);
        return;
      }
      showError(errorText(res.data.detail));
      button.disabled = false;
      button.textContent = t("send");
    }).catch(function () {
      showError(t("failed"));
      button.disabled = false;
      button.textContent = t("send");
    });
  }

  if (tg) { tg.ready(); tg.expand(); }
  if (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code === "ru") {
    lang = "ru";
  }
  if (!initData) { showNotice(t("outside")); return; }

  $("region").addEventListener("change", updateVisit);
  $("summary").addEventListener("input", updateCount);
  $("files").addEventListener("change", function (e) { addFiles(e.target.files); e.target.value = ""; });
  $("form").addEventListener("submit", submit);

  var start = new FormData();
  start.append("init_data", initData);
  post("/api/v1/webapp/lawyer-request/session", start).then(function (res) {
    if (!res.ok) { showNotice(errorText(res.data.detail)); return; }
    lang = res.data.lang === "ru" ? "ru" : "uz";
    if (!res.data.has_phone) { showNotice(t("phone_required")); return; }
    render(res.data.region);
  }).catch(function () { showNotice(t("failed")); });
})();
