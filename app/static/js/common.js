/* ============================================================================
   Curevita Research – Shared Client Helpers (jQuery + Bootstrap 5)
   ========================================================================== */

(function (window, document) {
  "use strict";

  const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

  function getMetaCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function getCookie(name) {
    const prefix = encodeURIComponent(name) + "=";
    const parts = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < parts.length; i++) {
      const item = parts[i].trim();
      if (item.startsWith(prefix)) {
        return decodeURIComponent(item.slice(prefix.length));
      }
    }
    return "";
  }

  function getCsrfToken() {
    return getMetaCsrfToken() || getCookie("curevita_csrf");
  }

  // Configure jQuery AJAX to send X-CSRF-Token automatically on state-changing requests.
  if (window.jQuery) {
    window.jQuery.ajaxSetup({
      beforeSend: function (xhr, settings) {
        const method = (settings.type || "GET").toUpperCase();
        if (!SAFE_METHODS.has(method)) {
          const token = getCsrfToken();
          if (token) {
            xhr.setRequestHeader("X-CSRF-Token", token);
          }
        }
      },
    });
  }

  // Lightweight fetch wrapper injecting CSRF token and JSON headers.
  window.curevitaFetch = function (url, options) {
    const opts = Object.assign({ credentials: "same-origin" }, options || {});
    const method = (opts.method || "GET").toUpperCase();
    const headers = new Headers(opts.headers || {});
    if (!SAFE_METHODS.has(method)) {
      const token = getCsrfToken();
      if (token && !headers.has("X-CSRF-Token")) {
        headers.set("X-CSRF-Token", token);
      }
    }
    if (!headers.has("Accept")) {
      headers.set("Accept", "application/json");
    }
    opts.headers = headers;
    return window.fetch(url, opts);
  };

  // Render a dismissible Bootstrap toast / alert inside #cv-toast-container.
  window.curevitaNotify = function (message, level) {
    const variant = level || "info";
    let container = document.getElementById("cv-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "cv-toast-container";
      container.className = "toast-container position-fixed top-0 end-0 p-3";
      container.style.zIndex = "1080";
      document.body.appendChild(container);
    }

    const wrapper = document.createElement("div");
    wrapper.className = "toast align-items-center text-bg-" + variant + " border-0";
    wrapper.setAttribute("role", "status");
    wrapper.setAttribute("aria-live", "polite");

    const inner = document.createElement("div");
    inner.className = "d-flex";

    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = message;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-close btn-close-white me-2 m-auto";
    btn.setAttribute("data-bs-dismiss", "toast");
    btn.setAttribute("aria-label", "Close");

    inner.appendChild(body);
    inner.appendChild(btn);
    wrapper.appendChild(inner);
    container.appendChild(wrapper);

    if (window.bootstrap && window.bootstrap.Toast) {
      const toast = new window.bootstrap.Toast(wrapper, { delay: 4500 });
      wrapper.addEventListener("hidden.bs.toast", function () {
        wrapper.remove();
      });
      toast.show();
    }
  };

  document.addEventListener("DOMContentLoaded", function () {
    // Prevent accidental double form submission on standard POST forms.
    document.querySelectorAll("form[data-prevent-double-submit]").forEach(function (form) {
      form.addEventListener("submit", function () {
        if (form.checkValidity()) {
          form.querySelectorAll('button[type="submit"]').forEach(function (btn) {
            btn.disabled = true;
          });
        }
      });
    });

    // Confirmation dialog helper using data-confirm="Message".
    document.querySelectorAll("[data-confirm]").forEach(function (el) {
      el.addEventListener("click", function (ev) {
        const msg = el.getAttribute("data-confirm");
        if (msg && !window.confirm(msg)) {
          ev.preventDefault();
        }
      });
    });

    // One-click copy helper using data-copy-target="#elementId".
    document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const selector = btn.getAttribute("data-copy-target");
        const target = selector ? document.querySelector(selector) : null;
        if (!target || !navigator.clipboard) return;
        const text = target.innerText || target.value || "";
        navigator.clipboard.writeText(text).then(function () {
          window.curevitaNotify("Copied to clipboard.", "success");
        });
      });
    });
  });
})(window, document);
