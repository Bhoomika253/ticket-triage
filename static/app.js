const MAX_CHARS = 2000;

const state = {
  tickets: [],
  categoryChart: null,
  priorityChart: null,
  editingId: null,
};

const els = {
  healthBadge: document.getElementById("healthBadge"),
  singleTicketForm: document.getElementById("singleTicketForm"),
  ticketSubject: document.getElementById("ticketSubject"),
  ticketBody: document.getElementById("ticketBody"),
  charCount: document.getElementById("charCount"),
  submitSingleBtn: document.getElementById("submitSingleBtn"),
  csvUploadForm: document.getElementById("csvUploadForm"),
  csvFileInput: document.getElementById("csvFileInput"),
  uploadCsvBtn: document.getElementById("uploadCsvBtn"),
  loadSampleBtn: document.getElementById("loadSampleBtn"),
  statusBanner: document.getElementById("statusBanner"),
  filterCategory: document.getElementById("filterCategory"),
  filterPriority: document.getElementById("filterPriority"),
  filterTeam: document.getElementById("filterTeam"),
  resetFiltersBtn: document.getElementById("resetFiltersBtn"),
  ticketsTableBody: document.getElementById("ticketsTableBody"),
  ticketCountBadge: document.getElementById("ticketCountBadge"),
};

function showStatus(message, type = "info") {
  els.statusBanner.textContent = message;
  els.statusBanner.className = `status-banner ${type}`;
}

function clearStatus() {
  els.statusBanner.textContent = "";
  els.statusBanner.className = "status-banner hidden";
}

function updateCharCounter() {
  const total = els.ticketSubject.value.length + els.ticketBody.value.length;
  els.charCount.textContent = `${total} / ${MAX_CHARS} characters`;
  if (total > MAX_CHARS) {
    els.charCount.classList.add("over-limit");
  } else {
    els.charCount.classList.remove("over-limit");
  }
}

function setBusy(isBusy) {
  els.submitSingleBtn.disabled = isBusy;
  els.uploadCsvBtn.disabled = isBusy;
  els.loadSampleBtn.disabled = isBusy;
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.api_key_configured) {
      els.healthBadge.textContent = `Model: ${data.model} (Ready)`;
      els.healthBadge.className = "health-badge ok";
    } else {
      els.healthBadge.textContent = `Model: ${data.model} (Missing GEMINI_API_KEY in .env)`;
      els.healthBadge.className = "health-badge warn";
    }
  } catch (_err) {
    els.healthBadge.textContent = "Backend unavailable";
    els.healthBadge.className = "health-badge warn";
  }
}

function getFilterQueryString() {
  const params = new URLSearchParams();
  if (els.filterCategory.value) params.set("category", els.filterCategory.value);
  if (els.filterPriority.value) params.set("priority", els.filterPriority.value);
  if (els.filterTeam.value) params.set("team", els.filterTeam.value);
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

async function loadTicketsAndCharts() {
  const qs = getFilterQueryString();
  try {
    const [ticketsRes, statsRes] = await Promise.all([
      fetch(`/api/tickets${qs}`),
      fetch(`/api/stats${qs}`),
    ]);
    if (!ticketsRes.ok || !statsRes.ok) {
      throw new Error("Failed to load tickets from server.");
    }
    state.tickets = await ticketsRes.json();
    const stats = await statsRes.json();
    renderTable(state.tickets);
    renderCharts(stats);
  } catch (err) {
    showStatus(err.message || "Could not load tickets.", "error");
  }
}

function createTextCell(text, className = "") {
  const td = document.createElement("td");
  if (className) td.className = className;
  td.textContent = text;
  return td;
}

function createPillCell(text, pillClass) {
  const td = document.createElement("td");
  const span = document.createElement("span");
  span.className = `pill ${pillClass}`;
  span.textContent = text;
  td.appendChild(span);
  return td;
}

function renderTable(tickets) {
  els.ticketCountBadge.textContent = String(tickets.length);
  els.ticketsTableBody.replaceChildren();

  if (!tickets.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 8;
    td.className = "empty-cell";
    td.textContent = "No triaged tickets match the current view.";
    tr.appendChild(td);
    els.ticketsTableBody.appendChild(tr);
    return;
  }

  for (const ticket of tickets) {
    const tr = document.createElement("tr");

    // ID
    tr.appendChild(createTextCell(ticket.external_id));

    // Ticket (subject + body rendered strictly via textContent to prevent XSS)
    const ticketTd = document.createElement("td");
    if (ticket.subject) {
      const subjDiv = document.createElement("div");
      subjDiv.className = "ticket-subject";
      subjDiv.textContent = ticket.subject;
      ticketTd.appendChild(subjDiv);
    }
    const bodyDiv = document.createElement("div");
    bodyDiv.className = "ticket-body";
    bodyDiv.textContent = ticket.body;
    ticketTd.appendChild(bodyDiv);
    tr.appendChild(ticketTd);

    // Category, Priority, Sentiment, Team
    tr.appendChild(createTextCell(ticket.category));
    tr.appendChild(createPillCell(ticket.priority, `priority-${ticket.priority}`));
    tr.appendChild(createPillCell(ticket.sentiment, `sentiment-${ticket.sentiment}`));
    tr.appendChild(createTextCell(ticket.team));

    // Reply cell (view mode or inline edit mode)
    const replyTd = document.createElement("td");
    if (state.editingId === ticket.id) {
      const editor = document.createElement("textarea");
      editor.className = "reply-editor";
      editor.rows = 4;
      editor.value = ticket.reply;
      editor.id = `reply-editor-${ticket.id}`;
      replyTd.appendChild(editor);

      const editActions = document.createElement("div");
      editActions.className = "form-actions";

      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "btn btn-primary btn-sm";
      saveBtn.textContent = "Save";
      saveBtn.addEventListener("click", () => saveReply(ticket.id, editor.value));

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn btn-ghost btn-sm";
      cancelBtn.textContent = "Cancel";
      cancelBtn.addEventListener("click", () => {
        state.editingId = null;
        renderTable(state.tickets);
      });

      editActions.appendChild(saveBtn);
      editActions.appendChild(cancelBtn);
      replyTd.appendChild(editActions);
    } else {
      const replyDiv = document.createElement("div");
      replyDiv.className = "reply-text";
      replyDiv.textContent = ticket.reply;
      replyTd.appendChild(replyDiv);
    }
    tr.appendChild(replyTd);

    // Actions cell (Copy & Edit reply)
    const actionsTd = document.createElement("td");
    const stack = document.createElement("div");
    stack.className = "action-stack";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-ghost btn-sm";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(ticket.reply);
        copyBtn.textContent = "Copied!";
        setTimeout(() => {
          copyBtn.textContent = "Copy";
        }, 1500);
      } catch (_err) {
        showStatus("Clipboard copy failed. Please copy manually.", "warning");
      }
    });

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn-ghost btn-sm";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => {
      state.editingId = ticket.id;
      renderTable(state.tickets);
    });

    stack.appendChild(copyBtn);
    stack.appendChild(editBtn);
    actionsTd.appendChild(stack);
    tr.appendChild(actionsTd);

    els.ticketsTableBody.appendChild(tr);
  }
}

async function saveReply(ticketId, newReply) {
  const trimmed = newReply.trim();
  if (!trimmed) {
    showStatus("Reply cannot be empty.", "error");
    return;
  }
  try {
    const res = await fetch(`/api/tickets/${ticketId}/reply`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reply: trimmed }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Failed to update reply.");
    }
    state.editingId = null;
    showStatus(`Updated reply for ${data.external_id}.`, "success");
    await loadTicketsAndCharts();
  } catch (err) {
    showStatus(err.message || "Error saving reply.", "error");
  }
}

function renderCharts(stats) {
  if (typeof window.Chart === "undefined") {
    return;
  }

  const catLabels = Object.keys(stats.by_category || {});
  const catValues = Object.values(stats.by_category || {});

  const prioLabels = Object.keys(stats.by_priority || {});
  const prioValues = Object.values(stats.by_priority || {});

  const catCanvas = document.getElementById("categoryChart");
  if (state.categoryChart) {
    state.categoryChart.destroy();
  }
  state.categoryChart = new Chart(catCanvas, {
    type: "bar",
    data: {
      labels: catLabels,
      datasets: [
        {
          label: "Tickets",
          data: catValues,
          backgroundColor: ["#2563eb", "#7c3aed", "#0d9488", "#64748b"],
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0 } },
      },
    },
  });

  const prioCanvas = document.getElementById("priorityChart");
  if (state.priorityChart) {
    state.priorityChart.destroy();
  }
  state.priorityChart = new Chart(prioCanvas, {
    type: "bar",
    data: {
      labels: prioLabels,
      datasets: [
        {
          label: "Tickets",
          data: prioValues,
          backgroundColor: ["#dc2626", "#ea580c", "#2563eb", "#94a3b8"],
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0 } },
      },
    },
  });
}

async function handleSingleTicketSubmit(event) {
  event.preventDefault();
  const subject = els.ticketSubject.value.trim();
  const body = els.ticketBody.value.trim();

  if (!body) {
    showStatus("Please enter a ticket message.", "error");
    return;
  }
  if (subject.length + body.length > MAX_CHARS) {
    showStatus(`Ticket exceeds ${MAX_CHARS} characters.`, "error");
    return;
  }

  setBusy(true);
  showStatus("Triaging ticket with Gemini...", "info");

  try {
    const res = await fetch("/api/tickets/triage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject, body }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Triage request failed.");
    }
    els.singleTicketForm.reset();
    updateCharCounter();
    showStatus(
      `Triaged ${data.external_id}: ${data.category} | ${data.priority} | ${data.team}`,
      "success"
    );
    await loadTicketsAndCharts();
  } catch (err) {
    showStatus(err.message || "Triage failed.", "error");
  } finally {
    setBusy(false);
  }
}

async function handleCsvUpload(event) {
  event.preventDefault();
  const file = els.csvFileInput.files[0];
  if (!file) {
    showStatus("Please select a CSV file first.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  setBusy(true);
  showStatus(`Uploading and triaging ${file.name}...`, "info");

  try {
    const res = await fetch("/api/tickets/upload-csv", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "CSV upload failed.");
    }
    reportBatchResult(data);
    els.csvUploadForm.reset();
    await loadTicketsAndCharts();
  } catch (err) {
    showStatus(err.message || "CSV processing failed.", "error");
  } finally {
    setBusy(false);
  }
}

async function handleLoadSample() {
  setBusy(true);
  showStatus("Loading and triaging sample tickets from data/sample_tickets.csv...", "info");

  try {
    const res = await fetch("/api/tickets/load-sample", { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Failed to load sample tickets.");
    }
    reportBatchResult(data);
    await loadTicketsAndCharts();
  } catch (err) {
    showStatus(err.message || "Failed to load sample tickets.", "error");
  } finally {
    setBusy(false);
  }
}

function reportBatchResult(data) {
  const okCount = (data.processed || []).length;
  const failCount = (data.failed || []).length;
  if (failCount === 0) {
    showStatus(`Successfully triaged all ${okCount} tickets.`, "success");
  } else {
    const firstErr = data.failed[0];
    showStatus(
      `Triaged ${okCount} of ${data.total} tickets. ${failCount} failed (e.g., ${firstErr.external_id}: ${firstErr.error}).`,
      "warning"
    );
  }
}

function initEventListeners() {
  els.ticketSubject.addEventListener("input", updateCharCounter);
  els.ticketBody.addEventListener("input", updateCharCounter);
  els.singleTicketForm.addEventListener("submit", handleSingleTicketSubmit);
  els.csvUploadForm.addEventListener("submit", handleCsvUpload);
  els.loadSampleBtn.addEventListener("click", handleLoadSample);

  [els.filterCategory, els.filterPriority, els.filterTeam].forEach((select) => {
    select.addEventListener("change", () => {
      state.editingId = null;
      loadTicketsAndCharts();
    });
  });

  els.resetFiltersBtn.addEventListener("click", () => {
    els.filterCategory.value = "";
    els.filterPriority.value = "";
    els.filterTeam.value = "";
    state.editingId = null;
    clearStatus();
    loadTicketsAndCharts();
  });
}

initEventListeners();
updateCharCounter();
checkHealth();
loadTicketsAndCharts();
