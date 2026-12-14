// Telegram Mini App «Ishim holati»: the client's own cases, requests, payments and documents.
// The server checks Telegram's initData on every call and decides whose data to return,
// so this page holds no secrets and asks for nobody's data by ID. Every value from the server
// is put on the page as text (textContent), never as HTML.
(function () {
  "use strict";

  var TEXTS = {
    uz: {
      title: "Ishim holati",
      lead: "Ishingiz, murojaatlaringiz va to'lovlaringiz bir joyda.",
      matters: "Ishlarim",
      requests: "Murojaatlarim",
      payments: "To'lovlarim",
      documents: "Hujjatlarim",
      case_no: "Ish №{n}",
      next: "Keyingi sana",
      today: "Bugun",
      tomorrow: "Ertaga",
      in_days: "{n} kundan keyin",
      request_no: "Murojaat №{id}",
      sent_by_me: "Siz yuborgan",
      from_lawyer: "Sizga tayyorlangan",
      send: "Chatga yuborish",
      sent: "Hujjat chatga yuborildi",
      empty_title: "Hozircha ochiq ish yo'q",
      empty_text: "Huquqshunos ishingizni ochgach, uning holati va keyingi sud sanasi shu yerda ko'rinadi.",
      unknown: "Avval botda /start bosing, so'ng bu oynani qayta oching.",
      expired: "Oyna eskirgan. Botdagi tugma orqali qayta oching.",
      outside: "Bu sahifa Telegram ichida ochiladi. Botdagi «📂 Ishim holati» tugmasini bosing.",
      too_many_requests: "Juda tez-tez urinildi. Birozdan so'ng qayta urinib ko'ring.",
      failed: "Ma'lumotni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring.",
      sum: "so'm"
    },
    ru: {
      title: "Статус моего дела",
      lead: "Ваше дело, обращения и оплаты в одном месте.",
      matters: "Мои дела",
      requests: "Мои обращения",
      payments: "Мои оплаты",
      documents: "Мои документы",
      case_no: "Дело №{n}",
      next: "Следующая дата",
      today: "Сегодня",
      tomorrow: "Завтра",
      in_days: "через {n} дн.",
      request_no: "Обращение №{id}",
      sent_by_me: "Отправлен вами",
      from_lawyer: "Подготовлен для вас",
      send: "Отправить в чат",
      sent: "Документ отправлен в чат",
      empty_title: "Открытых дел пока нет",
      empty_text: "Когда юрист откроет ваше дело, здесь появятся его статус и дата следующего заседания.",
      unknown: "Сначала нажмите /start в боте, затем откройте это окно снова.",
      expired: "Окно устарело. Откройте его снова кнопкой в боте.",
      outside: "Эта страница открывается внутри Telegram. Нажмите в боте кнопку «📂 Статус моего дела».",
      too_many_requests: "Слишком много попыток. Попробуйте чуть позже.",
      failed: "Не удалось загрузить данные. Попробуйте чуть позже.",
      sum: "сум"
    }
  };

  var API = "/api/v1/webapp/case-status";
  var tg = window.Telegram && window.Telegram.WebApp;
  var initData = tg ? tg.initData : "";
  var lang = "uz";
  var toastTimer = null;

  var $ = function (id) { return document.getElementById(id); };
  var t = function (key, vars) {
    var text = TEXTS[lang][key] || key;
    Object.keys(vars || {}).forEach(function (k) { text = text.split("{" + k + "}").join(vars[k]); });
    return text;
  };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    return node;
  }

  function post(path) {
    var body = new FormData();
    body.append("init_data", initData);
    return fetch(path, { method: "POST", body: body }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return { ok: res.ok, status: res.status, data: data };
      });
    });
  }

  function errorText(detail) {
    if (detail === "Expired init data" || detail === "Invalid init data") { return t("expired"); }
    if (detail === "too_many_requests") { return t("too_many_requests"); }
    return t("failed");
  }

  function notice(text) {
    var content = $("content");
    content.textContent = "";
    content.appendChild(el("div", "notice", text));
  }

  function toast(text) {
    var node = $("toast");
    node.textContent = text;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { node.hidden = true; }, 2600);
  }

  function money(amount) {
    return String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " " + t("sum");
  }

  function badgeClass(kind, status) {
    var map = {
      matter: { open: "", closed: "muted" },
      request: { "new": "warn", accepted: "", called: "", rejected: "bad", closed: "muted" },
      payment: { pending: "warn", completed: "ok", failed: "bad", refunded: "muted" }
    };
    return "badge " + ((map[kind] || {})[status] || "");
  }

  function section(title) {
    var content = $("content");
    content.appendChild(el("div", "section-title", title));
  }

  function whenText(days) {
    if (days === 0) { return t("today"); }
    if (days === 1) { return t("tomorrow"); }
    return t("in_days", { n: days });
  }

  function renderMatters(matters) {
    var content = $("content");
    if (!matters.length) {
      var empty = el("div", "card empty");
      empty.appendChild(el("div", "big", "🗂"));
      empty.appendChild(el("div", "title", t("empty_title")));
      empty.appendChild(el("div", "meta", t("empty_text")));
      content.appendChild(empty);
      return;
    }
    section(t("matters"));
    matters.forEach(function (m) {
      var card = el("div", "card");
      var row = el("div", "row");
      var left = el("div");
      left.appendChild(el("div", "title", m.title));
      var meta = [];
      if (m.case_number) { meta.push(t("case_no", { n: m.case_number })); }
      if (m.court) { meta.push(m.court); }
      if (meta.length) { left.appendChild(el("div", "meta", meta.join(" · "))); }
      row.appendChild(left);
      row.appendChild(el("span", badgeClass("matter", m.status), m.status_label));
      card.appendChild(row);

      if (m.next_date) {
        var next = el("div", "next");
        next.appendChild(el("div", "next-icon", "📅"));
        var info = el("div");
        info.appendChild(el("b", null, (m.next_date_label || t("next")) + ": " + m.next_date));
        if (m.days_left !== null && m.days_left !== undefined) {
          info.appendChild(el("span", null, whenText(m.days_left)));
        }
        next.appendChild(info);
        card.appendChild(next);
      }
      content.appendChild(card);
    });
  }

  function renderList(title, items, build) {
    if (!items.length) { return; }
    section(title);
    var card = el("div", "card");
    items.forEach(function (item) { card.appendChild(build(item)); });
    $("content").appendChild(card);
  }

  function requestRow(r) {
    var row = el("div", "row");
    var left = el("div");
    left.appendChild(el("div", "title", t("request_no", { id: r.id })));
    left.appendChild(el("div", "meta", [r.date, r.summary].filter(Boolean).join(" · ")));
    row.appendChild(left);
    row.appendChild(el("span", badgeClass("request", r.status), r.status_label));
    return row;
  }

  function paymentRow(p) {
    var row = el("div", "row");
    var left = el("div");
    left.appendChild(el("div", "amount", money(p.amount)));
    left.appendChild(el("div", "meta", [p.date, p.method_label].filter(Boolean).join(" · ")));
    row.appendChild(left);
    row.appendChild(el("span", badgeClass("payment", p.status), p.status_label));
    return row;
  }

  function documentRow(d) {
    var row = el("div", "row");
    var left = el("div");
    left.appendChild(el("div", "title", "📄 " + d.title));
    left.appendChild(el("div", "meta", [d.date, d.sent_by_me ? t("sent_by_me") : t("from_lawyer")].join(" · ")));
    row.appendChild(left);
    var button = el("button", "link-btn", t("send"));
    button.type = "button";
    button.addEventListener("click", function () {
      button.disabled = true;
      post(API + "/documents/" + encodeURIComponent(d.id) + "/send").then(function (res) {
        if (res.ok) {
          toast(t("sent"));
          if (tg && tg.HapticFeedback) { tg.HapticFeedback.notificationOccurred("success"); }
        } else {
          toast(errorText(res.data.detail));
        }
      }).catch(function () { toast(t("failed")); })
        .then(function () { button.disabled = false; });
    });
    row.appendChild(button);
    return row;
  }

  function render(data) {
    lang = data.lang === "ru" ? "ru" : "uz";
    document.documentElement.lang = lang;
    document.title = t("title");
    $("title").textContent = t("title");
    $("lead").textContent = t("lead");
    $("content").textContent = "";
    if (!data.known) { notice(t("unknown")); return; }
    renderMatters(data.matters || []);
    renderList(t("requests"), data.requests || [], requestRow);
    renderList(t("payments"), data.payments || [], paymentRow);
    renderList(t("documents"), data.documents || [], documentRow);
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
  $("title").textContent = t("title");
  $("lead").textContent = t("lead");
  if (!initData) { notice(t("outside")); return; }

  post(API).then(function (res) {
    if (!res.ok) { notice(errorText(res.data.detail)); return; }
    render(res.data);
  }).catch(function () { notice(t("failed")); });
})();
