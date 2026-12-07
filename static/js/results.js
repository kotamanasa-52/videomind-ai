(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", () => {
    const dataScript = document.getElementById("job-data");
    if (!dataScript) return;

    let job;
    try {
      job = JSON.parse(dataScript.textContent);
    } catch {
      return;
    }

    const jobId = job.job_id;
    let currentSummary = job.summary || { sections: [], full_text: "" };

    const summaryContainer = document.getElementById("summary-sections-container");
    const copyBtn = document.getElementById("copy-summary-btn");
    const regenerateBtn = document.getElementById("regenerate-summary-btn");
    const downloadPdfBtn = document.getElementById("download-pdf-btn");
    const downloadTxtBtn = document.getElementById("download-txt-btn");
    const newVideoBtn = document.getElementById("new-video-btn");

    const searchInput = document.getElementById("summary-search-input");
    const searchPrevBtn = document.getElementById("search-prev-btn");
    const searchNextBtn = document.getElementById("search-next-btn");
    const searchClearBtn = document.getElementById("search-clear-btn");
    const searchCountEl = document.getElementById("search-match-count");

    const localVideoEl = document.getElementById("local-video-player");
    const localVideoFallback = document.getElementById("video-fallback-notice");

    let matchElements = [];
    let currentMatchIdx = -1;

    function appendFormattedInline(parent, text) {
      // Safely parse **bold** spans without using innerHTML on untrusted model output
      const parts = text.split(/(\*\*[^*]+\*\*)/g);
      for (const part of parts) {
        if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
          const strong = document.createElement("strong");
          strong.textContent = part.slice(2, -2);
          parent.appendChild(strong);
        } else if (part) {
          parent.appendChild(document.createTextNode(part));
        }
      }
    }

    function renderSummary(summary) {
      if (!summaryContainer) return;
      summaryContainer.innerHTML = "";

      const sections =
        summary.sections && summary.sections.length
          ? summary.sections
          : [{ title: "Summary", content: summary.full_text || "" }];

      sections.forEach((sec, index) => {
        const block = document.createElement("section");
        block.className = "summary-section-block";

        const h2 = document.createElement("h2");
        h2.className = "summary-section-title";
        h2.textContent = `${index + 1}. ${sec.title}`;
        block.appendChild(h2);

        const body = document.createElement("div");
        body.className = "summary-section-body";

        const lines = (sec.content || "").split(/\r?\n/);
        let activeList = null;

        const flushList = () => {
          if (activeList) {
            body.appendChild(activeList);
            activeList = null;
          }
        };

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) {
            flushList();
            continue;
          }
          if (/^[-•*]\s+/.test(line)) {
            if (!activeList) {
              activeList = document.createElement("ul");
            }
            const li = document.createElement("li");
            appendFormattedInline(li, line.replace(/^[-•*]\s+/, ""));
            activeList.appendChild(li);
          } else {
            flushList();
            const p = document.createElement("p");
            appendFormattedInline(p, line);
            body.appendChild(p);
          }
        }
        flushList();

        block.appendChild(body);
        summaryContainer.appendChild(block);
      });
    }

    function clearHighlights() {
      matchElements = [];
      currentMatchIdx = -1;
      if (summaryContainer) {
        renderSummary(currentSummary);
      }
      updateSearchUI();
    }

    function updateSearchUI() {
      const hasQuery = Boolean(searchInput && searchInput.value.trim());
      const count = matchElements.length;

      if (searchCountEl) {
        if (!hasQuery) {
          searchCountEl.textContent = "";
        } else if (count === 0) {
          searchCountEl.textContent = "0 / 0";
        } else {
          searchCountEl.textContent = `${currentMatchIdx + 1} / ${count}`;
        }
      }

      if (searchPrevBtn) searchPrevBtn.disabled = count === 0;
      if (searchNextBtn) searchNextBtn.disabled = count === 0;
      if (searchClearBtn) searchClearBtn.disabled = !hasQuery;
    }

    function focusMatch(index) {
      if (!matchElements.length) return;
      matchElements.forEach((el) => el.classList.remove("is-active"));
      currentMatchIdx = ((index % matchElements.length) + matchElements.length) % matchElements.length;
      const target = matchElements[currentMatchIdx];
      target.classList.add("is-active");
      target.scrollIntoView({ behavior: "smooth", block: "center" });
      updateSearchUI();
    }

    function applySearch(query) {
      renderSummary(currentSummary);
      matchElements = [];
      currentMatchIdx = -1;

      const trimmed = query.trim();
      if (!trimmed || !summaryContainer) {
        updateSearchUI();
        return;
      }

      const lowerQuery = trimmed.toLowerCase();
      const walker = document.createTreeWalker(
        summaryContainer,
        NodeFilter.SHOW_TEXT,
        null
      );

      const textNodes = [];
      let node;
      while ((node = walker.nextNode())) {
        if (node.nodeValue && node.nodeValue.toLowerCase().includes(lowerQuery)) {
          textNodes.push(node);
        }
      }

      for (const textNode of textNodes) {
        const text = textNode.nodeValue;
        const lowerText = text.toLowerCase();
        const frag = document.createDocumentFragment();
        let cursor = 0;

        while (cursor < text.length) {
          const foundIdx = lowerText.indexOf(lowerQuery, cursor);
          if (foundIdx === -1) {
            frag.appendChild(document.createTextNode(text.slice(cursor)));
            break;
          }
          if (foundIdx > cursor) {
            frag.appendChild(document.createTextNode(text.slice(cursor, foundIdx)));
          }
          const mark = document.createElement("mark");
          mark.className = "vm-highlight";
          mark.textContent = text.slice(foundIdx, foundIdx + trimmed.length);
          frag.appendChild(mark);
          matchElements.push(mark);
          cursor = foundIdx + trimmed.length;
        }
        textNode.parentNode.replaceChild(frag, textNode);
      }

      if (matchElements.length > 0) {
        focusMatch(0);
      } else {
        updateSearchUI();
      }
    }

    // Initialize summary display
    renderSummary(currentSummary);
    updateSearchUI();

    if (searchInput) {
      searchInput.addEventListener("input", () => applySearch(searchInput.value));
      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && matchElements.length > 0) {
          e.preventDefault();
          focusMatch(e.shiftKey ? currentMatchIdx - 1 : currentMatchIdx + 1);
        } else if (e.key === "Escape") {
          searchInput.value = "";
          clearHighlights();
        }
      });
    }

    if (searchPrevBtn) {
      searchPrevBtn.addEventListener("click", () => focusMatch(currentMatchIdx - 1));
    }
    if (searchNextBtn) {
      searchNextBtn.addEventListener("click", () => focusMatch(currentMatchIdx + 1));
    }
    if (searchClearBtn) {
      searchClearBtn.addEventListener("click", () => {
        if (searchInput) searchInput.value = "";
        clearHighlights();
        if (searchInput) searchInput.focus();
      });
    }

    // Copy summary
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const textToCopy = (currentSummary.full_text || "").trim();
        if (!textToCopy) {
          window.VideoMind.showToast("No summary content is available to copy.", "error");
          return;
        }
        try {
          if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(textToCopy);
          } else {
            const ta = document.createElement("textarea");
            ta.value = textToCopy;
            ta.setAttribute("readonly", "");
            ta.style.position = "fixed";
            ta.style.opacity = "0";
            document.body.appendChild(ta);
            ta.select();
            const copied = document.execCommand("copy");
            document.body.removeChild(ta);
            if (!copied) throw new Error("Copy rejected");
          }
          window.VideoMind.showToast("Summary copied to clipboard.", "success");
        } catch {
          window.VideoMind.showToast(
            "Unable to access clipboard. Please allow clipboard permissions or select the text manually.",
            "error"
          );
        }
      });
    }

    // Regenerate summary
    if (regenerateBtn) {
      regenerateBtn.addEventListener("click", async () => {
        if (regenerateBtn.disabled) return;
        regenerateBtn.disabled = true;
        const origHtml = regenerateBtn.innerHTML;
        regenerateBtn.innerHTML =
          '<svg class="spin-inline" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9" stroke-dasharray="42" stroke-dashoffset="12"/></svg><span>Regenerating...</span>';

        try {
          const res = await fetch(`/api/regenerate/${encodeURIComponent(jobId)}`, {
            method: "POST",
          });
          const data = await res.json();
          if (!res.ok) {
            window.VideoMind.showToast(
              data.error || "Could not regenerate summary. Previous summary preserved.",
              "error"
            );
            return;
          }
          currentSummary = data.summary;
          if (searchInput && searchInput.value.trim()) {
            applySearch(searchInput.value);
          } else {
            renderSummary(currentSummary);
          }
          window.VideoMind.showToast("Summary regenerated using local Ollama.", "success");
        } catch {
          window.VideoMind.showToast(
            "Network error while regenerating summary. Previous summary preserved.",
            "error"
          );
        } finally {
          regenerateBtn.disabled = false;
          regenerateBtn.innerHTML = origHtml;
        }
      });
    }

    // Download PDF & TXT
    if (downloadPdfBtn) {
      downloadPdfBtn.addEventListener("click", () => {
        window.VideoMind.showToast("Preparing PDF download...", "info");
      });
    }
    if (downloadTxtBtn) {
      downloadTxtBtn.addEventListener("click", () => {
        window.VideoMind.showToast("Downloading TXT summary...", "info");
      });
    }

    // Clean up temporary job media when leaving to summarize another video
    if (newVideoBtn) {
      newVideoBtn.addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          await fetch(`/api/job/${encodeURIComponent(jobId)}`, { method: "DELETE" });
        } catch {
          // Ignore cleanup network errors on navigation
        }
        window.location.assign("/workspace");
      });
    }

    // Local video playback error fallback
    if (localVideoEl && localVideoFallback) {
      localVideoEl.addEventListener("error", () => {
        localVideoEl.classList.add("is-hidden");
        localVideoFallback.classList.remove("is-hidden");
      });
    }
  });
})();
