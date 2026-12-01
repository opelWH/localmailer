"use strict";

const app = {
  state: null,
  csrf: "",
  filter: "all",
  busy: false,
  browserQueue: [],
  currentBrowserMessage: null,
  pollTimer: null,
};

const statusLabels = {
  pending: "W kolejce",
  sent: "Wysłano",
  replied: "Odpowiedź",
  error: "Błąd",
  test: "Test OK",
  opened: "Otwarte w Gmailu",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function toast(title, detail = "", error = false) {
  const item = el("div", `toast${error ? " error" : ""}`);
  item.append(el("strong", "", title), el("span", "", detail));
  document.getElementById("toast-region").append(item);
  window.setTimeout(() => item.remove(), 6500);
}

function setBusy(value) {
  app.busy = value;
  document.body.classList.toggle("loading", value);
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.method === "POST") headers["X-CSRF-Token"] = app.csrf;
  const response = await fetch(path, { ...options, headers });
  const result = await response.json().catch(() => ({ ok: false, error: "Nieprawidłowa odpowiedź serwera." }));
  if (!response.ok || result.ok === false) throw new Error(result.error || `Błąd HTTP ${response.status}`);
  return result;
}

async function post(path, data = {}) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

function formatDate(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("pl-PL", { dateStyle: "short", timeStyle: "short" }).format(date);
}

function renderStats() {
  const stats = app.state.stats;
  document.getElementById("stat-pending").textContent = (stats.pending || 0) + (stats.test || 0) + (stats.error || 0) + (stats.opened || 0);
  document.getElementById("stat-sent").textContent = stats.sent || 0;
  document.getElementById("stat-replied").textContent = stats.replied || 0;
  document.getElementById("stat-error").textContent = stats.error || 0;
  const label = document.getElementById("mode-label");
  const dot = document.getElementById("mode-dot");
  if (app.state.send_mode === "auto") {
    label.textContent = app.state.auto_ready ? "Automat - przeglądarka klika Wyślij" : "Automat - brak Playwright/Chrome";
    dot.classList.toggle("live", app.state.auto_ready);
    document.getElementById("send-selected").textContent = "Wyślij automatycznie";
  } else if (app.state.send_mode === "browser") {
    label.textContent = "Ręcznie - Ty klikasz Wyślij w Gmailu";
    dot.classList.add("live");
    document.getElementById("send-selected").textContent = "Otwórz w Gmailu";
  } else {
    label.textContent = app.state.dry_run ? "Test SMTP - bez wysyłania" : "SMTP LIVE - wysyłka aktywna";
    dot.classList.toggle("live", !app.state.dry_run);
    document.getElementById("send-selected").textContent = "Wyślij zaznaczone";
  }
}

function renderAccounts() {
  const grid = document.getElementById("account-grid");
  grid.replaceChildren();
  app.state.accounts.forEach((account) => {
    const card = el("article", `account-card${app.state.next_account === account.id ? " next" : ""}`);
    card.dataset.index = String(account.id);
    const top = el("div", "account-top");
    const usesBrowser = app.state.send_mode === "browser" || app.state.send_mode === "auto";
    const browserReady = usesBrowser && Boolean(account.email);
    const ready = browserReady || account.configured;
    const readiness = usesBrowser
      ? (browserReady ? "Profil przeglądarki gotowy" : "Brak adresu konta")
      : (account.configured ? "SMTP + IMAP gotowe" : "Wymaga konfiguracji");
    top.append(
      el("span", `account-status${ready ? " ready" : ""}`, readiness),
      el("span", "account-pill", String(account.id)),
    );
    const heading = el("h3", "", account.label);
    const email = el("p", "account-email", account.email || "Brak adresu Gmail w pliku .env");
    const button = el("button", "button secondary compact", "Otwórz Gmail");
    button.type = "button";
    button.addEventListener("click", () => openAccount(account.id));
    card.append(top, heading, email, button);
    grid.append(card);
  });
  document.getElementById("rotation-beam").style.transform = `translateX(${(app.state.next_account - 1) * 100}%)`;
}

function isSendable(message) {
  return ["pending", "error", "test"].includes(message.status);
}

function matchesFilter(message) {
  if (app.filter === "all") return true;
  if (app.filter === "pending") return isSendable(message);
  return message.status === app.filter;
}

function previewMessage(message) {
  document.getElementById("preview-subject").textContent = message.subject;
  document.getElementById("preview-meta").textContent = `${message.recipient} · konto ${message.account_id}${message.company ? ` · ${message.company}` : ""}`;
  document.getElementById("preview-body").textContent = message.body;
  document.getElementById("preview-dialog").showModal();
}

async function resetMessage(id) {
  try {
    setBusy(true);
    await post("/api/reset", { id });
    toast("Wiadomość wróciła do kolejki");
    await refresh();
  } catch (error) {
    toast("Nie udało się zmienić statusu", error.message, true);
  } finally {
    setBusy(false);
  }
}

function renderMessages() {
  const body = document.getElementById("message-rows");
  body.replaceChildren();
  const messages = app.state.messages.filter(matchesFilter);
  document.getElementById("empty-state").hidden = messages.length > 0;

  messages.forEach((message) => {
    const row = document.createElement("tr");
    row.dataset.status = message.status;

    const selectCell = el("td", "select-col");
    if (isSendable(message)) {
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.className = "message-checkbox";
      checkbox.value = message.id;
      checkbox.setAttribute("aria-label", `Zaznacz wiadomość do ${message.recipient}`);
      selectCell.append(checkbox);
    }

    const recipient = el("td", "recipient");
    recipient.append(el("strong", "", message.company || message.recipient));
    if (message.company) recipient.append(el("small", "", message.recipient));

    const content = el("td", "message-cell");
    content.append(el("span", "subject-line", message.subject), el("span", "message-snippet", message.body));

    const accountCell = el("td");
    accountCell.append(el("span", "account-pill", String(message.account_id)));

    const statusCell = el("td");
    const status = el("span", `status ${message.status}`, statusLabels[message.status] || message.status);
    if (message.error) status.title = message.error;
    statusCell.append(status);

    const dateValue = message.replied_at || message.sent_at || message.created_at;
    const dateCell = el("td", "date-cell", formatDate(dateValue));

    const actions = el("td", "row-actions");
    const preview = el("button", "icon-button", "⌕");
    preview.type = "button";
    preview.title = "Podgląd";
    preview.addEventListener("click", () => previewMessage(message));
    actions.append(preview);
    if (["error", "test", "opened"].includes(message.status)) {
      const reset = el("button", "icon-button", "↺");
      reset.type = "button";
      reset.title = "Przywróć do kolejki";
      reset.addEventListener("click", () => resetMessage(message.id));
      actions.append(reset);
    }
    row.append(selectCell, recipient, content, accountCell, statusCell, dateCell, actions);
    body.append(row);
  });
  document.getElementById("select-all").checked = false;
}

function renderAuto() {
  const panel = document.getElementById("auto-panel");
  const auto = app.state.auto || {};
  const show = app.state.send_mode === "auto" && Boolean(auto.running || auto.finished_at);
  panel.hidden = !show;
  document.getElementById("send-selected").disabled = Boolean(auto.running);
  if (!show) return;
  const total = auto.total || 0;
  const done = auto.done || 0;
  document.getElementById("auto-title").textContent = auto.running ? "Wysyłka automatyczna trwa" : "Wysyłka automatyczna zakończona";
  let now = "";
  if (auto.running && auto.current) now = `Teraz: ${auto.current} (${auto.account})`;
  else if (auto.running && auto.next_in !== undefined) now = `Następna wiadomość za ${auto.next_in} s`;
  document.getElementById("auto-meta").textContent =
    `${done}/${total} · wysłane ${auto.sent || 0} · błędy ${auto.failed || 0} · pominięte ${auto.skipped || 0}${now ? " · " + now : ""}`;
  document.getElementById("auto-bar").style.width = total ? `${Math.round((done / total) * 100)}%` : "0%";
  document.getElementById("auto-log").textContent = (auto.log || []).slice().reverse().join("\n");
  document.getElementById("auto-stop").hidden = !auto.running;
}

function render() {
  renderStats();
  renderAccounts();
  renderMessages();
  renderAuto();
}

async function refresh() {
  const state = await api("/api/state");
  app.state = state;
  app.csrf = state.csrf;
  render();
  window.clearTimeout(app.pollTimer);
  if (state.auto && state.auto.running) app.pollTimer = window.setTimeout(() => refresh().catch(() => {}), 2000);
}

async function importDisk() {
  try {
    setBusy(true);
    const result = await post("/api/import-disk", { replace: true });
    const details = [`Dodano: ${result.added}`, `pominięto duplikaty: ${result.skipped}`];
    if (result.validation_errors.length) details.push(`błędy wierszy: ${result.validation_errors.join("; ")}`);
    toast("Excel został wczytany", details.join(" · "), result.validation_errors.length > 0);
    await refresh();
  } catch (error) {
    toast("Nie udało się wczytać Excela", error.message, true);
  } finally {
    setBusy(false);
  }
}

async function uploadWorkbook(file) {
  if (!file || !file.name.toLowerCase().endsWith(".xlsx")) {
    toast("Wybierz plik .xlsx", "Inne formaty nie są obsługiwane.", true);
    return;
  }
  try {
    setBusy(true);
    const result = await api("/api/upload", {
      method: "POST",
      headers: {
        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "X-Filename": file.name,
        "X-Replace-Queue": "true",
      },
      body: await file.arrayBuffer(),
    });
    const detail = `Dodano ${result.added}; duplikaty ${result.skipped}; błędy ${result.validation_errors.length}.`;
    toast("Nowy plik jest gotowy", detail, result.validation_errors.length > 0);
    await refresh();
  } catch (error) {
    toast("Import nie powiódł się", error.message, true);
  } finally {
    setBusy(false);
    document.getElementById("file-input").value = "";
  }
}

function selectedIds() {
  return [...document.querySelectorAll(".message-checkbox:checked")].map((checkbox) => Number(checkbox.value));
}

async function openNextCompose() {
  if (!app.browserQueue.length) {
    app.currentBrowserMessage = null;
    const dialog = document.getElementById("compose-dialog");
    if (dialog.open) dialog.close();
    toast("Kolejka przeglądarkowa zakończona", "Panel nie wysłał niczego samodzielnie.");
    await refresh();
    return;
  }
  const id = app.browserQueue.shift();
  try {
    setBusy(true);
    const result = await post("/api/open-compose", { id });
    app.currentBrowserMessage = id;
    document.getElementById("compose-subject").textContent = result.subject;
    document.getElementById("compose-meta").textContent = `${result.recipient} · profil ${result.account} · pozostało ${app.browserQueue.length}`;
    const dialog = document.getElementById("compose-dialog");
    if (!dialog.open) dialog.showModal();
    toast("Wiadomość otwarta w Chromium", result.message);
    await refresh();
  } catch (error) {
    app.currentBrowserMessage = null;
    toast("Nie udało się otworzyć Gmaila", error.message, true);
  } finally {
    setBusy(false);
  }
}

async function startAuto() {
  const ids = selectedIds();
  const sendable = app.state.messages.filter(isSendable);
  const count = ids.length || sendable.length;
  if (!count) {
    toast("Brak wiadomości do wysłania");
    return;
  }
  if (!app.state.auto_ready) {
    toast("Tryb auto nie jest gotowy", "Zainstaluj Playwright (pip install playwright) i Chrome albo Edge.", true);
    return;
  }
  const scope = ids.length ? "zaznaczone wiadomości" : "całą kolejkę";
  const pause = `${app.state.auto_min_delay}-${app.state.auto_max_delay} s`;
  const limit = app.state.daily_limit ? `, limit ${app.state.daily_limit} dziennie na konto` : "";
  const question = `Wysłać automatycznie ${scope} (${count})?\n\n`
    + `Przeglądarka sama otworzy Gmaila w profilu każdego konta i kliknie Wyślij. `
    + `Przerwa między mailami: ${pause}${limit}.\n\n`
    + `Zamknij wcześniej ręcznie otwarte okna Chrome tych kont.`;
  if (!window.confirm(question)) return;
  try {
    setBusy(true);
    const result = await post("/api/auto-start", { ids });
    toast("Wysyłka automatyczna ruszyła", `Wiadomości: ${result.total}`);
    await refresh();
  } catch (error) {
    toast("Nie udało się uruchomić wysyłki", error.message, true);
  } finally {
    setBusy(false);
  }
}

async function stopAuto() {
  try {
    await post("/api/auto-stop");
    toast("Zatrzymuję", "Bieżąca wiadomość zostanie dokończona.");
    await refresh();
  } catch (error) {
    toast("Nie udało się zatrzymać", error.message, true);
  }
}

async function sendSelected() {
  if (app.state.send_mode === "auto") {
    await startAuto();
    return;
  }
  if (app.state.send_mode !== "browser") {
    toast("Wysyłka SMTP nie ma przycisku w panelu", "Ustaw MAILER_SEND_MODE=auto albo browser, albo użyj /api/send.", true);
    return;
  }
  const ids = selectedIds();
  const sendable = app.state.messages.filter(isSendable).sort((a, b) => a.id - b.id);
  const allCount = sendable.length;
  if (!allCount) {
    toast("Brak nowych wiadomości do otwarcia");
    return;
  }
  const count = ids.length || allCount;
  const scope = ids.length ? "zaznaczone" : "całą kolejkę";
  if (!window.confirm(`Otworzyć ${scope} (${count}) po jednej w odpowiednich profilach Chromium? Panel nie kliknie Wyślij za Ciebie.`)) return;
  app.browserQueue = ids.length ? ids : sendable.map((message) => message.id);
  await openNextCompose();
}

async function resolveCompose(wasSent) {
  if (!app.currentBrowserMessage) return;
  const id = app.currentBrowserMessage;
  app.currentBrowserMessage = null;
  try {
    setBusy(true);
    if (wasSent) {
      await post("/api/mark-browser-sent", { id });
      toast("Oznaczono jako wysłane");
    } else {
      await post("/api/reset", { id });
      toast("Wiadomość wróciła do kolejki");
    }
    await refresh();
    await openNextCompose();
  } catch (error) {
    toast("Nie udało się zapisać statusu", error.message, true);
  } finally {
    setBusy(false);
  }
}

async function checkReplies() {
  try {
    setBusy(true);
    const result = await post("/api/check-replies");
    toast("Sprawdzono skrzynki", `Wysłane: ${result.checked} · nowe odpowiedzi: ${result.found}`, result.errors.length > 0);
    if (result.errors.length) toast("Nie wszystkie konta sprawdzono", result.errors.join(" | "), true);
    await refresh();
  } catch (error) {
    toast("Nie udało się sprawdzić odpowiedzi", error.message, true);
  } finally {
    setBusy(false);
  }
}

async function openAccount(accountId) {
  try {
    const result = await post("/api/open-account", { account_id: accountId });
    toast("Chromium", result.message);
  } catch (error) {
    toast("Nie udało się otworzyć profilu", error.message, true);
  }
}

function bindEvents() {
  document.getElementById("import-disk").addEventListener("click", importDisk);
  document.getElementById("send-selected").addEventListener("click", sendSelected);
  document.getElementById("check-replies").addEventListener("click", checkReplies);
  document.getElementById("auto-stop").addEventListener("click", stopAuto);
  document.getElementById("file-input").addEventListener("change", (event) => uploadWorkbook(event.target.files[0]));
  document.getElementById("select-all").addEventListener("change", (event) => {
    document.querySelectorAll(".message-checkbox").forEach((checkbox) => { checkbox.checked = event.target.checked; });
  });
  document.querySelectorAll(".filter").forEach((button) => button.addEventListener("click", () => {
    document.querySelectorAll(".filter").forEach((item) => item.classList.remove("active"));
    button.classList.add("active");
    app.filter = button.dataset.filter;
    renderMessages();
  }));
  const zone = document.getElementById("drop-zone");
  ["dragenter", "dragover"].forEach((name) => zone.addEventListener(name, (event) => {
    event.preventDefault(); zone.classList.add("drag");
  }));
  ["dragleave", "drop"].forEach((name) => zone.addEventListener(name, (event) => {
    event.preventDefault(); zone.classList.remove("drag");
  }));
  zone.addEventListener("drop", (event) => uploadWorkbook(event.dataTransfer.files[0]));
  document.getElementById("open-config").addEventListener("click", async () => {
    try { const result = await post("/api/open-config"); toast("Konfiguracja", result.message); }
    catch (error) { toast("Nie udało się otworzyć konfiguracji", error.message, true); }
  });
  document.getElementById("close-preview").addEventListener("click", () => document.getElementById("preview-dialog").close());
  document.getElementById("compose-sent").addEventListener("click", () => resolveCompose(true));
  document.getElementById("compose-not-sent").addEventListener("click", () => resolveCompose(false));
  document.getElementById("close-compose").addEventListener("click", () => {
    app.browserQueue = [];
    app.currentBrowserMessage = null;
    document.getElementById("compose-dialog").close();
    refresh();
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  bindEvents();
  try { await refresh(); }
  catch (error) { toast("Panel nie może połączyć się z serwerem", error.message, true); }
});
