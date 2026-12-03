const thread = document.querySelector("#thread");
const clips = document.querySelector("#clips");
const form = document.querySelector("#ask");
const questionBox = document.querySelector("#question");
const send = document.querySelector("#send");
const count = document.querySelector("#count");
const span = document.querySelector("#span");

let conversationId = sessionStorage.getItem("desk-conversation") || "";
let busy = false;

const dateFmt = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
});

loadStats();

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    questionBox.value = chip.dataset.question || "";
    questionBox.focus();
    form.requestSubmit();
  });
});

questionBox.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const question = questionBox.value.trim();
  if (question.length < 2) return;
  const filters = readFilters();
  appendUser(question, filters);
  questionBox.value = "";
  setBusy(true);
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({
        question,
        conversation_id: conversationId || null,
        date_from: filters.dateFrom || null,
        date_to: filters.dateTo || null,
        company: filters.company || null,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      appendError(payload.detail || "The desk could not read that question.");
      return;
    }
    conversationId = payload.conversation_id || conversationId;
    if (conversationId) sessionStorage.setItem("desk-conversation", conversationId);
    appendAnswer(payload);
    renderClips(payload.citations || []);
  } catch (error) {
    appendError("The desk could not be reached.");
  } finally {
    setBusy(false);
    questionBox.focus();
  }
});

function readFilters() {
  return {
    dateFrom: document.querySelector("#date_from").value,
    dateTo: document.querySelector("#date_to").value,
    company: document.querySelector("#company").value.trim(),
  };
}

function setBusy(state) {
  busy = state;
  send.disabled = state;
  send.textContent = state ? "Reading the file" : "Ask the desk";
}

function appendUser(question, filters) {
  const item = document.createElement("li");
  item.className = "dispatch user";
  const who = document.createElement("p");
  who.className = "who";
  who.textContent = "Asked";
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.textContent = question;
  item.append(who, bubble);
  const notes = [];
  if (filters.company) notes.push(filters.company);
  if (filters.dateFrom) notes.push("from " + filters.dateFrom);
  if (filters.dateTo) notes.push("to " + filters.dateTo);
  if (notes.length) {
    const line = document.createElement("p");
    line.className = "filters-note";
    line.textContent = notes.join(" · ");
    item.append(line);
  }
  thread.append(item);
  item.scrollIntoView({ block: "nearest" });
}

function appendAnswer(payload) {
  const item = document.createElement("li");
  item.className = "dispatch answer";
  const who = document.createElement("p");
  who.className = "who";
  who.textContent = "The desk";
  item.append(who);
  if (payload.abstained) {
    const stamp = document.createElement("div");
    stamp.className = "stamp";
    stamp.textContent = "Not in the file";
    item.append(stamp);
  }
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  renderMarkedText(bubble, payload.answer || "");
  item.append(bubble);
  if (!payload.abstained) {
    const mode = document.createElement("span");
    mode.className = "mode";
    mode.textContent = payload.mode === "model"
      ? "Model draft, kept only where it matches the clips"
      : "Written from the clips";
    item.append(mode);
  }
  thread.append(item);
  item.scrollIntoView({ block: "nearest" });
}

function appendError(message) {
  const item = document.createElement("li");
  item.className = "dispatch error";
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.textContent = message;
  item.append(bubble);
  thread.append(item);
}

function renderMarkedText(node, text) {
  const pattern = /\[(\d+)\]/g;
  let cursor = 0;
  let match = pattern.exec(text);
  while (match) {
    node.append(document.createTextNode(text.slice(cursor, match.index)));
    const sup = document.createElement("sup");
    sup.className = "cite";
    sup.textContent = match[1];
    const target = "clip-" + match[1];
    sup.addEventListener("click", () => {
      const card = document.getElementById(target);
      if (card) card.scrollIntoView({ block: "nearest" });
    });
    node.append(sup);
    cursor = match.index + match[0].length;
    match = pattern.exec(text);
  }
  node.append(document.createTextNode(text.slice(cursor)));
}

function renderClips(citations) {
  clips.replaceChildren();
  if (!citations.length) {
    const empty = document.createElement("p");
    empty.className = "clips-empty";
    empty.textContent = "No clip was used. The archive did not cover that question.";
    clips.append(empty);
    return;
  }
  citations.forEach((citation) => {
    const card = document.createElement("article");
    card.className = "clip";
    card.id = "clip-" + citation.n;
    const no = document.createElement("p");
    no.className = "clip-no";
    no.textContent = "Clip " + citation.n + (citation.section ? " · " + citation.section : "");
    const title = document.createElement("h2");
    const href = mintUrl(citation.url);
    if (href) {
      const link = document.createElement("a");
      link.href = href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = citation.title || href;
      title.append(link);
    } else {
      title.textContent = citation.title || "Untitled";
    }
    const meta = document.createElement("p");
    meta.className = "meta";
    meta.textContent = [citation.author, formatDate(citation.published_at)].filter(Boolean).join(" · ");
    const excerpt = document.createElement("p");
    excerpt.className = "excerpt";
    excerpt.textContent = citation.excerpt || "";
    card.append(no, title, meta, excerpt);
    clips.append(card);
  });
}

function mintUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol === "https:" && url.hostname === "www.livemint.com") return url.href;
  } catch (error) {
    return "";
  }
  return "";
}

function formatDate(value) {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value.slice(0, 10);
  return dateFmt.format(parsed);
}

async function loadStats() {
  try {
    const response = await fetch("/api/stats");
    if (!response.ok) return;
    const stats = await response.json();
    count.textContent = String(stats.articles ?? "0");
    if (stats.oldest && stats.newest) {
      span.textContent = formatDate(stats.oldest) + " – " + formatDate(stats.newest) + " IST";
    } else {
      span.textContent = "archive not collected yet";
    }
  } catch (error) {
    span.textContent = "archive offline";
  }
}
