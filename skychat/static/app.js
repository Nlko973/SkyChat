const messages = document.querySelector("#messages");
const composer = document.querySelector("#composer");
const text = document.querySelector("#text");
const error = document.querySelector("#error");
const connection = document.querySelector("#connection");
const phoneLink = document.querySelector("#phone-link");
const diagnosticsText = document.querySelector("#diagnostics-text");
const sendButton = composer.querySelector("button");
const previewDetails = document.querySelector("#preview-details");
const ocrPreview = document.querySelector("#ocr-preview");
let socket;
let pendingText = null;

const accessToken = new URLSearchParams(location.search).get("token") || localStorage.getItem("skychat-token") || "";
previewDetails.open = true;
previewDetails.addEventListener("toggle", () => {
  if (previewDetails.open) ocrPreview.src = `/ocr-preview.mjpg?token=${encodeURIComponent(accessToken)}&t=${Date.now()}`;
  else ocrPreview.src = "";
});

fetch("/api/connection")
  .then((response) => response.json())
  .then(({ url }) => { phoneLink.href = url; phoneLink.textContent = url; })
  .catch(() => { phoneLink.textContent = "Не удалось получить ссылку подключения"; });

fetch("/api/connections")
  .then((response) => response.json())
  .then(({ urls }) => {
    if (urls.length > 1) {
      phoneLink.textContent = `${urls[0]} (другие адреса: ${urls.slice(1).join(", ")})`;
    }
  })
  .catch(() => {});

function refreshDiagnostics() {
  fetch("/health")
    .then((response) => response.json())
    .then((health) => {
      const ocr = health.ocr || {};
      diagnosticsText.textContent = [
        `Окно Sky активно: ${health.window_active ? "да" : "нет"}`,
        `OCR: ${ocr.last_success ? "работает" : "ошибка"}`,
        `Причина: ${ocr.last_error || "нет ошибок"}`,
        `Ссылка телефона: ${health.connection || "не определена"}`,
        `Лог: ${health.log_file || "logs/skychat.log"}`
      ].join("\n");
    })
    .catch((cause) => { diagnosticsText.textContent = `Не удалось получить диагностику: ${cause}`; });
}
refreshDiagnostics();
setInterval(refreshDiagnostics, 3000);

function addMessage(message) {
  const item = document.createElement("article");
  item.className = `message ${message.author}`;
  item.textContent = message.text;
  const time = document.createElement("time");
  time.textContent = new Date(message.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  item.append(time);
  messages.append(item);
  messages.scrollTop = messages.scrollHeight;
}

function connect() {
  const token = accessToken;
  if (token) localStorage.setItem("skychat-token", token);
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${protocol}://${location.host}/ws?token=${encodeURIComponent(token)}`);
  socket.onopen = () => { connection.textContent = "Онлайн"; connection.className = "online"; error.textContent = ""; };
  socket.onclose = () => {
    connection.textContent = "Отключено";
    connection.className = "offline";
    pendingText = null;
    sendButton.disabled = false;
    setTimeout(connect, 2000);
  };
  socket.onerror = () => { error.textContent = "Не удалось подключиться к SkyChat."; };
  socket.onmessage = ({ data }) => {
    const event = JSON.parse(data);
    if (event.type === "history") event.messages.forEach(addMessage);
    if (event.type === "message") {
      addMessage(event.message);
      if (event.message.author === "player" && event.message.text === pendingText) {
        pendingText = null;
        text.value = "";
        sendButton.disabled = false;
      }
    }
    if (event.type === "error") {
      error.textContent = event.error;
      pendingText = null;
      sendButton.disabled = false;
    }
  };
}

composer.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = text.value.trim();
  if (!value || pendingText || !socket || socket.readyState !== WebSocket.OPEN) return;
  pendingText = value;
  sendButton.disabled = true;
  socket.send(JSON.stringify({ type: "send_message", text: value }));
});
connect();
