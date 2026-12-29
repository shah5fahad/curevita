/* ============================================================================
   ADM02 – Admin Overview Dashboard Interactive SVG Charts & Live Refresh
   CSP-safe: zero inline scripts, zero external CDN dependencies.
   ========================================================================== */

(function (window, document) {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  const COLORS = {
    teal: "#0f766e",
    tealSoft: "rgba(15, 118, 110, 0.14)",
    navy: "#1e293b",
    blue: "#2563eb",
    amber: "#d97706",
    green: "#16a34a",
    indigo: "#4f46e5",
    rose: "#e11d48",
    slate: "#64748b",
  };

  const PAYMENT_COLORS = {
    pending: COLORS.amber,
    paid: COLORS.green,
    waived: COLORS.indigo,
  };

  const MODULE_COLORS = [
    COLORS.teal,
    COLORS.blue,
    COLORS.indigo,
    COLORS.navy,
    COLORS.amber,
    COLORS.rose,
  ];

  let tooltipEl = null;

  function ensureTooltip() {
    if (!tooltipEl) {
      tooltipEl = document.createElement("div");
      tooltipEl.className = "cv-chart-tooltip";
      tooltipEl.setAttribute("role", "tooltip");
      document.body.appendChild(tooltipEl);
    }
    return tooltipEl;
  }

  function showTooltip(ev, text) {
    const tip = ensureTooltip();
    tip.textContent = text;
    tip.style.left = ev.clientX + "px";
    tip.style.top = ev.clientY + "px";
    tip.classList.add("is-visible");
  }

  function moveTooltip(ev) {
    if (!tooltipEl || !tooltipEl.classList.contains("is-visible")) return;
    tooltipEl.style.left = ev.clientX + "px";
    tooltipEl.style.top = ev.clientY + "px";
  }

  function hideTooltip() {
    if (tooltipEl) {
      tooltipEl.classList.remove("is-visible");
    }
  }

  function bindTooltip(node, text) {
    node.addEventListener("mouseenter", function (ev) {
      showTooltip(ev, text);
    });
    node.addEventListener("mousemove", moveTooltip);
    node.addEventListener("mouseleave", hideTooltip);
    node.addEventListener("blur", hideTooltip);
  }

  function svgEl(tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        el.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) {
      el.textContent = String(text);
    }
    return el;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function niceMax(values) {
    const maxVal = values.reduce(function (m, v) {
      return v > m ? v : m;
    }, 0);
    if (maxVal <= 4) return 4;
    const step = Math.ceil(maxVal / 4);
    return step * 4;
  }

  function formatNumber(n) {
    const num = Number(n || 0);
    return num.toLocaleString("en-IN");
  }

  function formatCurrency(amount, currency) {
    const num = Number(amount || 0);
    const curr = currency || "INR";
    return (
      curr +
      " " +
      num.toLocaleString("en-IN", {
        minimumFractionDigits: num % 1 !== 0 ? 2 : 0,
        maximumFractionDigits: 2,
      })
    );
  }

  function renderEmptyState(container, message) {
    clearNode(container);
    const div = document.createElement("div");
    div.className = "cv-chart-empty";
    const icon = document.createElement("i");
    icon.className = "bi bi-bar-chart-line d-block fs-3 text-body-tertiary mb-2";
    div.appendChild(icon);
    const text = document.createElement("span");
    text.textContent = message;
    div.appendChild(text);
    container.appendChild(div);
  }

  // --- 1. Area / Line Chart: Monthly Applications ---
  function renderAreaChart(container, series, ariaLabel) {
    if (!container) return;
    if (!Array.isArray(series) || series.length === 0) {
      renderEmptyState(container, "No application trend data available.");
      return;
    }

    clearNode(container);
    const width = 560;
    const height = 220;
    const pad = { top: 18, right: 20, bottom: 34, left: 38 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const values = series.map(function (d) {
      return Number(d.count || 0);
    });
    const yMax = niceMax(values);
    const xStep = series.length > 1 ? plotW / (series.length - 1) : 0;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + width + " " + height,
      class: "cv-chart-svg",
      role: "img",
      "aria-label": ariaLabel,
    });
    svg.appendChild(svgEl("title", null, ariaLabel));

    // Horizontal gridlines & Y ticks
    for (let i = 0; i <= 4; i++) {
      const yVal = (yMax / 4) * i;
      const y = pad.top + plotH - (yVal / yMax) * plotH;
      svg.appendChild(
        svgEl("line", {
          x1: pad.left,
          y1: y,
          x2: width - pad.right,
          y2: y,
          class: "cv-chart-gridline",
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: pad.left - 8,
            y: y + 4,
            "text-anchor": "end",
            class: "cv-chart-axis-label",
          },
          Math.round(yVal)
        )
      );
    }

    const pts = series.map(function (d, idx) {
      const x = series.length > 1 ? pad.left + idx * xStep : pad.left + plotW / 2;
      const y = pad.top + plotH - (Number(d.count || 0) / yMax) * plotH;
      return { x: x, y: y, item: d };
    });

    // Area fill path
    if (pts.length > 1) {
      const areaParts = ["M", pts[0].x, pad.top + plotH];
      pts.forEach(function (p) {
        areaParts.push("L", p.x, p.y);
      });
      areaParts.push("L", pts[pts.length - 1].x, pad.top + plotH, "Z");
      svg.appendChild(
        svgEl("path", {
          d: areaParts.join(" "),
          fill: COLORS.tealSoft,
        })
      );

      // Line stroke
      const lineParts = pts.map(function (p, i) {
        return (i === 0 ? "M " : "L ") + p.x + " " + p.y;
      });
      svg.appendChild(
        svgEl("path", {
          d: lineParts.join(" "),
          fill: "none",
          stroke: COLORS.teal,
          "stroke-width": 2.5,
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
        })
      );
    }

    // X labels and interactive points
    pts.forEach(function (p) {
      svg.appendChild(
        svgEl(
          "text",
          {
            x: p.x,
            y: height - 10,
            "text-anchor": "middle",
            class: "cv-chart-axis-label",
          },
          p.item.label
        )
      );
      const circle = svgEl("circle", {
        cx: p.x,
        cy: p.y,
        r: 4.5,
        fill: "#ffffff",
        stroke: COLORS.teal,
        "stroke-width": 2.2,
        class: "cv-chart-point",
        tabindex: "0",
        "aria-label": p.item.label + ": " + p.item.count + " applications",
      });
      bindTooltip(circle, p.item.label + ": " + formatNumber(p.item.count) + " applications");
      svg.appendChild(circle);
    });

    container.appendChild(svg);
  }

  // --- 2. Donut Chart: Manual Fee Status Breakdown ---
  function renderDonutChart(container, legendEl, items, currency) {
    if (!container) return;
    clearNode(container);
    if (legendEl) clearNode(legendEl);

    const total = (items || []).reduce(function (sum, it) {
      return sum + Number(it.count || 0);
    }, 0);

    const size = 190;
    const cx = size / 2;
    const cy = size / 2;
    const radius = 68;
    const strokeW = 24;
    const circumference = 2 * Math.PI * radius;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + size + " " + size,
      class: "cv-chart-svg mx-auto",
      style: "max-width: 196px;",
      role: "img",
      "aria-label": "Manual payment record status distribution",
    });
    svg.appendChild(svgEl("title", null, "Manual payment record status distribution"));

    // Base neutral track ring
    svg.appendChild(
      svgEl("circle", {
        cx: cx,
        cy: cy,
        r: radius,
        fill: "none",
        stroke: "#e2e8f0",
        "stroke-width": strokeW,
      })
    );

    if (total > 0) {
      let offset = 0;
      items.forEach(function (it) {
        const count = Number(it.count || 0);
        if (count <= 0) return;
        const frac = count / total;
        const dash = frac * circumference;
        const color = PAYMENT_COLORS[it.key] || COLORS.slate;
        const seg = svgEl("circle", {
          cx: cx,
          cy: cy,
          r: radius,
          fill: "none",
          stroke: color,
          "stroke-width": strokeW,
          "stroke-dasharray": dash + " " + (circumference - dash),
          "stroke-dashoffset": -offset,
          transform: "rotate(-90 " + cx + " " + cy + ")",
          class: "cv-chart-donut-seg",
        });
        bindTooltip(
          seg,
          it.label +
            ": " +
            formatNumber(count) +
            " (" +
            Math.round(frac * 100) +
            "%) · " +
            formatCurrency(it.amount, currency)
        );
        svg.appendChild(seg);
        offset += dash;
      });
    }

    // Center total readout
    svg.appendChild(
      svgEl(
        "text",
        {
          x: cx,
          y: cy - 3,
          "text-anchor": "middle",
          style: "font-size: 24px; font-weight: 700; fill: #0f172a;",
        },
        formatNumber(total)
      )
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: cx,
          y: cy + 16,
          "text-anchor": "middle",
          class: "cv-chart-axis-label",
        },
        total === 1 ? "record" : "records"
      )
    );
    container.appendChild(svg);

    // Legend with counts and offline fee amounts
    if (legendEl && Array.isArray(items)) {
      items.forEach(function (it) {
        const row = document.createElement("div");
        row.className = "d-flex align-items-center justify-content-between gap-2 small py-1";

        const left = document.createElement("div");
        left.className = "d-flex align-items-center gap-2";
        const dot = document.createElement("span");
        dot.className = "cv-legend-dot";
        dot.style.backgroundColor = PAYMENT_COLORS[it.key] || COLORS.slate;
        const label = document.createElement("span");
        label.className = "fw-medium";
        label.textContent = it.label;
        left.appendChild(dot);
        left.appendChild(label);

        const right = document.createElement("div");
        right.className = "text-end text-nowrap";
        const countEl = document.createElement("span");
        countEl.className = "fw-bold me-2";
        countEl.textContent = formatNumber(it.count);
        const amtEl = document.createElement("span");
        amtEl.className = "text-body-secondary";
        amtEl.textContent = formatCurrency(it.amount, currency);
        right.appendChild(countEl);
        right.appendChild(amtEl);

        row.appendChild(left);
        row.appendChild(right);
        legendEl.appendChild(row);
      });
    }
  }

  // --- 3. Vertical Bar Chart: Monthly User Registrations ---
  function renderBarChart(container, series, ariaLabel) {
    if (!container) return;
    if (!Array.isArray(series) || series.length === 0) {
      renderEmptyState(container, "No registration trend data available.");
      return;
    }

    clearNode(container);
    const width = 560;
    const height = 220;
    const pad = { top: 20, right: 16, bottom: 34, left: 38 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const values = series.map(function (d) {
      return Number(d.count || 0);
    });
    const yMax = niceMax(values);
    const slotW = plotW / series.length;
    const barW = Math.min(38, Math.max(12, slotW * 0.56));

    const svg = svgEl("svg", {
      viewBox: "0 0 " + width + " " + height,
      class: "cv-chart-svg",
      role: "img",
      "aria-label": ariaLabel,
    });
    svg.appendChild(svgEl("title", null, ariaLabel));

    for (let i = 0; i <= 4; i++) {
      const yVal = (yMax / 4) * i;
      const y = pad.top + plotH - (yVal / yMax) * plotH;
      svg.appendChild(
        svgEl("line", {
          x1: pad.left,
          y1: y,
          x2: width - pad.right,
          y2: y,
          class: "cv-chart-gridline",
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: pad.left - 8,
            y: y + 4,
            "text-anchor": "end",
            class: "cv-chart-axis-label",
          },
          Math.round(yVal)
        )
      );
    }

    series.forEach(function (d, idx) {
      const val = Number(d.count || 0);
      const barH = (val / yMax) * plotH;
      const cx = pad.left + idx * slotW + slotW / 2;
      const x = cx - barW / 2;
      const y = pad.top + plotH - barH;

      const rect = svgEl("rect", {
        x: x,
        y: barH > 0 ? y : pad.top + plotH - 2,
        width: barW,
        height: barH > 0 ? barH : 2,
        rx: 4,
        fill: barH > 0 ? COLORS.navy : "#cbd5e1",
        class: "cv-chart-bar",
      });
      bindTooltip(rect, d.label + ": " + formatNumber(val) + " new users");
      svg.appendChild(rect);

      if (val > 0) {
        svg.appendChild(
          svgEl(
            "text",
            {
              x: cx,
              y: y - 5,
              "text-anchor": "middle",
              class: "cv-chart-value-label",
            },
            formatNumber(val)
          )
        );
      }

      svg.appendChild(
        svgEl(
          "text",
          {
            x: cx,
            y: height - 10,
            "text-anchor": "middle",
            class: "cv-chart-axis-label",
          },
          d.label
        )
      );
    });

    container.appendChild(svg);
  }

  // --- 4. Horizontal Bar Chart: Enquiries & Submissions by Module ---
  function renderHorizontalBars(container, items, ariaLabel) {
    if (!container) return;
    if (!Array.isArray(items) || items.length === 0) {
      renderEmptyState(container, "No enquiry data available.");
      return;
    }

    clearNode(container);
    const width = 560;
    const rowH = 34;
    const pad = { top: 8, right: 44, bottom: 8, left: 108 };
    const height = pad.top + pad.bottom + items.length * rowH;
    const plotW = width - pad.left - pad.right;

    const maxVal = Math.max(
      1,
      items.reduce(function (m, it) {
        const v = Number(it.count || 0);
        return v > m ? v : m;
      }, 0)
    );

    const svg = svgEl("svg", {
      viewBox: "0 0 " + width + " " + height,
      class: "cv-chart-svg",
      role: "img",
      "aria-label": ariaLabel,
    });
    svg.appendChild(svgEl("title", null, ariaLabel));

    items.forEach(function (it, idx) {
      const val = Number(it.count || 0);
      const y = pad.top + idx * rowH;
      const barH = 18;
      const barY = y + (rowH - barH) / 2;
      const barW = val > 0 ? Math.max(6, (val / maxVal) * plotW) : 0;

      svg.appendChild(
        svgEl(
          "text",
          {
            x: pad.left - 10,
            y: barY + barH - 4,
            "text-anchor": "end",
            class: "cv-chart-axis-label",
            style: "fill: #334155; font-size: 12px;",
          },
          it.label
        )
      );

      // Background track
      svg.appendChild(
        svgEl("rect", {
          x: pad.left,
          y: barY,
          width: plotW,
          height: barH,
          rx: 5,
          fill: "#f1f5f9",
        })
      );

      if (barW > 0) {
        const bar = svgEl("rect", {
          x: pad.left,
          y: barY,
          width: barW,
          height: barH,
          rx: 5,
          fill: MODULE_COLORS[idx % MODULE_COLORS.length],
          class: "cv-chart-bar",
        });
        bindTooltip(bar, it.label + ": " + formatNumber(val));
        svg.appendChild(bar);
      }

      svg.appendChild(
        svgEl(
          "text",
          {
            x: pad.left + plotW + 10,
            y: barY + barH - 4,
            "text-anchor": "start",
            class: "cv-chart-value-label",
          },
          formatNumber(val)
        )
      );
    });

    container.appendChild(svg);
  }

  function updateText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function renderAllCharts(payload) {
    if (!payload || !payload.charts) return;
    const charts = payload.charts;
    const stats = payload.stats || {};
    const months = (payload.period && payload.period.months) || 6;

    renderAreaChart(
      document.getElementById("chart-applications-monthly"),
      charts.applications_monthly,
      "Monthly applications over the last " + months + " months"
    );
    renderDonutChart(
      document.getElementById("chart-payment-status"),
      document.getElementById("chart-payment-legend"),
      charts.payment_status,
      stats.payments_currency || "INR"
    );
    renderBarChart(
      document.getElementById("chart-users-monthly"),
      charts.users_monthly,
      "New user registrations over the last " + months + " months"
    );
    renderHorizontalBars(
      document.getElementById("chart-enquiries-module"),
      charts.enquiries_by_module,
      "Enquiries and submissions by module"
    );

    updateText("label-apps-window", "Last " + months + " months");
    updateText("label-users-window", "Last " + months + " months");
  }

  function updatePrimaryKpis(stats) {
    if (!stats) return;
    updateText("kpi-users-total", formatNumber(stats.users_total));
    updateText("kpi-users-new", "+" + formatNumber(stats.users_new_30d) + " (30d)");
    updateText(
      "kpi-users-sub",
      formatNumber(stats.users_active) + " active · " + formatNumber(stats.users_verified) + " verified"
    );
    updateText("kpi-apps-total", formatNumber(stats.applications_total));
    updateText("kpi-apps-pending", formatNumber(stats.applications_pending) + " pending");
    updateText("kpi-apps-sub", "+" + formatNumber(stats.applications_new_30d) + " new (30d)");
    updateText("kpi-payments-pending", formatNumber(stats.payments_pending));
    updateText(
      "kpi-payments-amount",
      formatCurrency(stats.payments_pending_amount, stats.payments_currency)
    );
    updateText(
      "kpi-payments-sub",
      formatNumber(stats.payments_paid) + " paid · " + formatNumber(stats.payments_waived) + " waived"
    );
    updateText("kpi-tickets-unresolved", formatNumber(stats.tickets_unresolved));
    updateText(
      "kpi-tickets-sub",
      formatNumber(stats.tickets_open) +
        " open · " +
        formatNumber(stats.tickets_in_progress) +
        " in progress"
    );
  }

  function setActivePeriodButton(months) {
    document.querySelectorAll("[data-dashboard-months]").forEach(function (btn) {
      const btnMonths = Number(btn.getAttribute("data-dashboard-months"));
      if (btnMonths === months) {
        btn.classList.add("active");
        btn.setAttribute("aria-pressed", "true");
      } else {
        btn.classList.remove("active");
        btn.setAttribute("aria-pressed", "false");
      }
    });
  }

  function fetchStats(months, rootEl) {
    if (!window.curevitaFetch) return;
    if (rootEl) rootEl.classList.add("cv-dashboard-loading");
    window
      .curevitaFetch("/api/v1/admin/dashboard/stats?months=" + encodeURIComponent(months))
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (body) {
        if (body && body.data) {
          updatePrimaryKpis(body.data.stats);
          renderAllCharts(body.data);
          setActivePeriodButton(body.data.period ? body.data.period.months : months);
        }
      })
      .catch(function () {
        if (window.curevitaNotify) {
          window.curevitaNotify("Could not refresh dashboard statistics.", "danger");
        }
      })
      .finally(function () {
        if (rootEl) rootEl.classList.remove("cv-dashboard-loading");
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    const dataEl = document.getElementById("admin-dashboard-data");
    if (!dataEl) return;

    let initialPayload = null;
    try {
      initialPayload = JSON.parse(dataEl.textContent || "{}");
    } catch (_err) {
      return;
    }

    renderAllCharts(initialPayload);

    const rootEl = document.getElementById("admin-dashboard-charts");
    document.querySelectorAll("[data-dashboard-months]").forEach(function (btn) {
      btn.addEventListener("click", function (ev) {
        ev.preventDefault();
        const months = Number(btn.getAttribute("data-dashboard-months")) || 6;
        fetchStats(months, rootEl);
      });
    });

    const refreshBtn = document.getElementById("btn-dashboard-refresh");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", function () {
        const activeBtn = document.querySelector("[data-dashboard-months].active");
        const months = activeBtn ? Number(activeBtn.getAttribute("data-dashboard-months")) || 6 : 6;
        fetchStats(months, rootEl);
      });
    }
  });
})(window, document);
