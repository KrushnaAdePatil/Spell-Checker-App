(() => {
  const SAMPLES = {
    email:
      "Hi team,\n\nPlease recieve the updated accomodation schedule for next Wenesday's client workshop. " +
      "We definately need to seperate the onboarding documnts before noon, and make sure teh API endpoints " +
      "are tested thorougly. Let me know if anything looks wierd!\n\nBest,\nAlex",
    technical:
      "Modern spellcheck engines combine Damerau-Levenshtein edit distnace with corpus frequecy " +
      "dictionaries to rank replacement candiates in real time. Unlike basic Levenshtein matching, " +
      "Damerau-Levenshtein treats adjacent letter transpositons like 'teh' or 'recieve' as a single " +
      "edit, dramaticly improving top-1 accuracy for everyday typograhical errors.",
    story:
      "The morning fog drifted across the quiet harobr as Maya checked her compas one last time. " +
      "She had waited untill dawn to begin the journey, knowing the mountian trail would be slippey " +
      "after yesterday's rainstorm, yet she felt remarkably confident."
  };

  // DOM references
  const editorInput = document.getElementById("editor-input");
  const editorBackdrop = document.getElementById("editor-backdrop");
  const editorStage = document.getElementById("editor-stage");
  const sampleSelect = document.getElementById("sample-select");
  const btnFixAll = document.getElementById("btn-fix-all");
  const btnUndo = document.getElementById("btn-undo");
  const btnCopy = document.getElementById("btn-copy");
  const btnClear = document.getElementById("btn-clear");
  const liveStatus = document.getElementById("live-status");
  const dictBadge = document.getElementById("dict-badge");

  const statWords = document.getElementById("stat-words");
  const statIssues = document.getElementById("stat-issues");
  const statAccuracy = document.getElementById("stat-accuracy");
  const statLatency = document.getElementById("stat-latency");

  const popover = document.getElementById("inline-popover");
  const popoverWord = document.getElementById("popover-word");
  const popoverList = document.getElementById("popover-list");
  const popoverClose = document.getElementById("popover-close");

  const tabBtns = document.querySelectorAll(".tab-btn");
  const tabPanes = document.querySelectorAll(".tab-pane");
  const tabIssuesCount = document.getElementById("tab-issues-count");
  const issuesEmpty = document.getElementById("issues-empty");
  const issuesList = document.getElementById("issues-list");

  // Application state
  let currentIssues = [];
  let activeIssueIndex = -1;
  let undoStack = [];
  let debounceTimer = null;
  let activeAbortController = null;

  function escapeHtml(str) {
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function setStatus(text, checking = false) {
    liveStatus.classList.toggle("checking", checking);
    liveStatus.innerHTML = `<span class="status-dot"></span> ${escapeHtml(text)}`;
  }

  function pushUndoSnapshot(text) {
    if (undoStack.length === 0 || undoStack[undoStack.length - 1] !== text) {
      undoStack.push(text);
      if (undoStack.length > 30) undoStack.shift();
      btnUndo.disabled = false;
    }
  }

  // Render highlighted backdrop matching exact textarea character offsets
  function renderBackdrop(text, issues) {
    if (!text) {
      editorBackdrop.innerHTML = "";
      return;
    }

    let html = "";
    let cursor = 0;

    issues.forEach((issue, idx) => {
      if (issue.start > cursor) {
        html += escapeHtml(text.slice(cursor, issue.start));
      }
      const slice = text.slice(issue.start, issue.end);
      const activeClass = idx === activeIssueIndex ? " active" : "";
      html += `<mark class="typo-mark${activeClass}" data-issue-idx="${idx}">${escapeHtml(slice)}</mark>`;
      cursor = issue.end;
    });

    if (cursor < text.length) {
      html += escapeHtml(text.slice(cursor));
    }

    if (text.endsWith("\n")) {
      html += " ";
    }

    editorBackdrop.innerHTML = html;
  }

  function syncScroll() {
    editorBackdrop.scrollTop = editorInput.scrollTop;
    editorBackdrop.scrollLeft = editorInput.scrollLeft;
    if (!popover.classList.contains("hidden") && activeIssueIndex >= 0) {
      positionPopoverForIssue(activeIssueIndex);
    }
  }

  function positionPopoverForIssue(issueIdx) {
    const mark = editorBackdrop.querySelector(`mark[data-issue-idx="${issueIdx}"]`);
    if (!mark) {
      popover.classList.add("hidden");
      return;
    }

    const stageRect = editorStage.getBoundingClientRect();
    const markRect = mark.getBoundingClientRect();

    popover.classList.remove("hidden");
    const popRect = popover.getBoundingClientRect();

    let top = markRect.bottom - stageRect.top + 6;
    if (top + popRect.height > stageRect.height - 8) {
      top = Math.max(8, markRect.top - stageRect.top - popRect.height - 6);
    }

    let left = markRect.left - stageRect.left;
    if (left + popRect.width > stageRect.width - 12) {
      left = Math.max(8, stageRect.width - popRect.width - 12);
    }

    popover.style.top = `${top}px`;
    popover.style.left = `${left}px`;
  }

  function openPopover(issueIdx) {
    const issue = currentIssues[issueIdx];
    if (!issue) {
      closePopover();
      return;
    }

    activeIssueIndex = issueIdx;
    renderBackdrop(editorInput.value, currentIssues);
    highlightActiveIssueCard(issueIdx);

    popoverWord.textContent = `"${issue.word}"`;
    popoverList.innerHTML = "";

    if (!issue.suggestions || issue.suggestions.length === 0) {
      popoverList.innerHTML = `<div class="lab-status">No close candidates found within edit distance.</div>`;
    } else {
      issue.suggestions.forEach((cand) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "popover-item";
        btn.innerHTML = `
          <span class="popover-word">${escapeHtml(cand.word)}</span>
          <span class="popover-meta">DL:${cand.edit_distance} · ${Math.round(cand.similarity_score * 100)}% sim</span>
        `;
        btn.addEventListener("click", () => applyReplacement(issueIdx, cand.word));
        popoverList.appendChild(btn);
      });
    }

    positionPopoverForIssue(issueIdx);
  }

  function closePopover() {
    popover.classList.add("hidden");
  }

  function highlightActiveIssueCard(issueIdx) {
    const cards = issuesList.querySelectorAll(".issue-card");
    cards.forEach((card, idx) => {
      card.classList.toggle("active", idx === issueIdx);
    });
    if (issueIdx >= 0 && cards[issueIdx]) {
      cards[issueIdx].scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function applyReplacement(issueIdx, replacement) {
    const issue = currentIssues[issueIdx];
    if (!issue) return;

    const text = editorInput.value;
    pushUndoSnapshot(text);

    const updated = text.slice(0, issue.start) + replacement + text.slice(issue.end);
    editorInput.value = updated;
    const newCaret = issue.start + replacement.length;
    editorInput.focus();
    editorInput.setSelectionRange(newCaret, newCaret);

    activeIssueIndex = -1;
    closePopover();
    runSpellCheck(true);
  }

  function fixAllTopMatches() {
    const fixable = currentIssues.filter(
      (issue) => issue.suggestions && issue.suggestions.length > 0
    );
    if (fixable.length === 0) return;

    const text = editorInput.value;
    pushUndoSnapshot(text);

    let updated = text;
    for (let i = fixable.length - 1; i >= 0; i--) {
      const issue = fixable[i];
      const bestWord = fixable[i].suggestions[0].word;
      updated = updated.slice(0, issue.start) + bestWord + updated.slice(issue.end);
    }

    editorInput.value = updated;
    activeIssueIndex = -1;
    closePopover();
    runSpellCheck(true);
  }

  function renderIssuesPanel(issues) {
    tabIssuesCount.textContent = String(issues.length);
    issuesList.innerHTML = "";

    if (issues.length === 0) {
      issuesEmpty.style.display = "block";
      btnFixAll.disabled = true;
      return;
    }

    issuesEmpty.style.display = "none";
    btnFixAll.disabled = !issues.some((i) => i.suggestions && i.suggestions.length > 0);

    issues.forEach((issue, idx) => {
      const card = document.createElement("div");
      card.className = "issue-card" + (idx === activeIssueIndex ? " active" : "");

      const head = document.createElement("div");
      head.className = "issue-head";

      const wordBtn = document.createElement("button");
      wordBtn.type = "button";
      wordBtn.className = "issue-word-btn";
      wordBtn.textContent = issue.word;
      wordBtn.title = "Jump to word in editor";
      wordBtn.addEventListener("click", () => {
        editorInput.focus();
        editorInput.setSelectionRange(issue.start, issue.end);
        openPopover(idx);
      });

      head.appendChild(wordBtn);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "suggestions-grid";

      if (!issue.suggestions || issue.suggestions.length === 0) {
        const none = document.createElement("div");
        none.className = "lab-status";
        none.textContent = "No dictionary match within max edit distance.";
        grid.appendChild(none);
      } else {
        issue.suggestions.forEach((cand, rankIdx) => {
          const row = document.createElement("button");
          row.type = "button";
          row.className = "candidate-row";
          row.innerHTML = `
            <span class="candidate-word">${escapeHtml(cand.word)}</span>
            <span class="candidate-rank-badge">#${rankIdx + 1} · ${Math.round(cand.combined_score * 100)}%</span>
            <span class="candidate-metrics">
              <span>DL dist: ${cand.edit_distance}</span>
              <span>Lev: ${cand.levenshtein_distance}</span>
              <span>Sim: ${Math.round(cand.similarity_score * 100)}%</span>
              <span>Freq: ${Math.round(cand.frequency_score * 100)}%</span>
            </span>
          `;
          row.addEventListener("click", () => applyReplacement(idx, cand.word));
          grid.appendChild(row);
        });
      }

      card.appendChild(grid);
      issuesList.appendChild(card);
    });
  }

  function updateMetrics(data) {
    statWords.textContent = String(data.total_words);
    statIssues.textContent = String(data.misspelled_count);
    statIssues.classList.toggle("has-errors", data.misspelled_count > 0);
    statAccuracy.textContent = `${data.accuracy_percent}%`;
    statAccuracy.classList.toggle("clean", data.misspelled_count === 0);
    statLatency.textContent = `${data.elapsed_ms} ms`;
  }

  async function runSpellCheck(immediate = false) {
    const text = editorInput.value;
    renderBackdrop(text, currentIssues);

    if (debounceTimer) clearTimeout(debounceTimer);

    const execute = async () => {
      if (activeAbortController) {
        activeAbortController.abort();
      }
      activeAbortController = new AbortController();
      setStatus("Checking…", true);

      try {
        const res = await fetch("/api/check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: activeAbortController.signal,
          body: JSON.stringify({ text })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        currentIssues = data.issues || [];
        if (activeIssueIndex >= currentIssues.length) {
          activeIssueIndex = -1;
          closePopover();
        }
        renderBackdrop(editorInput.value, currentIssues);
        renderIssuesPanel(currentIssues);
        updateMetrics(data);
        setStatus(
          data.misspelled_count === 0
            ? "No errors"
            : `${data.misspelled_count} issue${data.misspelled_count === 1 ? "" : "s"}`,
          false
        );
      } catch (err) {
        if (err.name !== "AbortError") {
          setStatus("Error checking text", false);
        }
      }
    };

    if (immediate) {
      execute();
    } else {
      debounceTimer = setTimeout(execute, 120);
    }
  }

  function findIssueAtCaret(caretPos) {
    return currentIssues.findIndex(
      (issue) => caretPos >= issue.start && caretPos <= issue.end
    );
  }

  function handleCaretInteraction() {
    const pos = editorInput.selectionStart;
    const endPos = editorInput.selectionEnd;
    if (pos !== endPos) {
      closePopover();
      return;
    }
    const idx = findIssueAtCaret(pos);
    if (idx >= 0) {
      openPopover(idx);
    } else {
      activeIssueIndex = -1;
      renderBackdrop(editorInput.value, currentIssues);
      highlightActiveIssueCard(-1);
      closePopover();
    }
  }

  async function loadHealth() {
    try {
      const healthRes = await fetch("/api/health");
      if (healthRes.ok) {
        const health = await healthRes.json();
        dictBadge.textContent = `Dictionary: ${health.dictionary_size.toLocaleString()} words`;
      }
    } catch {
      dictBadge.textContent = "Dictionary: offline";
    }
  }

  editorInput.addEventListener("input", (e) => {
    const isBoundary = e.data === " " || e.data === "\n" || /[.,!?;:]/.test(e.data || "");
    runSpellCheck(isBoundary);
  });
  editorInput.addEventListener("scroll", syncScroll);
  editorInput.addEventListener("click", handleCaretInteraction);
  editorInput.addEventListener("keyup", (e) => {
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
      handleCaretInteraction();
    }
  });

  popoverClose.addEventListener("click", closePopover);

  sampleSelect.addEventListener("change", () => {
    const key = sampleSelect.value;
    if (!key || !SAMPLES[key]) return;
    pushUndoSnapshot(editorInput.value);
    editorInput.value = SAMPLES[key];
    activeIssueIndex = -1;
    closePopover();
    runSpellCheck(true);
    sampleSelect.value = "";
  });

  btnFixAll.addEventListener("click", fixAllTopMatches);

  btnUndo.addEventListener("click", () => {
    if (undoStack.length === 0) return;
    editorInput.value = undoStack.pop();
    btnUndo.disabled = undoStack.length === 0;
    activeIssueIndex = -1;
    closePopover();
    runSpellCheck(true);
  });

  btnCopy.addEventListener("click", async () => {
    if (!editorInput.value) return;
    await navigator.clipboard.writeText(editorInput.value);
    const prev = btnCopy.textContent;
    btnCopy.textContent = "Copied!";
    setTimeout(() => { btnCopy.textContent = prev; }, 1200);
  });

  btnClear.addEventListener("click", () => {
    if (!editorInput.value) return;
    pushUndoSnapshot(editorInput.value);
    editorInput.value = "";
    activeIssueIndex = -1;
    closePopover();
    runSpellCheck(true);
  });

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      tabBtns.forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      tabPanes.forEach((pane) => {
        pane.classList.toggle("active", pane.id === `tab-${target}`);
      });
    });
  });

  editorInput.value = SAMPLES.email;
  loadHealth();
  runSpellCheck(true);
})();
