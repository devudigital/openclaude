"use strict";

/* ---------- element refs ---------- */

const $ = (sel, root = document) => root.querySelector(sel);

const el = {
  sidebar: $("#sidebar"),
  sidebarBackdrop: $("#sidebar-backdrop"),
  convList: $("#conv-list"),
  convSearch: $("#conv-search"),
  newChatBtn: $("#new-chat-btn"),
  settingsBtn: $("#settings-btn"),
  themeBtn: $("#theme-btn"),
  themeLabel: $("#theme-label"),
  menuBtn: $("#menu-btn"),
  sidebarClose: $("#sidebar-close"),
  chatTitle: $("#chat-title"),
  deleteChatBtn: $("#delete-chat-btn"),
  exportChatBtn: $("#export-chat-btn"),
  chatScroll: $("#chat-scroll"),
  emptyState: $("#empty-state"),
  greeting: $("#greeting"),
  messages: $("#messages"),
  composer: $("#composer"),
  input: $("#input"),
  sendBtn: $("#send-btn"),
  attachBtn: $("#attach-btn"),
  micBtn: $("#mic-btn"),
  fileInput: $("#file-input"),
  attachmentsBox: $("#attachments"),
  modelBtn: $("#model-btn"),
  modelLabel: $("#model-label"),
  modelPopover: $("#model-popover"),
  settingsBackdrop: $("#settings-backdrop"),
  settingsClose: $("#settings-close"),
  providerList: $("#provider-list"),
  addProviderBtn: $("#add-provider-btn"),
  providerForm: $("#provider-form"),
  pfName: $("#pf-name"),
  pfKind: $("#pf-kind"),
  pfUrl: $("#pf-url"),
  pfKey: $("#pf-key"),
  pfTest: $("#pf-test"),
  pfNote: $("#pf-note"),
  pfCancel: $("#pf-cancel"),
  pfSave: $("#pf-save"),
  systemPrompt: $("#system-prompt"),
  saveSystemBtn: $("#save-system-btn"),
  accessSection: $("#access-section"),
  logoutBtn: $("#logout-btn"),
  toast: $("#toast"),
};

const state = {
  conversations: [],
  current: null,
  streaming: false,
  controller: null,
  providers: [],
  models: {},          // providerId -> [{id, name}] | null (failed to load)
  selection: null,     // { providerId, model, label }
  pinned: true,
  editingProviderId: null,
  searchQuery: "",
  attachments: [],     // { mediaType, data, dataUrl, name }
};

const MAX_IMAGES = 4;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_DOCS = 3;
const MAX_DOC_BYTES = 10 * 1024 * 1024;
const DOC_TYPES = {
  txt: "text/plain",
  md: "text/markdown",
  markdown: "text/markdown",
  csv: "text/csv",
  json: "application/json",
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};
const DOC_ICON =
  '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>';

const STORAGE = {
  theme: "openclaude.theme",
  selection: "openclaude.selection",
};

const DEFAULT_BASE_URLS = {
  anthropic: "https://api.anthropic.com",
  openai: "https://api.openai.com/v1",
};

/* ---------- helpers ---------- */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (res.status === 401 && path !== "/api/login") {
    window.location.href = "/login";
    throw new Error("Please sign in again.");
  }
  if (!res.ok) throw new Error(await readError(res));
  if (res.status === 204) return null;
  return res.json();
}

async function readError(res) {
  try {
    const data = await res.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map((d) => d.msg || "").join("; ");
  } catch {
    /* not JSON */
  }
  return `Request failed (${res.status})`;
}

let toastTimer = null;
function toast(message) {
  el.toast.textContent = message;
  el.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.toast.hidden = true;
  }, 2600);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.append(ta);
    ta.select();
    try {
      document.execCommand("copy");
      return true;
    } catch {
      return false;
    } finally {
      ta.remove();
    }
  }
}

/* ---------- markdown ---------- */

marked.setOptions({ gfm: true, breaks: true });

function renderMarkdown(container, text, { highlight = true } = {}) {
  const html = marked.parse(text);
  container.innerHTML = DOMPurify.sanitize(html, { USE_PROFILES: { html: true } });

  container.querySelectorAll("a").forEach((a) => {
    a.target = "_blank";
    a.rel = "noopener noreferrer";
  });

  container.querySelectorAll("pre").forEach((pre) => {
    const code = pre.querySelector("code");
    if (!code) return;
    if (highlight) {
      try {
        hljs.highlightElement(code);
      } catch {
        /* ignore highlighting failures */
      }
    }
    const lang = (code.className.match(/language-([\w+#.-]+)/) || [])[1] || "";

    const block = document.createElement("div");
    block.className = "code-block";
    const head = document.createElement("div");
    head.className = "code-head";
    const label = document.createElement("span");
    label.textContent = lang || "code";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "code-copy";
    copyBtn.textContent = "Copy";
    head.append(label, copyBtn);
    pre.replaceWith(block);
    block.append(head, pre);
  });
}

/* ---------- sidebar ---------- */

function groupLabel(iso) {
  const date = new Date(iso);
  const now = new Date();
  const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const days = Math.round((startOfDay(now) - startOfDay(date)) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 8) return "Previous 7 days";
  return "Older";
}

function renderSidebar() {
  el.convList.innerHTML = "";
  if (!state.conversations.length) {
    const empty = document.createElement("div");
    empty.className = "sidebar-empty";
    empty.textContent = state.searchQuery ? "No matching chats" : "No conversations yet";
    el.convList.append(empty);
    return;
  }

  const renderItem = (conv) => {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "conv-item" + (state.current?.id === conv.id ? " active" : "");
    item.dataset.id = conv.id;

    const title = document.createElement("span");
    title.className = "conv-title";
    title.textContent = conv.title;
    title.title = "Double-click to rename";

    const del = document.createElement("span");
    del.className = "conv-del";
    del.setAttribute("role", "button");
    del.setAttribute("aria-label", "Delete conversation");
    del.innerHTML =
      '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6"/></svg>';

    item.append(title, del);
    el.convList.append(item);
  };

  if (state.searchQuery) {
    state.conversations.forEach(renderItem);
    return;
  }

  const groups = new Map();
  for (const conv of state.conversations) {
    const label = groupLabel(conv.updated_at);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(conv);
  }

  for (const [label, items] of groups) {
    const heading = document.createElement("div");
    heading.className = "conv-group";
    heading.textContent = label;
    el.convList.append(heading);
    items.forEach(renderItem);
  }
}

async function loadConversations() {
  state.searchQuery = el.convSearch.value.trim();
  try {
    const qs = state.searchQuery ? `?q=${encodeURIComponent(state.searchQuery)}` : "";
    state.conversations = await api(`/api/conversations${qs}`);
    renderSidebar();
  } catch (err) {
    toast(err.message);
  }
}

function startRename(item, titleEl) {
  const conv = state.conversations.find((c) => c.id === item.dataset.id);
  if (!conv) return;

  const input = document.createElement("input");
  input.className = "conv-rename-input";
  input.value = conv.title;
  input.maxLength = 200;
  titleEl.replaceWith(input);
  input.focus();
  input.select();

  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const value = input.value.trim();
    if (commit && value && value !== conv.title) {
      try {
        const updated = await api(`/api/conversations/${conv.id}`, {
          method: "PATCH",
          body: JSON.stringify({ title: value }),
        });
        conv.title = updated.title;
        if (state.current?.id === conv.id) {
          state.current.title = updated.title;
          el.chatTitle.textContent = updated.title;
        }
      } catch (err) {
        toast(err.message);
      }
    }
    renderSidebar();
  };

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      finish(true);
    } else if (event.key === "Escape") {
      finish(false);
    }
  });
  input.addEventListener("blur", () => finish(true));
}

/* ---------- messages ---------- */

function setEmpty(visible) {
  el.emptyState.hidden = !visible;
}

function clearMessages() {
  el.messages.innerHTML = "";
}

function hasImageAttachment(message) {
  return (message.attachments || []).some(isImageAttachment);
}

function renderMessages(messages) {
  clearMessages();
  setEmpty(messages.length === 0);
  const lastAssistantIndex = messages.findLastIndex((m) => m.role === "assistant");
  messages.forEach((message, index) => {
    if (message.role === "user") {
      appendUserMessage(message);
    } else {
      appendAssistantMessage(
        message,
        index === lastAssistantIndex && !hasImageAttachment(message)
      );
    }
  });
  scrollToBottom(true);
}

function isImageAttachment(att) {
  return /^image\//.test(att.media_type || "");
}

function renderMessageAttachments(attachments) {
  const box = document.createElement("div");
  box.className = "msg-thumbs";
  for (const att of attachments) {
    if (isImageAttachment(att)) {
      if (!att.data && !att.dataUrl) continue;
      const img = document.createElement("img");
      img.src = att.dataUrl || `data:${att.media_type};base64,${att.data}`;
      img.alt = att.name || "image attachment";
      box.append(img);
    } else {
      const chip = document.createElement("div");
      chip.className = "msg-doc";
      chip.innerHTML = DOC_ICON;
      const name = document.createElement("span");
      name.textContent = att.name || "document";
      chip.append(name);
      box.append(chip);
    }
  }
  return box;
}

function appendUserMessage(message) {
  const wrap = document.createElement("div");
  wrap.className = "msg user";
  const body = document.createElement("div");
  body.className = "msg-body";
  if (message.content) {
    const text = document.createElement("div");
    text.className = "msg-text";
    text.textContent = message.content;
    body.append(text);
  }
  const attachments = message.attachments || [];
  if (attachments.length) body.append(renderMessageAttachments(attachments));
  wrap.append(body);
  el.messages.append(wrap);
  return wrap;
}

function iconCopy() {
  return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>';
}

function iconRefresh() {
  return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 12a9 9 0 1 1-2.6-6.4M21 3v6h-6"/></svg>';
}

function iconSpeaker() {
  return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>';
}

function addMessageActions(wrap, text, isLatest) {
  const actions = document.createElement("div");
  actions.className = "msg-actions";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.dataset.action = "copy";
  copyBtn.innerHTML = iconCopy() + "<span>Copy</span>";
  actions.append(copyBtn);

  if ("speechSynthesis" in window) {
    const speakBtn = document.createElement("button");
    speakBtn.type = "button";
    speakBtn.className = "msg-speak";
    speakBtn.dataset.action = "speak";
    speakBtn.innerHTML = iconSpeaker() + "<span>Listen</span>";
    actions.append(speakBtn);
  }

  if (isLatest) {
    const regenBtn = document.createElement("button");
    regenBtn.type = "button";
    regenBtn.dataset.action = "regenerate";
    regenBtn.innerHTML = iconRefresh() + "<span>Retry</span>";
    actions.append(regenBtn);
  }

  wrap._rawText = text;
  wrap.append(actions);
}

function pruneRegenerateButtons() {
  el.messages.querySelectorAll('[data-action="regenerate"]').forEach((btn) => btn.remove());
}

function addUsage(wrap, usage) {
  if (!usage) return;
  const parts = [];
  if (usage.prompt_tokens != null) parts.push(`${usage.prompt_tokens} in`);
  if (usage.completion_tokens != null) parts.push(`${usage.completion_tokens} out`);
  if (!parts.length) return;
  const note = document.createElement("div");
  note.className = "msg-usage";
  note.textContent = `${parts.join(" · ")} tokens`;
  wrap.append(note);
}

function appendAssistantMessage(message, isLatest) {
  const text = message.content || "";
  const wrap = document.createElement("div");
  wrap.className = "msg assistant";
  const body = document.createElement("div");
  body.className = "msg-body markdown";
  renderMarkdown(body, text);
  const attachments = message.attachments || [];
  if (attachments.length) body.append(renderMessageAttachments(attachments));
  wrap.append(body);
  addMessageActions(wrap, text, isLatest);
  addUsage(wrap, message.usage);
  el.messages.append(wrap);
  return wrap;
}

function createStreamingBubble() {
  const wrap = document.createElement("div");
  wrap.className = "msg assistant streaming";
  const body = document.createElement("div");
  body.className = "msg-body markdown";
  wrap.append(body);
  el.messages.append(wrap);
  return { wrap, body };
}

function finalizeStreamingBubble(bubble, text, isLatest = true) {
  bubble.wrap.classList.remove("streaming");
  renderMarkdown(bubble.body, text);
  bubble.wrap.querySelectorAll(".msg-actions, .msg-usage").forEach((node) => node.remove());
  addMessageActions(bubble.wrap, text, isLatest);
}

function showStreamError(bubble, message, { retry = true } = {}) {
  bubble.wrap.classList.remove("streaming");
  bubble.body.className = "msg-body";
  bubble.body.innerHTML = "";
  const box = document.createElement("div");
  box.className = "msg-error";
  const strong = document.createElement("strong");
  strong.textContent = "Something went wrong. ";
  const span = document.createElement("span");
  span.textContent = message;
  box.append(strong, span);
  if (retry) {
    const actions = document.createElement("div");
    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "retry-btn";
    retryBtn.dataset.action = "regenerate";
    retryBtn.textContent = "Try again";
    actions.append(retryBtn);
    box.append(actions);
  }
  bubble.body.append(box);
}

/* ---------- scrolling ---------- */

function scrollToBottom(force = false) {
  if (force || state.pinned) {
    el.chatScroll.scrollTop = el.chatScroll.scrollHeight;
  }
}

el.chatScroll.addEventListener("scroll", () => {
  const distance =
    el.chatScroll.scrollHeight - el.chatScroll.scrollTop - el.chatScroll.clientHeight;
  state.pinned = distance < 80;
});

/* ---------- streaming ---------- */

async function consumeSSE(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const dataLines = raw
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trim());
      if (!dataLines.length) continue;
      try {
        onEvent(JSON.parse(dataLines.join("\n")));
      } catch {
        /* ignore malformed events */
      }
    }
  }
}

async function runStream(url, payload) {
  state.streaming = true;
  updateSendButton();
  state.pinned = true;

  const bubble = createStreamingBubble();
  scrollToBottom(true);

  let text = "";
  let finished = false;
  const controller = new AbortController();
  state.controller = controller;

  const scheduleRender = makeThrottledRender(bubble, () => text, () => scrollToBottom(false));

  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    if (res.status === 401) {
      window.location.href = "/login";
      throw new Error("Please sign in again.");
    }
    if (!res.ok) throw new Error(await readError(res));

    await consumeSSE(res, (event) => {
      switch (event.type) {
        case "meta": {
          state.current = event.conversation;
          el.chatTitle.textContent = event.conversation.title;
          el.deleteChatBtn.hidden = false;
          el.exportChatBtn.hidden = false;
          if (event.created) loadConversations();
          break;
        }
        case "delta": {
          text += event.text;
          scheduleRender();
          break;
        }
        case "done": {
          finished = true;
          const message = event.message || {};
          finalizeStreamingBubble(bubble, text || (message.content ?? ""));
          addUsage(bubble.wrap, message.usage);
          scrollToBottom();
          break;
        }
        case "error": {
          finished = true;
          showStreamError(bubble, event.message);
          break;
        }
      }
    });

    if (!finished) {
      finished = true;
      if (text) {
        finalizeStreamingBubble(bubble, text);
      } else {
        bubble.wrap.remove();
      }
    }
  } catch (err) {
    if (err.name === "AbortError") {
      await reloadCurrentConversation();
    } else if (!finished) {
      showStreamError(bubble, err.message);
    }
  } finally {
    state.streaming = false;
    state.controller = null;
    updateSendButton();
    loadConversations();
  }
}

function makeThrottledRender(bubble, getText, onRender) {
  let scheduled = false;
  return () => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      if (!bubble.wrap.classList.contains("streaming")) return;
      renderMarkdown(bubble.body, getText(), { highlight: false });
      onRender();
    });
  };
}

async function reloadCurrentConversation() {
  if (!state.current) {
    scrollToBottom(true);
    return;
  }
  try {
    const data = await api(`/api/conversations/${state.current.id}`);
    state.current = data.conversation;
    renderMessages(data.messages);
  } catch {
    scrollToBottom(true);
  }
}

function stopGeneration() {
  state.controller?.abort();
}

function updateSendButton() {
  el.sendBtn.classList.toggle("streaming", state.streaming);
  $(".icon-send", el.sendBtn).hidden = state.streaming;
  $(".icon-stop", el.sendBtn).hidden = !state.streaming;
  el.sendBtn.setAttribute("aria-label", state.streaming ? "Stop generating" : "Send message");
}

/* ---------- send / regenerate ---------- */

async function sendMessage() {
  if (state.streaming) return;
  if (recognition && el.micBtn.classList.contains("recording")) {
    recognition.abort();
    setListening(false);
  }
  stopSpeaking();
  const content = el.input.value.trim();
  const attachments = state.attachments.slice();
  if (!content && !attachments.length) return;

  const imageMatch = content.match(/^\/image(?:\s+([\s\S]+))?$/i);
  if (imageMatch) {
    const prompt = (imageMatch[1] || "").trim();
    if (!prompt) {
      toast("Describe the image too, e.g. /image a red fox in snow");
      return;
    }
    await generateImage(prompt);
    return;
  }

  if (!state.selection) {
    toast("Add a provider in Settings to choose a model.");
    openSettings();
    return;
  }

  closeModelPopover();
  pruneRegenerateButtons();
  appendUserMessage({ content, attachments });
  el.input.value = "";
  state.attachments = [];
  renderAttachments();
  autoGrow();
  setEmpty(false);
  state.pinned = true;
  scrollToBottom(true);

  await runStream("/api/chat", {
    conversation_id: state.current?.id ?? null,
    content,
    provider_id: state.selection.providerId,
    model: state.selection.model,
    attachments: attachments.map((a) => ({ media_type: a.mediaType, data: a.data, name: a.name })),
  });
}

async function generateImage(prompt) {
  if (state.streaming) return;
  closeModelPopover();
  pruneRegenerateButtons();
  const userBubble = appendUserMessage({ content: prompt, attachments: [] });
  el.input.value = "";
  state.attachments = [];
  renderAttachments();
  autoGrow();
  setEmpty(false);
  state.pinned = true;
  scrollToBottom(true);

  state.streaming = true;
  updateSendButton();
  const bubble = createStreamingBubble();
  bubble.wrap.classList.add("image-pending");
  bubble.body.textContent = "Generating image…";
  scrollToBottom(true);

  const controller = new AbortController();
  state.controller = controller;

  try {
    const res = await fetch("/api/images", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: state.current?.id ?? null,
        prompt,
        provider_id: state.selection?.providerId ?? null,
        model: state.selection?.model ?? null,
      }),
      signal: controller.signal,
    });
    if (res.status === 401) {
      window.location.href = "/login";
      throw new Error("Please sign in again.");
    }
    if (!res.ok) throw new Error(await readError(res));
    const data = await res.json();
    state.current = data.conversation;
    el.chatTitle.textContent = data.conversation.title;
    el.deleteChatBtn.hidden = false;
    el.exportChatBtn.hidden = false;
    bubble.wrap.remove();
    appendAssistantMessage(data.message, false);
    scrollToBottom();
  } catch (err) {
    if (err.name === "AbortError") {
      bubble.wrap.remove();
      await reloadCurrentConversation();
    } else {
      userBubble.remove();
      el.input.value = `/image ${prompt}`;
      autoGrow();
      showStreamError(bubble, err.message, { retry: false });
    }
  } finally {
    state.streaming = false;
    state.controller = null;
    updateSendButton();
    loadConversations();
  }
}

async function regenerate() {
  if (state.streaming || !state.current) return;
  pruneRegenerateButtons();

  const assistantMessages = el.messages.querySelectorAll(".msg.assistant");
  const lastAssistant = assistantMessages[assistantMessages.length - 1];
  lastAssistant?.remove();

  state.pinned = true;
  scrollToBottom(true);

  await runStream(`/api/conversations/${state.current.id}/regenerate`, {
    provider_id: state.selection?.providerId ?? state.current.provider_id,
    model: state.selection?.model ?? state.current.model,
  });
}

/* ---------- conversations ---------- */

async function openConversation(convId) {
  closeMobileSidebar();
  try {
    const data = await api(`/api/conversations/${convId}`);
    state.current = data.conversation;
    el.chatTitle.textContent = state.current.title;
    el.deleteChatBtn.hidden = false;
    el.exportChatBtn.hidden = false;
    renderMessages(data.messages);
    renderSidebar();

    const { provider_id, model } = state.current;
    if (provider_id && model && state.providers.some((p) => p.id === provider_id)) {
      setSelection(provider_id, model, { persist: false });
    }
  } catch (err) {
    toast(err.message);
  }
}

function newChat() {
  state.current = null;
  clearMessages();
  setEmpty(true);
  el.chatTitle.textContent = "New chat";
  el.deleteChatBtn.hidden = true;
  el.exportChatBtn.hidden = true;
  renderSidebar();
  closeMobileSidebar();
  el.input.focus();
}

async function deleteConversation(convId) {
  const conv = state.conversations.find((c) => c.id === convId);
  if (!window.confirm(`Delete "${conv?.title || "this conversation"}"?`)) return;
  try {
    await api(`/api/conversations/${convId}`, { method: "DELETE" });
    if (state.current?.id === convId) newChat();
    await loadConversations();
  } catch (err) {
    toast(err.message);
  }
}

async function deleteCurrentConversation() {
  if (state.current) await deleteConversation(state.current.id);
}

async function exportConversation() {
  if (!state.current) return;
  try {
    const data = await api(`/api/conversations/${state.current.id}`);
    const lines = [`# ${data.conversation.title}`, ""];
    for (const message of data.messages) {
      lines.push(`**${message.role === "user" ? "User" : "Assistant"}:**`, "");
      if (message.content) lines.push(message.content, "");
      for (const attachment of message.attachments || []) {
        if (isImageAttachment(attachment)) {
          lines.push(`_Image attachment (${attachment.media_type})_`, "");
        } else {
          lines.push(`_Document: ${attachment.name || "document"} (${attachment.media_type})_`, "");
        }
      }
    }
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const name = data.conversation.title.replace(/[\\/:*?"<>|]+/g, "_").slice(0, 60) || "conversation";
    link.href = url;
    link.download = `${name}.md`;
    link.click();
    URL.revokeObjectURL(url);
    toast("Exported as Markdown");
  } catch (err) {
    toast(err.message);
  }
}

/* ---------- providers and models ---------- */

async function loadProviders() {
  state.providers = await api("/api/providers");
  const results = await Promise.allSettled(
    state.providers.map((p) => api(`/api/providers/${p.id}/models`))
  );
  state.models = {};
  state.providers.forEach((provider, index) => {
    const result = results[index];
    state.models[provider.id] = result.status === "fulfilled" ? result.value.models : null;
  });
  ensureSelection();
}

function ensureSelection() {
  let stored = null;
  try {
    stored = JSON.parse(localStorage.getItem(STORAGE.selection) || "null");
  } catch {
    stored = null;
  }

  const isValid = (sel) =>
    sel &&
    state.providers.some((p) => p.id === sel.providerId) &&
    (!state.models[sel.providerId] ||
      state.models[sel.providerId].some((m) => m.id === sel.model));

  if (isValid(stored) && state.models[stored.providerId]) {
    state.selection = stored;
    renderModelButton();
    return;
  }

  for (const provider of state.providers) {
    const models = state.models[provider.id];
    if (models?.length) {
      const first = models[0];
      state.selection = {
        providerId: provider.id,
        model: first.id,
        label: first.name || first.id,
      };
      localStorage.setItem(STORAGE.selection, JSON.stringify(state.selection));
      renderModelButton();
      return;
    }
  }

  state.selection = null;
  renderModelButton();
}

function setSelection(providerId, modelId, { persist = true } = {}) {
  const provider = state.providers.find((p) => p.id === providerId);
  const model = state.models[providerId]?.find((m) => m.id === modelId);
  state.selection = {
    providerId,
    model: modelId,
    label: model?.name || modelId,
  };
  if (persist) {
    localStorage.setItem(STORAGE.selection, JSON.stringify(state.selection));
  }
  renderModelButton();
}

function renderModelButton() {
  el.modelLabel.textContent = state.selection?.label || "Select model";
}

function renderModelPopover() {
  el.modelPopover.innerHTML = "";

  if (!state.providers.length) {
    const note = document.createElement("div");
    note.className = "model-note";
    note.textContent = "No providers configured. Add one in Settings.";
    el.modelPopover.append(note);
  }

  for (const provider of state.providers) {
    const group = document.createElement("div");
    group.className = "model-group";

    const name = document.createElement("span");
    name.textContent = provider.name;

    const refresh = document.createElement("button");
    refresh.type = "button";
    refresh.className = "icon-btn";
    refresh.style.cssText = "width:22px;height:22px;";
    refresh.title = "Refresh models";
    refresh.innerHTML = iconRefresh();
    refresh.dataset.refresh = provider.id;

    group.append(name, refresh);
    el.modelPopover.append(group);

    const models = state.models[provider.id];
    if (models === null) {
      const note = document.createElement("div");
      note.className = "model-note";
      note.textContent = "Could not load models. Check the provider settings.";
      el.modelPopover.append(note);
    } else if (!models.length) {
      const note = document.createElement("div");
      note.className = "model-note";
      note.textContent = "No models available.";
      el.modelPopover.append(note);
    } else {
      for (const model of models) {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "model-item";
        item.dataset.pid = provider.id;
        item.dataset.model = model.id;
        const selected =
          state.selection?.providerId === provider.id && state.selection?.model === model.id;
        if (selected) item.classList.add("selected");

        const label = document.createElement("span");
        label.textContent = model.name || model.id;

        const check = document.createElement("span");
        check.className = "check";
        check.textContent = "✓";

        item.append(label, check);
        el.modelPopover.append(item);
      }
    }
  }

  const foot = document.createElement("div");
  foot.className = "popover-foot";
  const manage = document.createElement("button");
  manage.type = "button";
  manage.className = "model-item";
  manage.id = "manage-providers";
  manage.textContent = "Manage providers…";
  foot.append(manage);
  el.modelPopover.append(foot);
}

function openModelPopover() {
  renderModelPopover();
  el.modelPopover.hidden = false;
  const rect = el.modelBtn.getBoundingClientRect();
  const width = el.modelPopover.offsetWidth || 320;
  const height = el.modelPopover.offsetHeight || 300;
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12));
  const top = Math.max(12, rect.top - height - 10);
  el.modelPopover.style.left = `${left}px`;
  el.modelPopover.style.top = `${top}px`;
}

function closeModelPopover() {
  el.modelPopover.hidden = true;
}

async function refreshModels(providerId) {
  try {
    const { models } = await api(`/api/providers/${providerId}/models`);
    state.models[providerId] = models;
    ensureSelection();
    if (!el.modelPopover.hidden) openModelPopover();
  } catch (err) {
    toast(err.message);
  }
}

/* ---------- settings ---------- */

async function openSettings() {
  closeMobileSidebar();
  el.settingsBackdrop.hidden = false;
  hideProviderForm();
  renderProviderList();
  try {
    const settings = await api("/api/settings");
    el.systemPrompt.value = settings.system_prompt || "";
    el.accessSection.hidden = !settings.password_protected;
  } catch {
    /* ignore */
  }
}

async function signOut() {
  try {
    await api("/api/logout", { method: "POST" });
  } catch {
    /* already signed out */
  }
  window.location.href = "/login";
}

function closeSettings() {
  el.settingsBackdrop.hidden = true;
  hideProviderForm();
}

function renderProviderList() {
  el.providerList.innerHTML = "";
  if (!state.providers.length) {
    const empty = document.createElement("div");
    empty.className = "provider-empty";
    empty.textContent = "No providers yet. Add your first one below.";
    el.providerList.append(empty);
    return;
  }

  for (const provider of state.providers) {
    const row = document.createElement("div");
    row.className = "provider-row";

    const info = document.createElement("div");
    info.className = "provider-info";

    const nameRow = document.createElement("div");
    nameRow.className = "provider-name";
    const name = document.createElement("span");
    name.textContent = provider.name;
    const kind = document.createElement("span");
    kind.className = "provider-kind";
    kind.textContent = provider.kind === "anthropic" ? "Anthropic" : "OpenAI-compat";
    nameRow.append(name, kind);

    const url = document.createElement("div");
    url.className = "provider-url";
    url.textContent = provider.base_url + (provider.has_key ? "" : " · no API key");

    info.append(nameRow, url);

    const actions = document.createElement("div");
    actions.className = "provider-actions";

    const test = document.createElement("button");
    test.type = "button";
    test.textContent = "Test";
    test.dataset.test = provider.id;

    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit";
    edit.dataset.edit = provider.id;

    const del = document.createElement("button");
    del.type = "button";
    del.className = "danger";
    del.textContent = "Delete";
    del.dataset.delete = provider.id;

    actions.append(test, edit, del);
    row.append(info, actions);
    el.providerList.append(row);
  }
}

function showProviderForm(provider = null) {
  state.editingProviderId = provider?.id ?? null;
  el.providerForm.hidden = false;
  el.pfName.value = provider?.name ?? "";
  el.pfKind.value = provider?.kind ?? "anthropic";
  el.pfUrl.value = provider?.base_url ?? DEFAULT_BASE_URLS.anthropic;
  el.pfKey.value = "";
  el.pfKey.placeholder = provider?.has_key ? "Leave blank to keep the current key" : "sk-...";
  el.pfSave.textContent = provider ? "Update provider" : "Save provider";
  el.pfNote.hidden = true;
  el.pfTest.disabled = false;
  el.pfName.focus();
}

function hideProviderForm() {
  el.providerForm.hidden = true;
  state.editingProviderId = null;
  el.providerForm.reset();
  el.pfKey.placeholder = "sk-...";
  el.pfNote.hidden = true;
  el.pfTest.disabled = false;
}

async function testProviderForm() {
  const baseUrl = el.pfUrl.value.trim();
  if (!baseUrl) {
    el.pfNote.hidden = false;
    el.pfNote.className = "form-note error";
    el.pfNote.textContent = "Enter a base URL first.";
    return;
  }
  el.pfNote.hidden = false;
  el.pfNote.className = "form-note";
  el.pfNote.textContent = "Testing…";
  el.pfTest.disabled = true;
  try {
    const result = await api("/api/providers/test", {
      method: "POST",
      body: JSON.stringify({
        kind: el.pfKind.value,
        base_url: baseUrl,
        api_key: el.pfKey.value.trim(),
        provider_id: state.editingProviderId,
      }),
    });
    const sample = result.sample?.length ? ` — ${result.sample.join(", ")}` : "";
    el.pfNote.className = "form-note ok";
    el.pfNote.textContent = `Connected. ${result.count} model${result.count === 1 ? "" : "s"} available${sample}`;
  } catch (err) {
    el.pfNote.className = "form-note error";
    el.pfNote.textContent = err.message;
  } finally {
    el.pfTest.disabled = false;
  }
}

async function testProviderRow(providerId, button) {
  button.disabled = true;
  button.textContent = "Testing…";
  try {
    const { models } = await api(`/api/providers/${providerId}/models`);
    toast(`Connected — ${models.length} model${models.length === 1 ? "" : "s"} available`);
  } catch (err) {
    toast(err.message);
  } finally {
    button.disabled = false;
    button.textContent = "Test";
  }
}

async function saveProvider(event) {
  event.preventDefault();
  const payload = {
    name: el.pfName.value.trim(),
    kind: el.pfKind.value,
    base_url: el.pfUrl.value.trim(),
    api_key: el.pfKey.value.trim(),
  };
  if (!payload.name || !payload.base_url) return;

  try {
    if (state.editingProviderId) {
      const body = { ...payload };
      if (!body.api_key) delete body.api_key;
      await api(`/api/providers/${state.editingProviderId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
    } else {
      await api("/api/providers", { method: "POST", body: JSON.stringify(payload) });
    }
    hideProviderForm();
    await loadProviders();
    renderProviderList();
    toast("Provider saved");
  } catch (err) {
    toast(err.message);
  }
}

async function deleteProvider(providerId) {
  const provider = state.providers.find((p) => p.id === providerId);
  if (!window.confirm(`Delete provider "${provider?.name || providerId}"?`)) return;
  try {
    await api(`/api/providers/${providerId}`, { method: "DELETE" });
    if (state.selection?.providerId === providerId) {
      state.selection = null;
      localStorage.removeItem(STORAGE.selection);
    }
    await loadProviders();
    renderProviderList();
    toast("Provider deleted");
  } catch (err) {
    toast(err.message);
  }
}

async function saveSystemPrompt() {
  try {
    await api("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({ system_prompt: el.systemPrompt.value }),
    });
    toast("System prompt saved");
  } catch (err) {
    toast(err.message);
  }
}

/* ---------- theme ---------- */

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem(STORAGE.theme, theme);
  const dark = theme === "dark";
  $(".icon-moon", el.themeBtn).hidden = dark;
  $(".icon-sun", el.themeBtn).hidden = !dark;
  el.themeLabel.textContent = dark ? "Light mode" : "Dark mode";
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(next);
}

/* ---------- mobile sidebar ---------- */

function openMobileSidebar() {
  el.sidebar.classList.add("open");
  el.sidebarBackdrop.classList.add("show");
}

function closeMobileSidebar() {
  el.sidebar.classList.remove("open");
  el.sidebarBackdrop.classList.remove("show");
}

/* ---------- attachments ---------- */

function docMediaType(file) {
  const ext = (file.name.split(".").pop() || "").toLowerCase();
  if (DOC_TYPES[ext]) return DOC_TYPES[ext];
  const known = ["text/plain", "text/markdown", "text/csv", "application/json"];
  return known.includes(file.type) ? file.type : null;
}

function formatBytes(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

function handleFiles() {
  const files = Array.from(el.fileInput.files || []);
  el.fileInput.value = "";
  let imageCount = state.attachments.filter((a) => a.kind === "image").length;
  let docCount = state.attachments.filter((a) => a.kind === "document").length;

  for (const file of files) {
    const isImage = /^image\/(png|jpeg|webp|gif)$/.test(file.type);
    let mediaType = file.type;
    if (isImage) {
      if (file.size > MAX_IMAGE_BYTES) {
        toast("Images must be 5 MB or smaller.");
        continue;
      }
      if (imageCount >= MAX_IMAGES) {
        toast(`Up to ${MAX_IMAGES} images per message.`);
        break;
      }
      imageCount++;
    } else {
      mediaType = docMediaType(file);
      if (!mediaType) {
        toast("Supported files: images, PDF, DOCX, TXT, Markdown, CSV and JSON.");
        continue;
      }
      if (file.size > MAX_DOC_BYTES) {
        toast("Documents must be 10 MB or smaller.");
        continue;
      }
      if (docCount >= MAX_DOCS) {
        toast(`Up to ${MAX_DOCS} documents per message.`);
        break;
      }
      docCount++;
    }

    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = reader.result;
      state.attachments.push({
        kind: isImage ? "image" : "document",
        mediaType,
        data: dataUrl.split(",")[1],
        dataUrl: isImage ? dataUrl : null,
        name: file.name,
        size: file.size,
      });
      renderAttachments();
    };
    reader.readAsDataURL(file);
  }
}

function renderAttachments() {
  el.attachmentsBox.innerHTML = "";
  el.attachmentsBox.hidden = !state.attachments.length;
  state.attachments.forEach((att, index) => {
    const chip = document.createElement("div");
    chip.className = "attach-chip";
    chip.title = att.name;
    if (att.kind === "document") {
      chip.classList.add("doc");
      const icon = document.createElement("span");
      icon.className = "attach-doc-icon";
      icon.innerHTML = DOC_ICON;
      const name = document.createElement("span");
      name.className = "attach-doc-name";
      name.textContent = att.name;
      const size = document.createElement("span");
      size.className = "attach-doc-size";
      size.textContent = formatBytes(att.size || 0);
      chip.append(icon, name, size);
    } else {
      const img = document.createElement("img");
      img.src = att.dataUrl;
      img.alt = att.name;
      chip.append(img);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "attach-remove";
    remove.textContent = "×";
    remove.setAttribute("aria-label", "Remove attachment");
    remove.addEventListener("click", (event) => {
      event.preventDefault();
      state.attachments.splice(index, 1);
      renderAttachments();
    });
    chip.append(remove);
    el.attachmentsBox.append(chip);
  });
}

/* ---------- voice ---------- */

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let voiceBase = "";
let voiceFinal = "";

function setListening(listening) {
  el.micBtn.classList.toggle("recording", listening);
  el.micBtn.title = listening ? "Stop listening" : "Speak";
  el.micBtn.setAttribute("aria-label", listening ? "Stop listening" : "Speak your message");
}

function setupVoice() {
  if (!SpeechRecognition) return;
  el.micBtn.hidden = false;
  recognition = new SpeechRecognition();
  recognition.lang = navigator.language || "en-US";
  recognition.interimResults = true;
  recognition.continuous = false;

  recognition.addEventListener("result", (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const transcript = event.results[i][0].transcript;
      if (event.results[i].isFinal) voiceFinal += transcript.trim() + " ";
      else interim += transcript;
    }
    el.input.value = (voiceBase + voiceFinal + interim).trim();
    autoGrow();
  });
  recognition.addEventListener("end", () => setListening(false));
  recognition.addEventListener("error", (event) => {
    setListening(false);
    if (event.error === "not-allowed" || event.error === "service-not-allowed") {
      toast("Microphone access was blocked. Allow it in your browser settings.");
    } else if (event.error === "no-speech") {
      toast("Didn't catch that — try again.");
    } else if (event.error !== "aborted") {
      toast("Voice input failed. Check your microphone.");
    }
  });
}

function toggleListening() {
  if (!recognition) return;
  if (el.micBtn.classList.contains("recording")) {
    recognition.stop();
    return;
  }
  if (state.streaming) return;
  voiceBase = el.input.value.trim() ? el.input.value.trim() + " " : "";
  voiceFinal = "";
  try {
    recognition.start();
    setListening(true);
  } catch {
    setListening(false);
  }
}

function stopSpeaking() {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  document.querySelectorAll(".msg-speak.speaking").forEach((button) => {
    button.classList.remove("speaking");
    const label = button.querySelector("span");
    if (label) label.textContent = "Listen";
  });
}

function toggleSpeak(wrap) {
  if (!("speechSynthesis" in window)) return;
  const button = wrap.querySelector(".msg-speak");
  if (button?.classList.contains("speaking")) {
    stopSpeaking();
    return;
  }
  stopSpeaking();
  const text = (wrap.querySelector(".msg-body")?.innerText || wrap._rawText || "").trim();
  if (!text) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = navigator.language || "en-US";
  utterance.onend = stopSpeaking;
  utterance.onerror = stopSpeaking;
  if (button) {
    button.classList.add("speaking");
    const label = button.querySelector("span");
    if (label) label.textContent = "Stop";
  }
  window.speechSynthesis.speak(utterance);
}

/* ---------- composer ---------- */

function autoGrow() {
  el.input.style.height = "auto";
  el.input.style.height = `${Math.min(el.input.scrollHeight, 200)}px`;
}

function updateGreeting() {
  const hour = new Date().getHours();
  el.greeting.textContent =
    hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

/* ---------- events ---------- */

function bindEvents() {
  el.newChatBtn.addEventListener("click", newChat);
  el.deleteChatBtn.addEventListener("click", deleteCurrentConversation);

  el.convList.addEventListener("click", (event) => {
    if (event.target.closest(".conv-rename-input")) return;
    const del = event.target.closest(".conv-del");
    const item = event.target.closest(".conv-item");
    if (!item) return;
    if (del) {
      event.stopPropagation();
      deleteConversation(item.dataset.id);
    } else {
      openConversation(item.dataset.id);
    }
  });

  el.convList.addEventListener("dblclick", (event) => {
    const title = event.target.closest(".conv-title");
    const item = event.target.closest(".conv-item");
    if (!title || !item) return;
    event.preventDefault();
    startRename(item, title);
  });

  let searchTimer = null;
  el.convSearch.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadConversations, 250);
  });

  el.exportChatBtn.addEventListener("click", exportConversation);
  el.attachBtn.addEventListener("click", () => el.fileInput.click());
  el.fileInput.addEventListener("change", handleFiles);
  el.micBtn.addEventListener("click", toggleListening);

  el.composer.addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.streaming) stopGeneration();
    else sendMessage();
  });

  el.input.addEventListener("input", autoGrow);
  el.input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!state.streaming) sendMessage();
    }
  });

  el.messages.addEventListener("click", async (event) => {
    const codeCopy = event.target.closest(".code-copy");
    if (codeCopy) {
      const code = codeCopy.closest(".code-block")?.querySelector("code");
      if (code && (await copyText(code.innerText))) {
        codeCopy.textContent = "Copied!";
        setTimeout(() => (codeCopy.textContent = "Copy"), 1400);
      }
      return;
    }

    const action = event.target.closest("[data-action]");
    if (!action) return;
    if (action.dataset.action === "copy") {
      const wrap = action.closest(".msg");
      if (wrap && (await copyText(wrap._rawText || ""))) toast("Copied to clipboard");
    } else if (action.dataset.action === "regenerate") {
      regenerate();
    } else if (action.dataset.action === "speak") {
      const wrap = action.closest(".msg");
      if (wrap) toggleSpeak(wrap);
    }
  });

  el.modelBtn.addEventListener("click", () => {
    if (el.modelPopover.hidden) openModelPopover();
    else closeModelPopover();
  });

  el.modelPopover.addEventListener("click", (event) => {
    const refresh = event.target.closest("[data-refresh]");
    if (refresh) {
      refreshModels(refresh.dataset.refresh);
      return;
    }
    if (event.target.closest("#manage-providers")) {
      closeModelPopover();
      openSettings();
      return;
    }
    const item = event.target.closest(".model-item[data-pid]");
    if (item) {
      setSelection(item.dataset.pid, item.dataset.model);
      closeModelPopover();
    }
  });

  document.addEventListener("pointerdown", (event) => {
    if (el.modelPopover.hidden) return;
    if (
      el.modelPopover.contains(event.target) ||
      el.modelBtn.contains(event.target)
    ) {
      return;
    }
    closeModelPopover();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!el.modelPopover.hidden) closeModelPopover();
    else if (!el.settingsBackdrop.hidden) closeSettings();
    else closeMobileSidebar();
  });

  el.settingsBtn.addEventListener("click", openSettings);
  el.settingsClose.addEventListener("click", closeSettings);
  el.settingsBackdrop.addEventListener("pointerdown", (event) => {
    if (event.target === el.settingsBackdrop) closeSettings();
  });

  el.addProviderBtn.addEventListener("click", () => showProviderForm());
  el.pfTest.addEventListener("click", testProviderForm);
  el.pfCancel.addEventListener("click", hideProviderForm);
  el.providerForm.addEventListener("submit", saveProvider);

  el.pfKind.addEventListener("change", () => {
    const kind = el.pfKind.value;
    const current = el.pfUrl.value.trim();
    const knownDefaults = Object.values(DEFAULT_BASE_URLS);
    if (!current || knownDefaults.includes(current)) {
      el.pfUrl.value = DEFAULT_BASE_URLS[kind];
    }
  });

  el.providerList.addEventListener("click", (event) => {
    const test = event.target.closest("[data-test]");
    const edit = event.target.closest("[data-edit]");
    const del = event.target.closest("[data-delete]");
    if (test) {
      testProviderRow(test.dataset.test, test);
    } else if (edit) {
      const provider = state.providers.find((p) => p.id === edit.dataset.edit);
      if (provider) showProviderForm(provider);
    } else if (del) {
      deleteProvider(del.dataset.delete);
    }
  });

  el.saveSystemBtn.addEventListener("click", saveSystemPrompt);
  el.logoutBtn.addEventListener("click", signOut);

  el.themeBtn.addEventListener("click", toggleTheme);

  el.menuBtn.addEventListener("click", openMobileSidebar);
  el.sidebarClose.addEventListener("click", closeMobileSidebar);
  el.sidebarBackdrop.addEventListener("click", closeMobileSidebar);

  el.emptyState.addEventListener("click", (event) => {
    const suggestion = event.target.closest(".suggestion");
    if (!suggestion) return;
    el.input.value = suggestion.dataset.fill || "";
    autoGrow();
    el.input.focus();
  });
}

/* ---------- init ---------- */

async function init() {
  const storedTheme = localStorage.getItem(STORAGE.theme);
  const prefersDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  applyTheme(storedTheme || (prefersDark ? "dark" : "light"));

  updateGreeting();
  setEmpty(true);
  updateSendButton();
  setupVoice();
  bindEvents();

  await Promise.allSettled([loadConversations(), loadProviders()]);
  renderModelButton();
  renderSidebar();
}

init();
