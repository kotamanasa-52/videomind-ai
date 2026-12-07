(function () {
  "use strict";

  let activeTimer = null;
  let activeJobId = null;

  function renderStatus(data) {
    const spinner = document.getElementById("processing-spinner");
    const heading = document.getElementById("processing-heading");
    const subtext = document.getElementById("processing-subtext");
    const progressFill = document.getElementById("processing-progress-fill");
    const stageList = document.getElementById("processing-stage-list");
    const errorBox = document.getElementById("processing-error-box");
    const retryBtn = document.getElementById("retry-job-btn");
    const backBtn = document.getElementById("back-to-input-btn");

    const stages = data.stages || [];
    const completed = new Set(data.completed_stages || []);
    const isFailed = data.status === "failed";
    const isCompleted = data.status === "completed";

    if (progressFill) {
      // Progress bar reflects strictly completed stages only (never fabricated)
      const pct = stages.length ? Math.round((completed.size / stages.length) * 100) : 0;
      progressFill.style.width = `${pct}%`;
    }

    if (stageList) {
      stageList.innerHTML = "";
      stages.forEach((stage, index) => {
        const li = document.createElement("li");
        li.className = "stage-item";

        const done = completed.has(stage.key);
        const current = data.stage === stage.key && !done;

        if (done) {
          li.classList.add("is-done");
        } else if (isFailed && current) {
          li.classList.add("is-failed");
        } else if (current) {
          li.classList.add("is-active");
        }

        const marker = document.createElement("span");
        marker.className = "stage-marker";
        marker.textContent = done ? "✓" : isFailed && current ? "!" : String(index + 1);

        const label = document.createElement("span");
        label.textContent = stage.label;

        li.appendChild(marker);
        li.appendChild(label);
        stageList.appendChild(li);
      });
    }

    if (isFailed) {
      if (spinner) spinner.classList.add("is-hidden");
      if (heading) heading.textContent = "Processing Could Not Complete";
      if (subtext) subtext.textContent = "Review the message below to resolve the issue or retry.";
      if (errorBox) {
        errorBox.textContent = data.error || "An error occurred during video processing.";
        errorBox.classList.remove("is-hidden");
      }
      if (retryBtn) {
        retryBtn.classList.toggle("is-hidden", !data.retryable);
        retryBtn.disabled = false;
      }
      if (backBtn) backBtn.classList.remove("is-hidden");
    } else if (isCompleted) {
      if (spinner) spinner.classList.add("is-hidden");
      if (heading) heading.textContent = "Summary Ready";
      if (subtext) subtext.textContent = "Opening your VideoMind AI results workspace...";
      if (errorBox) errorBox.classList.add("is-hidden");
      if (retryBtn) retryBtn.classList.add("is-hidden");
      if (backBtn) backBtn.classList.add("is-hidden");
    } else {
      if (spinner) spinner.classList.remove("is-hidden");
      if (heading) heading.textContent = "Understanding Your Video...";
      if (subtext) {
        subtext.textContent =
          data.stage_message ||
          "VideoMind AI is extracting the important information from your video.";
      }
      if (errorBox) errorBox.classList.add("is-hidden");
      if (retryBtn) retryBtn.classList.add("is-hidden");
      if (backBtn) backBtn.classList.add("is-hidden");
    }
  }

  function stopPolling() {
    if (activeTimer !== null) {
      window.clearTimeout(activeTimer);
      activeTimer = null;
    }
  }

  async function pollOnce(jobId) {
    if (jobId !== activeJobId) return;

    try {
      const res = await fetch(`/api/status/${encodeURIComponent(jobId)}`, {
        cache: "no-store",
      });
      const data = await res.json();

      if (!res.ok) {
        stopPolling();
        renderStatus({
          status: "failed",
          stages: [],
          completed_stages: [],
          error: data.error || "This processing job has expired or could not be found.",
          retryable: false,
        });
        return;
      }

      renderStatus(data);

      if (data.status === "completed") {
        stopPolling();
        window.location.assign(`/results/${encodeURIComponent(jobId)}`);
        return;
      }

      if (data.status === "failed") {
        stopPolling();
        return;
      }

      activeTimer = window.setTimeout(() => pollOnce(jobId), 1200);
    } catch {
      stopPolling();
      renderStatus({
        status: "failed",
        stages: [],
        completed_stages: [],
        error: "Lost connection to the local Flask server while checking job progress.",
        retryable: true,
      });
    }
  }

  function startPolling(jobId) {
    stopPolling();
    activeJobId = jobId;
    pollOnce(jobId);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const retryBtn = document.getElementById("retry-job-btn");
    const backBtn = document.getElementById("back-to-input-btn");

    if (retryBtn) {
      retryBtn.addEventListener("click", async () => {
        if (!activeJobId) return;
        retryBtn.disabled = true;
        retryBtn.textContent = "Retrying...";
        try {
          const res = await fetch(`/api/retry/${encodeURIComponent(activeJobId)}`, {
            method: "POST",
          });
          const data = await res.json();
          if (!res.ok) {
            window.VideoMind.showToast(data.error || "Unable to retry job.", "error");
            retryBtn.disabled = false;
            retryBtn.textContent = "Retry Processing";
            return;
          }
          retryBtn.textContent = "Retry Processing";
          startPolling(activeJobId);
        } catch {
          window.VideoMind.showToast("Failed to reach server to retry.", "error");
          retryBtn.disabled = false;
          retryBtn.textContent = "Retry Processing";
        }
      });
    }

    if (backBtn) {
      backBtn.addEventListener("click", () => {
        stopPolling();
        activeJobId = null;
        if (window.VideoMindWorkspace) {
          window.VideoMindWorkspace.resetToInput();
        } else {
          window.location.assign("/workspace");
        }
      });
    }
  });

  window.VideoMindProcessing = {
    startPolling,
    stopPolling,
  };
})();
