(function () {
  "use strict";

  const ALLOWED_EXTENSIONS = new Set(["mp4", "mov", "mkv", "webm", "avi"]);
  const YOUTUBE_HOSTS = new Set([
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
  ]);
  const YOUTUBE_ID_REGEX = /^[A-Za-z0-9_-]{11}$/;

  document.addEventListener("DOMContentLoaded", () => {
    const workspaceRoot = document.getElementById("workspace-root");
    if (!workspaceRoot) return;

    const maxDurationMinutes = Number(workspaceRoot.dataset.maxMinutes || 10);
    const maxDurationSeconds = maxDurationMinutes * 60;
    const maxSizeMb = Number(workspaceRoot.dataset.maxSizeMb || 250);
    const initialJobId = (workspaceRoot.dataset.initialJobId || "").trim();

    const inputView = document.getElementById("input-view");
    const processingView = document.getElementById("processing-view");
    const tabUpload = document.getElementById("tab-upload");
    const tabYoutube = document.getElementById("tab-youtube");
    const panelUpload = document.getElementById("panel-upload");
    const panelYoutube = document.getElementById("panel-youtube");

    const dropzone = document.getElementById("upload-dropzone");
    const fileInput = document.getElementById("video-file-input");
    const browseBtn = document.getElementById("browse-files-btn");
    const selectedFileCard = document.getElementById("selected-file-card");
    const fileTypeBadge = document.getElementById("selected-file-type");
    const fileNameEl = document.getElementById("selected-file-name");
    const fileDetailsEl = document.getElementById("selected-file-details");
    const replaceFileBtn = document.getElementById("replace-file-btn");
    const removeFileBtn = document.getElementById("remove-file-btn");

    const youtubeInput = document.getElementById("youtube-url-input");
    const previewYoutubeBtn = document.getElementById("preview-youtube-btn");
    const youtubePreviewCard = document.getElementById("youtube-preview-card");
    const youtubeThumb = document.getElementById("youtube-preview-thumb");
    const youtubeTitle = document.getElementById("youtube-preview-title");
    const youtubeMeta = document.getElementById("youtube-preview-meta");

    const formError = document.getElementById("workspace-error");
    const generateBtn = document.getElementById("generate-summary-btn");

    let activeMode = "upload";
    let selectedFile = null;
    let selectedFileDuration = null;
    let isSubmitting = false;
    let previewRequestSeq = 0;

    function showError(msg) {
      if (!formError) return;
      if (!msg) {
        formError.classList.add("is-hidden");
        formError.textContent = "";
        return;
      }
      formError.textContent = msg;
      formError.classList.remove("is-hidden");
    }

    function setMode(mode) {
      activeMode = mode;
      showError("");
      const isUpload = mode === "upload";
      tabUpload.classList.toggle("is-active", isUpload);
      tabYoutube.classList.toggle("is-active", !isUpload);
      tabUpload.setAttribute("aria-selected", String(isUpload));
      tabYoutube.setAttribute("aria-selected", String(!isUpload));
      panelUpload.classList.toggle("is-hidden", !isUpload);
      panelYoutube.classList.toggle("is-hidden", isUpload);
    }

    tabUpload.addEventListener("click", () => setMode("upload"));
    tabYoutube.addEventListener("click", () => setMode("youtube"));

    function parseYouTubeIdClient(rawUrl) {
      try {
        const parsed = new URL(rawUrl.trim());
        if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
        const host = parsed.hostname.toLowerCase();
        if (!YOUTUBE_HOSTS.has(host)) return null;

        let id = null;
        if (host === "youtu.be") {
          id = parsed.pathname.replace(/^\/+/, "").split("/")[0];
        } else if (parsed.pathname === "/watch" || parsed.pathname === "/watch/") {
          id = parsed.searchParams.get("v");
        } else if (
          parsed.pathname.startsWith("/shorts/") ||
          parsed.pathname.startsWith("/embed/") ||
          parsed.pathname.startsWith("/live/")
        ) {
          const parts = parsed.pathname.split("/").filter(Boolean);
          if (parts.length >= 2) id = parts[1];
        }
        return id && YOUTUBE_ID_REGEX.test(id) ? id : null;
      } catch {
        return null;
      }
    }

    function clearSelectedFile() {
      selectedFile = null;
      selectedFileDuration = null;
      fileInput.value = "";
      selectedFileCard.classList.add("is-hidden");
      dropzone.classList.remove("is-hidden");
    }

    function probeClientVideoDuration(file) {
      return new Promise((resolve) => {
        const tempVideo = document.createElement("video");
        const objUrl = URL.createObjectURL(file);
        tempVideo.preload = "metadata";

        const cleanup = () => {
          URL.revokeObjectURL(objUrl);
          tempVideo.remove();
        };

        tempVideo.onloadedmetadata = () => {
          const dur = Number(tempVideo.duration);
          cleanup();
          resolve(Number.isFinite(dur) && dur > 0 ? dur : null);
        };
        tempVideo.onerror = () => {
          cleanup();
          resolve(null);
        };
        tempVideo.src = objUrl;
      });
    }

    async function handleFileSelection(file) {
      showError("");
      if (!file) return;

      const name = file.name || "";
      const ext = name.includes(".") ? name.split(".").pop().toLowerCase() : "";
      if (!ALLOWED_EXTENSIONS.has(ext)) {
        clearSelectedFile();
        showError(
          `Unsupported file format '.${ext || "unknown"}'. Supported formats: MP4, MOV, MKV, WEBM, and AVI.`
        );
        return;
      }

      if (file.size <= 0) {
        clearSelectedFile();
        showError("The selected file is empty.");
        return;
      }

      if (file.size > maxSizeMb * 1024 * 1024) {
        clearSelectedFile();
        showError(`File size exceeds the ${maxSizeMb} MB limit.`);
        return;
      }

      const duration = await probeClientVideoDuration(file);
      if (duration !== null && duration > maxDurationSeconds) {
        clearSelectedFile();
        showError(
          `This video is ${window.VideoMind.formatDuration(duration)} long, exceeding the ${maxDurationMinutes}-minute limit.`
        );
        return;
      }

      selectedFile = file;
      selectedFileDuration = duration;
      fileTypeBadge.textContent = ext.toUpperCase();
      fileNameEl.textContent = name;
      const sizeStr = window.VideoMind.formatBytes(file.size);
      const durStr = duration ? ` • ${window.VideoMind.formatDuration(duration)}` : "";
      fileDetailsEl.textContent = `${sizeStr} • ${file.type || "video/" + ext}${durStr}`;

      dropzone.classList.add("is-hidden");
      selectedFileCard.classList.remove("is-hidden");
    }

    browseBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      fileInput.click();
    });

    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });

    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files[0]) {
        handleFileSelection(fileInput.files[0]);
      }
    });

    ["dragenter", "dragover"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.add("is-dragover");
      });
    });

    ["dragleave", "drop"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.remove("is-dragover");
      });
    });

    dropzone.addEventListener("drop", (e) => {
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files[0]) {
        handleFileSelection(files[0]);
      }
    });

    replaceFileBtn.addEventListener("click", () => fileInput.click());
    removeFileBtn.addEventListener("click", () => {
      clearSelectedFile();
      showError("");
    });

    async function fetchYouTubePreview() {
      const url = youtubeInput.value.trim();
      youtubePreviewCard.classList.add("is-hidden");
      youtubeInput.classList.remove("is-invalid");

      if (!url) {
        showError("Please enter a YouTube video URL.");
        youtubeInput.classList.add("is-invalid");
        return false;
      }

      const ytId = parseYouTubeIdClient(url);
      if (!ytId) {
        showError(
          "Please enter a valid YouTube video URL (for example: https://www.youtube.com/watch?v=... or https://youtu.be/...)."
        );
        youtubeInput.classList.add("is-invalid");
        return false;
      }

      showError("");
      previewYoutubeBtn.disabled = true;
      const originalLabel = previewYoutubeBtn.textContent;
      previewYoutubeBtn.textContent = "Checking...";
      const seq = ++previewRequestSeq;

      try {
        const res = await fetch("/api/youtube/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url }),
        });
        const data = await res.json();
        if (seq !== previewRequestSeq) return false;

        if (!res.ok || !data.valid) {
          youtubeInput.classList.add("is-invalid");
          showError(data.error || "Unable to validate this YouTube video.");
          return false;
        }

        const meta = data.meta || {};
        youtubeTitle.textContent = meta.title || "YouTube Video";
        youtubeMeta.textContent = `${meta.uploader || "YouTube"} • Duration: ${window.VideoMind.formatDuration(meta.duration_seconds)}`;
        if (meta.thumbnail) {
          youtubeThumb.src = meta.thumbnail;
          youtubeThumb.classList.remove("is-hidden");
        } else {
          youtubeThumb.classList.add("is-hidden");
        }
        youtubePreviewCard.classList.remove("is-hidden");
        return true;
      } catch {
        if (seq === previewRequestSeq) {
          showError("Network error while checking YouTube video details.");
        }
        return false;
      } finally {
        previewYoutubeBtn.disabled = false;
        previewYoutubeBtn.textContent = originalLabel;
      }
    }

    previewYoutubeBtn.addEventListener("click", fetchYouTubePreview);
    youtubeInput.addEventListener("input", () => {
      youtubeInput.classList.remove("is-invalid");
      youtubePreviewCard.classList.add("is-hidden");
      showError("");
    });

    async function loadHealthStatus() {
      const badgeFF = document.getElementById("health-ffmpeg");
      const badgeWH = document.getElementById("health-whisper");
      const badgeOL = document.getElementById("health-ollama");
      const healthAlert = document.getElementById("health-warning");
      if (!badgeFF || !badgeWH || !badgeOL) return;

      try {
        const res = await fetch("/api/health");
        if (!res.ok) return;
        const data = await res.json();
        const deps = data.dependencies || {};

        const applyBadge = (el, name, dep) => {
          const ok = dep && dep.available;
          el.classList.remove("is-ok", "is-warn");
          el.classList.add(ok ? "is-ok" : "is-warn");
          el.querySelector(".health-label").textContent = `${name}: ${ok ? "Ready" : "Unavailable"}`;
          el.title = (dep && dep.message) || "";
        };

        applyBadge(badgeFF, "FFmpeg", deps.ffmpeg);
        applyBadge(badgeWH, "Whisper", deps.whisper);
        applyBadge(badgeOL, "Ollama", deps.ollama);

        const missing = Object.values(deps)
          .filter((d) => !d.available)
          .map((d) => d.message);

        if (missing.length && healthAlert) {
          healthAlert.textContent = missing[0];
          healthAlert.classList.remove("is-hidden");
        } else if (healthAlert) {
          healthAlert.classList.add("is-hidden");
        }
      } catch {
        // Ignore transient health check failure
      }
    }

    generateBtn.addEventListener("click", async () => {
      if (isSubmitting) return;
      showError("");

      if (activeMode === "upload" && !selectedFile) {
        showError("Please select or drop a video file before generating a summary.");
        return;
      }

      if (activeMode === "youtube") {
        const url = youtubeInput.value.trim();
        if (!parseYouTubeIdClient(url)) {
          youtubeInput.classList.add("is-invalid");
          showError(
            "Please enter a valid YouTube video URL before generating a summary."
          );
          return;
        }
      }

      isSubmitting = true;
      generateBtn.disabled = true;
      const originalHtml = generateBtn.innerHTML;
      generateBtn.textContent = "Starting Processing...";

      try {
        let res;
        if (activeMode === "upload") {
          const formData = new FormData();
          formData.append("video", selectedFile);
          res = await fetch("/api/upload", { method: "POST", body: formData });
        } else {
          res = await fetch("/api/youtube", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url: youtubeInput.value.trim() }),
          });
        }

        const data = await res.json();
        if (!res.ok) {
          showError(data.error || "Unable to start video processing.");
          return;
        }

        inputView.classList.add("is-hidden");
        processingView.classList.remove("is-hidden");
        window.history.replaceState({}, "", `/workspace?job_id=${encodeURIComponent(data.job_id)}`);
        if (window.VideoMindProcessing) {
          window.VideoMindProcessing.startPolling(data.job_id);
        }
      } catch {
        showError("Unable to reach the server. Please verify the Flask backend is running.");
      } finally {
        isSubmitting = false;
        generateBtn.disabled = false;
        generateBtn.innerHTML = originalHtml;
      }
    });

    window.VideoMindWorkspace = {
      resetToInput() {
        processingView.classList.add("is-hidden");
        inputView.classList.remove("is-hidden");
        window.history.replaceState({}, "", "/workspace");
        loadHealthStatus();
      },
    };

    loadHealthStatus();

    if (initialJobId && window.VideoMindProcessing) {
      inputView.classList.add("is-hidden");
      processingView.classList.remove("is-hidden");
      window.VideoMindProcessing.startPolling(initialJobId);
    }
  });
})();
