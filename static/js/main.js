(function () {
  "use strict";

  const prefersReducedMotion =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function showToast(message, type = "info") {
    const stack = document.getElementById("toast-stack");
    if (!stack) return;

    const toast = document.createElement("div");
    toast.className = `toast ${type === "success" ? "is-success" : type === "error" ? "is-error" : ""}`;
    toast.setAttribute("role", "status");

    const textSpan = document.createElement("span");
    textSpan.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "toast-close";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => toast.remove());

    toast.appendChild(textSpan);
    toast.appendChild(closeBtn);
    stack.appendChild(toast);

    window.setTimeout(() => {
      if (toast.parentNode) {
        toast.remove();
      }
    }, 4500);
  }

  function formatDuration(seconds) {
    const total = Math.round(Number(seconds) || 0);
    if (total <= 0) return "Unknown";
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) {
      return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function formatBytes(bytes) {
    const val = Number(bytes) || 0;
    if (val < 1024) return `${val} B`;
    if (val < 1024 * 1024) return `${(val / 1024).toFixed(1)} KB`;
    return `${(val / (1024 * 1024)).toFixed(1)} MB`;
  }

  function initMobileMenu() {
    const menuBtn = document.getElementById("mobile-menu-btn");
    const drawer = document.getElementById("mobile-drawer");
    if (!menuBtn || !drawer) return;

    menuBtn.addEventListener("click", () => {
      const open = drawer.classList.toggle("is-open");
      menuBtn.setAttribute("aria-expanded", String(open));
    });

    drawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        drawer.classList.remove("is-open");
        menuBtn.setAttribute("aria-expanded", "false");
      });
    });
  }

  function initBlurTextAnimations() {
    const targets = document.querySelectorAll("[data-blur-text]");
    if (!targets.length) return;

    targets.forEach((el) => {
      const original = el.textContent.trim();
      const accentPhrase = el.getAttribute("data-accent-phrase") || "";
      if (!original || prefersReducedMotion) return;

      const words = original.split(/\s+/);
      el.textContent = "";
      words.forEach((word, idx) => {
        const span = document.createElement("span");
        span.className = "blur-word";
        if (accentPhrase && accentPhrase.split(/\s+/).includes(word)) {
          span.classList.add("gradient-text-accent");
        }
        span.style.animationDelay = `${idx * 55}ms`;
        span.textContent = word;
        el.appendChild(span);
        if (idx < words.length - 1) {
          el.appendChild(document.createTextNode(" "));
        }
      });
    });
  }

  // Lightweight ThreeUI-inspired ambient blush & cream canvas background
  function initAmbientCanvas() {
    const canvas = document.getElementById("ambient-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let rafId = null;
    let t = 0;

    const orbs = [
      { x: 0.18, y: 0.22, r: 0.36, color: "rgba(255, 214, 220, 0.42)", sx: 0.00025, sy: 0.00018 },
      { x: 0.82, y: 0.18, r: 0.32, color: "rgba(255, 241, 228, 0.72)", sx: -0.0002, sy: 0.00022 },
      { x: 0.65, y: 0.78, r: 0.34, color: "rgba(237, 190, 202, 0.28)", sx: 0.00018, sy: -0.0002 },
    ];

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      drawFrame();
    }

    function drawFrame() {
      ctx.clearRect(0, 0, width, height);
      const baseDim = Math.max(width, height);
      for (const orb of orbs) {
        const cx = (orb.x + Math.sin(t * orb.sx * 60) * 0.04) * width;
        const cy = (orb.y + Math.cos(t * orb.sy * 60) * 0.04) * height;
        const radius = orb.r * baseDim;
        const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
        grad.addColorStop(0, orb.color);
        grad.addColorStop(1, "rgba(252, 249, 246, 0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(cx, cy, radius, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    let lastDraw = 0;
    function tick(now) {
      if (document.hidden || prefersReducedMotion) return;
      if (now - lastDraw >= 42) {
        t += 1;
        lastDraw = now;
        drawFrame();
      }
      rafId = window.requestAnimationFrame(tick);
    }

    resize();
    window.addEventListener("resize", resize);
    if (!prefersReducedMotion) {
      rafId = window.requestAnimationFrame(tick);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden && !rafId) {
          rafId = window.requestAnimationFrame(tick);
        } else if (document.hidden && rafId) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        }
      });
    }
  }

  window.VideoMind = {
    showToast,
    formatDuration,
    formatBytes,
  };

  document.addEventListener("DOMContentLoaded", () => {
    initMobileMenu();
    initBlurTextAnimations();
    initAmbientCanvas();
  });
})();
