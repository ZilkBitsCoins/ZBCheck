/* ZBCheck 0.1.0 — frontend controller (no external dependencies) */
(function () {
  "use strict";

  var i18nNode = document.getElementById("js-i18n");
  var MSG = i18nNode ? i18nNode.dataset : {};
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var CSRF = csrfMeta ? csrfMeta.getAttribute("content") : "";
  var body = document.body;
  var page = body ? body.dataset.page : "";
  var lastReport = readLastReport();
  var diagnosticsCache = null;
  var reportPromise = null;
  var techLoaded = false;
  var techBusy = false;
  var sharePollTimer = null;
  var shareCountdownTimer = null;
  var activeShare = null;

  function msg(key, fallback) {
    var value = MSG[key];
    return value === undefined || value === null ? (fallback || "") : value;
  }

  function el(tag, className, textValue) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (textValue !== undefined && textValue !== null) node.textContent = String(textValue);
    return node;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function setText(selector, value) {
    document.querySelectorAll(selector).forEach(function (node) {
      node.textContent = value === undefined || value === null || value === "" ? "—" : String(value);
    });
  }

  function icon(name, size) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("width", String(size || 18));
    svg.setAttribute("height", String(size || 18));
    svg.setAttribute("aria-hidden", "true");
    var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-" + name);
    svg.appendChild(use);
    return svg;
  }

  function safeLevel(level) {
    return ["ok", "info", "warning", "error"].indexOf(level) >= 0 ? level : "info";
  }

  function statusLabel(level) {
    var key = "status" + safeLevel(level).charAt(0).toUpperCase() + safeLevel(level).slice(1);
    return msg(key, safeLevel(level));
  }

  function formatBytes(value) {
    var number = Number(value);
    if (!isFinite(number) || number < 0) return "—";
    var units = ["B", "KB", "MB", "GB", "TB"];
    var index = 0;
    while (number >= 1024 && index < units.length - 1) {
      number /= 1024;
      index += 1;
    }
    return (index === 0 ? Math.round(number) : number.toFixed(1)) + " " + units[index];
  }

  function formatDate(value) {
    if (!value) return "—";
    try {
      var date = new Date(value);
      if (isNaN(date.getTime())) return String(value);
      return new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
        dateStyle: "medium",
        timeStyle: "short"
      }).format(date);
    } catch (error) {
      return String(value);
    }
  }

  function formatCountdown(seconds) {
    var total = Math.max(0, Math.floor(Number(seconds) || 0));
    var minutes = Math.floor(total / 60);
    var remainder = total % 60;
    return String(minutes).padStart(2, "0") + ":" + String(remainder).padStart(2, "0");
  }

  function readLastReport() {
    try {
      var raw = window.sessionStorage.getItem("zbcheck-last-report");
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && /^[a-f0-9]{16}$/.test(parsed.id || "")) return parsed;
    } catch (error) {
      return null;
    }
    return null;
  }

  function saveLastReport(record) {
    lastReport = record;
    try {
      window.sessionStorage.setItem("zbcheck-last-report", JSON.stringify(record));
    } catch (error) {
      /* Session storage may be unavailable in hardened browsers. */
    }
  }

  function toast(message, type, options) {
    var stack = document.getElementById("toast-stack");
    if (!stack) return;
    type = ["success", "warning", "error", "info"].indexOf(type) >= 0 ? type : "info";
    var node = el("div", "toast toast-" + type);
    var iconName = type === "success" ? "check-circle" : type === "warning" ? "alert" : type === "error" ? "x-circle" : "info";
    node.appendChild(icon(iconName, 18));
    var content = el("div");
    content.appendChild(el("span", "", message));
    if (options && options.href) {
      content.appendChild(document.createTextNode(" "));
      var link = el("a", "text-link", options.label || msg("openReport", "Open"));
      link.href = options.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      content.appendChild(link);
    }
    node.appendChild(content);
    stack.appendChild(node);
    window.setTimeout(function () {
      node.classList.add("toast-out");
      window.setTimeout(function () {
        if (node.parentNode) node.parentNode.removeChild(node);
      }, 200);
    }, 5600);
  }

  class ApiError extends Error {
    constructor(code, status, payload) {
      super(code || "request_failed");
      this.code = code;
      this.status = status;
      this.payload = payload;
    }
  }

  async function api(path, options) {
    options = options || {};
    var headers = { Accept: "application/json", "X-CSRF-Token": CSRF };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    var request = {
      method: options.method || "GET",
      headers: headers,
      credentials: "same-origin",
      cache: "no-store"
    };
    if (options.body !== undefined) request.body = JSON.stringify(options.body);
    var response = await fetch(path, request);
    var payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
    if (!response.ok || (payload && payload.ok === false)) {
      throw new ApiError(payload && payload.error ? payload.error : "request_failed", response.status, payload);
    }
    return payload;
  }

  /* Theme ---------------------------------------------------------------- */
  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function applyTheme(theme, persist) {
    theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("zbcheck-theme", theme);
    } catch (error) {
      /* ignore */
    }
    document.querySelectorAll("[data-theme-icon-dark]").forEach(function (node) {
      node.hidden = theme === "dark";
    });
    document.querySelectorAll("[data-theme-icon-light]").forEach(function (node) {
      node.hidden = theme !== "dark";
    });
    document.querySelectorAll("[data-theme-choice]").forEach(function (node) {
      node.classList.toggle("selected", node.getAttribute("data-theme-choice") === theme);
    });
    if (persist) {
      api("/api/preferences", { method: "POST", body: { theme: theme } }).catch(function () {
        toast(msg("errorGeneric", "The operation could not be completed."), "warning");
      });
    }
  }

  function setupTheme() {
    applyTheme(currentTheme(), false);
    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      button.addEventListener("click", function () {
        applyTheme(currentTheme() === "dark" ? "light" : "dark", true);
      });
    });
    document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
      button.addEventListener("click", function () {
        applyTheme(button.getAttribute("data-theme-choice"), true);
      });
    });
  }

  /* Preferences ---------------------------------------------------------- */
  function setupLanguage() {
    document.querySelectorAll("[data-language-select]").forEach(function (select) {
      select.addEventListener("change", async function () {
        var previous = document.documentElement.lang;
        select.disabled = true;
        try {
          await api("/api/preferences", { method: "POST", body: { language: select.value } });
          toast(msg("saved"), "success");
          window.location.reload();
        } catch (error) {
          select.value = previous;
          select.disabled = false;
          toast(msg("errorGeneric"), "error");
        }
      });
    });
  }

  /* Layout and health ---------------------------------------------------- */
  function setupSidebar() {
    document.querySelectorAll("[data-sidebar-toggle]").forEach(function (button) {
      button.addEventListener("click", function () {
        body.classList.toggle("sidebar-open");
      });
    });
    document.querySelectorAll("[data-sidebar-close], .side-nav a").forEach(function (node) {
      node.addEventListener("click", function () {
        body.classList.remove("sidebar-open");
      });
    });
  }

  async function refreshHealth() {
    var online = false;
    try {
      var data = await api("/api/health", { method: "GET" });
      online = !!(data && data.ok);
    } catch (error) {
      online = false;
    }
    document.querySelectorAll("[data-server-label]").forEach(function (node) {
      node.textContent = online ? msg("serverOnline") : msg("serverOffline");
    });
    document.querySelectorAll("[data-server-dot]").forEach(function (node) {
      node.classList.toggle("status-dot-online", online);
      node.classList.toggle("status-dot-offline", !online);
    });
    document.querySelectorAll("[data-server-pill] .status-dot").forEach(function (node) {
      node.classList.toggle("status-dot-online", online);
      node.classList.toggle("status-dot-offline", !online);
    });
    document.querySelectorAll("[data-server-summary]").forEach(function (node) {
      node.textContent = online ? msg("serverOnline") : msg("serverOffline");
    });
  }

  async function loadDashboardSummary() {
    if (page !== "dashboard") return;
    try {
      var data = await api("/api/system/summary");
      var summary = data.summary || {};
      document.querySelectorAll('[data-quick="os"]').forEach(function (node) {
        node.textContent = summary.os || "Windows";
      });
      document.querySelectorAll('[data-quick="version"]').forEach(function (node) {
        var pieces = [];
        if (summary.edition) pieces.push(summary.edition);
        if (summary.version) pieces.push(summary.version);
        node.textContent = pieces.join(" · ") || msg("notAvailable");
      });
      document.querySelectorAll('[data-quick="architecture"]').forEach(function (node) {
        node.textContent = summary.architecture || msg("notAvailable");
      });
    } catch (error) {
      document.querySelectorAll("[data-quick]").forEach(function (node) {
        node.textContent = msg("notAvailable");
      });
    }
  }

  /* Diagnostics shared --------------------------------------------------- */
  async function getDiagnostics(force) {
    if (force) diagnosticsCache = null;
    if (diagnosticsCache) return diagnosticsCache;
    var path = "/api/diagnostics" + (force ? "?refresh=1" : "");
    var data = await api(path);
    diagnosticsCache = data.diagnostics;
    return diagnosticsCache;
  }

  function activationLabel(data, status) {
    var labels = data && data.labels && data.labels.activation ? data.labels.activation : {};
    return labels[status || "unknown"] || msg("notAvailable");
  }

  function serviceLabel(data, status) {
    var key = String(status || "").toLowerCase();
    var labels = data && data.labels && data.labels.service_status ? data.labels.service_status : {};
    return labels[key] || status || msg("notAvailable");
  }

  function factsGrid(rows) {
    var grid = el("div", "facts-grid");
    rows.forEach(function (row) {
      var item = el("div", "fact-row");
      item.appendChild(el("span", "", row[0]));
      var strong = el("strong", "", row[1] === undefined || row[1] === null || row[1] === "" ? msg("notAvailable") : row[1]);
      item.appendChild(strong);
      grid.appendChild(item);
    });
    return grid;
  }

  function checkList(checks, limit) {
    var list = el("div", "check-list");
    (checks || []).slice(0, limit || checks.length).forEach(function (check) {
      var level = safeLevel(check.level);
      var article = el("article", "check-item " + level);
      article.appendChild(el("div", "bar"));
      var content = el("div");
      var title = el("div", "check-title");
      title.appendChild(el("strong", "", check.title || ""));
      var badge = el("span", "badge badge-" + level);
      badge.appendChild(el("span", "status-dot"));
      badge.appendChild(document.createTextNode(statusLabel(level)));
      title.appendChild(badge);
      content.appendChild(title);
      content.appendChild(el("p", "", check.message || ""));
      if (check.recommendation) {
        var rec = el("p", "recommendation");
        rec.appendChild(el("strong", "", msg("labelRecommendation", "Recommendation") + ": "));
        rec.appendChild(document.createTextNode(check.recommendation));
        content.appendChild(rec);
      }
      article.appendChild(content);
      list.appendChild(article);
    });
    return list;
  }

  function summaryBoxes(summary) {
    var grid = el("div", "result-summary");
    [
      [msg("labelChecks", "Checks"), summary.total_checks],
      [msg("labelOk", "OK"), summary.ok],
      [msg("labelWarnings", "Warnings"), summary.warnings],
      [msg("labelErrors", "Errors"), summary.errors]
    ].forEach(function (item) {
      var box = el("div", "result-box");
      box.appendChild(el("span", "", item[0]));
      box.appendChild(el("strong", "", item[1] === undefined ? 0 : item[1]));
      grid.appendChild(box);
    });
    return grid;
  }

  function showUserResults(title, loading) {
    var panel = document.getElementById("user-results");
    var heading = document.getElementById("user-results-title");
    var content = document.getElementById("user-results-body");
    if (!panel || !content) return;
    panel.hidden = false;
    if (heading && title) heading.textContent = title;
    clear(content);
    if (loading) {
      var row = el("div", "loading-inline");
      row.appendChild(el("span", "spinner"));
      row.appendChild(document.createTextNode(msg("loading")));
      content.appendChild(row);
      panel.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function renderUserResults(data, focus) {
    var panel = document.getElementById("user-results");
    var content = document.getElementById("user-results-body");
    if (!panel || !content) return;
    showUserResults(document.getElementById("user-results-title") ? document.getElementById("user-results-title").textContent : "", false);
    clear(content);

    if (data.available === false) {
      var unavailable = el("div", "callout callout-error");
      unavailable.appendChild(icon("x-circle", 19));
      var unavailableBody = el("div");
      unavailableBody.appendChild(el("strong", "", statusLabel("error")));
      unavailableBody.appendChild(el("p", "", (data.errors && data.errors[0] && data.errors[0].message) || msg("errorGeneric")));
      unavailable.appendChild(unavailableBody);
      content.appendChild(unavailable);
    } else {
      content.appendChild(summaryBoxes(data.summary || {}));
    }

    var windows = data.windows || {};
    var hardware = data.hardware || {};
    var office = data.office || {};

    if (focus === "info") {
      var hwTitle = el("div", "user-result-section");
      hwTitle.appendChild(el("h3", "", msg("labelWindows")));
      hwTitle.appendChild(factsGrid([
        [msg("labelEdition"), windows.edition || windows.product_name],
        [msg("labelVersion"), windows.display_version || windows.version],
        [msg("labelArchitecture"), windows.architecture],
        [msg("labelProcessor"), hardware.cpu && hardware.cpu.name],
        [msg("labelMemory"), hardware.memory && formatBytes(hardware.memory.total_bytes)],
        [msg("labelSystem"), [hardware.system && hardware.system.manufacturer, hardware.system && hardware.system.model].filter(Boolean).join(" ")]
      ]));
      content.appendChild(hwTitle);

      if (hardware.disks && hardware.disks.length) {
        var disks = el("div", "user-result-section");
        disks.appendChild(el("h3", "", msg("labelStorage")));
        var rows = hardware.disks.map(function (disk) {
          return [disk.drive || "—", formatBytes(disk.free_bytes) + " / " + formatBytes(disk.total_bytes)];
        });
        disks.appendChild(factsGrid(rows));
        content.appendChild(disks);
      }
    }

    if (focus === "windows") {
      var winTitle = el("div", "user-result-section");
      winTitle.appendChild(el("h3", "", msg("labelWindows")));
      winTitle.appendChild(factsGrid([
        [msg("labelEdition"), windows.edition || windows.product_name],
        [msg("labelVersion"), windows.display_version || windows.version],
        [msg("labelBuild"), windows.full_build || windows.build],
        [msg("labelArchitecture"), windows.architecture],
        [msg("labelActivation"), activationLabel(data, windows.activation && windows.activation.status)],
        [msg("labelInstall"), formatDate(windows.install_date)]
      ]));
      content.appendChild(winTitle);
      var related = (data.diagnostics && data.diagnostics.checks ? data.diagnostics.checks : []).filter(function (check) {
        return ["windows_activation", "windows_update", "defender", "firewall", "pending_reboot", "event_errors", "uptime", "collector_unavailable"].indexOf(check.id) >= 0;
      });
      if (related.length) {
        var checkSection = el("div", "user-result-section");
        checkSection.appendChild(el("h3", "", msg("labelIssues")));
        checkSection.appendChild(checkList(related));
        content.appendChild(checkSection);
      }
    }

    if (focus === "office") {
      var officeTitle = el("div", "user-result-section");
      officeTitle.appendChild(el("h3", "", msg("labelOffice")));
      if (office.available) {
        officeTitle.appendChild(factsGrid([
          [msg("labelProducts"), (office.products || []).join(", ")],
          [msg("labelVersion"), office.version],
          [msg("labelArchitecture"), office.architecture],
          [msg("labelChannel"), office.update_channel],
          [msg("labelLicense"), activationLabel(data, office.licensing_status)]
        ]));
      } else {
        officeTitle.appendChild(el("p", "muted", msg("notAvailable")));
      }
      content.appendChild(officeTitle);
      var officeChecks = (data.diagnostics && data.diagnostics.checks ? data.diagnostics.checks : []).filter(function (check) {
        return check.id === "office" || check.id === "office_license";
      });
      if (officeChecks.length) {
        var officeCheckSection = el("div", "user-result-section");
        officeCheckSection.appendChild(el("h3", "", msg("labelIssues")));
        officeCheckSection.appendChild(checkList(officeChecks));
        content.appendChild(officeCheckSection);
      }
    }

    if (!data.available || (data.summary && data.summary.errors > 0)) {
      var help = el("div", "callout callout-warning callout-spaced");
      help.appendChild(icon("info", 18));
      var helpBody = el("div");
      helpBody.appendChild(el("strong", "", msg("labelRecommendation")));
      helpBody.appendChild(el("p", "", (data.recommendations && data.recommendations[0]) || msg("labelNoIssues")));
      help.appendChild(helpBody);
      content.appendChild(help);
    }

    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function setupUserMode() {
    if (page !== "user") return;
    document.querySelectorAll("[data-user-action]").forEach(function (button) {
      button.addEventListener("click", async function () {
        var focus = button.getAttribute("data-user-action");
        var titleNode = button.querySelector(".action-copy strong");
        showUserResults(titleNode ? titleNode.textContent : "", true);
        try {
          var data = await getDiagnostics(false);
          renderUserResults(data, focus);
        } catch (error) {
          showUserResults(titleNode ? titleNode.textContent : "", false);
          var content = document.getElementById("user-results-body");
          if (content) {
            var callout = el("div", "callout callout-error");
            callout.appendChild(icon("x-circle", 19));
            callout.appendChild(el("div", "", msg("errorGeneric")));
            content.appendChild(callout);
          }
          toast(msg("errorGeneric"), "error");
        }
      });
    });
    var collapse = document.querySelector("[data-collapse-results]");
    if (collapse) {
      collapse.addEventListener("click", function () {
        var panel = document.getElementById("user-results");
        if (panel) panel.hidden = true;
      });
    }
  }

  function setTechLoading(loading) {
    var node = document.getElementById("tech-loading");
    if (node) node.hidden = !loading;
  }

  function techError(message) {
    var box = document.getElementById("tech-error");
    var text = document.getElementById("tech-error-text");
    if (box) box.hidden = false;
    if (text) text.textContent = message || msg("errorGeneric");
  }

  function renderTech(data) {
    setTechLoading(false);
    var errorBox = document.getElementById("tech-error");
    if (errorBox) errorBox.hidden = true;

    var summary = data.summary || {};
    var overall = document.getElementById("tech-overall-status");
    if (overall) {
      overall.className = "badge badge-" + safeLevel(summary.status);
      overall.textContent = statusLabel(summary.status);
    }
    setText("#tech-total-checks", summary.total_checks);
    setText("#tech-ok-checks", summary.ok);
    setText("#tech-warning-checks", summary.warnings);
    setText("#tech-error-checks", summary.errors);
    setText("#tech-collected-at", formatDate(data.generated_at));

    var checks = data.diagnostics && data.diagnostics.checks ? data.diagnostics.checks.slice() : [];
    var overviewChecks = checks.slice().sort(function (a, b) {
      var rank = { error: 0, warning: 1, info: 2, ok: 3 };
      return (rank[safeLevel(a.level)] || 4) - (rank[safeLevel(b.level)] || 4);
    });
    var overviewNode = document.getElementById("tech-overview-checks");
    if (overviewNode) {
      clear(overviewNode);
      overviewNode.appendChild(checkList(overviewChecks, 7));
    }

    var windows = data.windows || {};
    var winSummary = document.getElementById("tech-overview-windows");
    if (winSummary) {
      clear(winSummary);
      winSummary.appendChild(factsGrid([
        [msg("labelEdition"), windows.edition || windows.product_name],
        [msg("labelVersion"), windows.display_version || windows.version],
        [msg("labelActivation"), activationLabel(data, windows.activation && windows.activation.status)]
      ]));
    }
    var hardware = data.hardware || {};
    var hwSummary = document.getElementById("tech-overview-hardware");
    if (hwSummary) {
      clear(hwSummary);
      hwSummary.appendChild(factsGrid([
        [msg("labelProcessor"), hardware.cpu && hardware.cpu.name],
        [msg("labelMemory"), hardware.memory && formatBytes(hardware.memory.total_bytes)],
        [msg("labelSystem"), [hardware.system && hardware.system.manufacturer, hardware.system && hardware.system.model].filter(Boolean).join(" ")]
      ]));
    }

    setText("#tech-win-edition", windows.edition || windows.product_name);
    setText("#tech-win-version", windows.display_version || windows.version);
    setText("#tech-win-build", windows.full_build || windows.build);
    setText("#tech-win-arch", windows.architecture);
    setText("#tech-win-install", formatDate(windows.install_date));
    setText("#tech-win-activation", activationLabel(data, windows.activation && windows.activation.status));
    setText("#tech-win-license", windows.activation && windows.activation.license_name);
    setText("#tech-win-update", windows.last_update && windows.last_update.id ? windows.last_update.id + (windows.last_update.installed_on ? " · " + formatDate(windows.last_update.installed_on) : "") : msg("notAvailable"));
    setText("#tech-ps-engine", (data.collector && data.collector.engine) + (data.collector && data.collector.powershell_version ? " " + data.collector.powershell_version : ""));

    var office = data.office || {};
    setText("#tech-office-products", (office.products || []).join(", "));
    setText("#tech-office-version", office.version);
    setText("#tech-office-arch", office.architecture);
    setText("#tech-office-channel", office.update_channel);
    setText("#tech-office-license", activationLabel(data, office.licensing_status));
    setText("#tech-office-source", office.source);
    var licenseBody = document.getElementById("tech-office-licenses");
    if (licenseBody) {
      clear(licenseBody);
      if (!office.licenses || !office.licenses.length) {
        var emptyRow = document.createElement("tr");
        var emptyCell = document.createElement("td");
        emptyCell.colSpan = 3;
        emptyCell.className = "muted";
        emptyCell.textContent = msg("noData");
        emptyRow.appendChild(emptyCell);
        licenseBody.appendChild(emptyRow);
      } else {
        office.licenses.forEach(function (license) {
          var row = document.createElement("tr");
          var name = document.createElement("td");
          name.textContent = license.name || msg("notAvailable");
          var status = document.createElement("td");
          status.textContent = activationLabel(data, license.status);
          var description = document.createElement("td");
          description.textContent = license.description || "—";
          row.appendChild(name);
          row.appendChild(status);
          row.appendChild(description);
          licenseBody.appendChild(row);
        });
      }
    }

    setText("#tech-hw-cpu", hardware.cpu && hardware.cpu.name);
    setText("#tech-hw-cores", hardware.cpu && hardware.cpu.cores !== null ? (hardware.cpu.cores + " / " + (hardware.cpu.logical_processors || "—")) : msg("notAvailable"));
    setText("#tech-hw-memory", hardware.memory && formatBytes(hardware.memory.total_bytes));
    setText("#tech-hw-system", [hardware.system && hardware.system.manufacturer, hardware.system && hardware.system.model].filter(Boolean).join(" "));
    setText("#tech-hw-gpu", (hardware.gpus || []).map(function (gpu) { return gpu.name; }).join(", "));
    var diskBody = document.getElementById("tech-hw-disks");
    if (diskBody) {
      clear(diskBody);
      (hardware.disks || []).forEach(function (disk) {
        var row = document.createElement("tr");
        [disk.drive || "—", disk.filesystem || "—", formatBytes(disk.total_bytes), formatBytes(disk.free_bytes), disk.used_percent === null ? "—" : disk.used_percent + "%"].forEach(function (value) {
          var cell = document.createElement("td");
          cell.textContent = value;
          row.appendChild(cell);
        });
        diskBody.appendChild(row);
      });
    }

    var serviceBody = document.getElementById("tech-services");
    if (serviceBody) {
      clear(serviceBody);
      (data.services || []).forEach(function (service) {
        var row = document.createElement("tr");
        var nameCell = document.createElement("td");
        nameCell.appendChild(el("strong", "", service.name));
        if (service.display_name) {
          nameCell.appendChild(document.createElement("br"));
          nameCell.appendChild(el("span", "muted small", service.display_name));
        }
        var statusCell = document.createElement("td");
        var normalized = String(service.status || "").toLowerCase();
        var state = el("span", "state " + (normalized === "running" ? "state-ok" : normalized === "stopped" ? "state-muted" : "state-warning"));
        state.appendChild(el("span", "status-dot"));
        state.appendChild(document.createTextNode(serviceLabel(data, service.status)));
        statusCell.appendChild(state);
        var startup = document.createElement("td");
        startup.textContent = service.start_mode || "—";
        row.appendChild(nameCell);
        row.appendChild(statusCell);
        row.appendChild(startup);
        serviceBody.appendChild(row);
      });
    }

    var checksNode = document.getElementById("tech-checks");
    if (checksNode) {
      clear(checksNode);
      checksNode.appendChild(checkList(checks));
    }

    var eventNode = document.getElementById("tech-event-errors");
    if (eventNode) {
      clear(eventNode);
      var events = data.diagnostics && data.diagnostics.event_errors ? data.diagnostics.event_errors : [];
      if (!events.length) {
        eventNode.appendChild(el("p", "muted", msg("noEventErrors", "No recent system errors were found.")));
      } else {
        events.slice(0, 25).forEach(function (event) {
          var row = el("div", "event-row");
          row.appendChild(el("strong", "", "#" + (event.id || "—")));
          row.appendChild(el("span", "", event.provider || "—"));
          row.appendChild(el("span", "", formatDate(event.time)));
          eventNode.appendChild(row);
        });
      }
    }
  }

  async function loadTech(force) {
    if (page !== "technician" || techBusy) return;
    techBusy = true;
    setTechLoading(true);
    var errorBox = document.getElementById("tech-error");
    if (errorBox) errorBox.hidden = true;
    try {
      var data = await getDiagnostics(force);
      renderTech(data);
      techLoaded = true;
    } catch (error) {
      setTechLoading(false);
      techError(msg("errorGeneric"));
      toast(msg("errorGeneric"), "error");
    } finally {
      techBusy = false;
    }
  }

  function setupTechnician() {
    if (page !== "technician") return;
    document.querySelectorAll("[data-tech-target]").forEach(function (button) {
      button.addEventListener("click", function () {
        var target = button.getAttribute("data-tech-target");
        document.querySelectorAll("[data-tech-target]").forEach(function (item) {
          item.classList.toggle("active", item === button);
        });
        document.querySelectorAll("[data-tech-section]").forEach(function (section) {
          section.hidden = section.getAttribute("data-tech-section") !== target;
        });
      });
    });
    document.querySelectorAll("[data-refresh-diagnostics]").forEach(function (button) {
      button.addEventListener("click", function () {
        loadTech(true);
      });
    });
    var logsModal = document.getElementById("logs-modal");
    document.querySelectorAll("[data-view-logs]").forEach(function (button) {
      button.addEventListener("click", async function () {
        if (!logsModal) return;
        logsModal.hidden = false;
        body.classList.add("modal-open");
        var content = document.getElementById("logs-content");
        if (content) content.textContent = msg("loading");
        try {
          var data = await api("/api/logs");
          if (content) content.textContent = data.content || msg("logsEmpty");
        } catch (error) {
          if (content) content.textContent = msg("errorGeneric");
        }
      });
    });
    document.querySelectorAll("[data-logs-close]").forEach(function (node) {
      node.addEventListener("click", function () {
        if (logsModal) logsModal.hidden = true;
        body.classList.remove("modal-open");
      });
    });
    loadTech(false);
  }

  async function loadReports() {
    var container = document.getElementById("tech-reports-list");
    if (!container) return;
    try {
      var data = await api("/api/reports");
      clear(container);
      if (!data.reports || !data.reports.length) {
        container.appendChild(el("p", "muted", msg("labelNotGenerated")));
        return;
      }
      data.reports.forEach(function (report) {
        var row = el("div", "report-row");
        var main = el("div", "report-row-main");
        main.appendChild(el("strong", "", report.report_id));
        var pieces = [formatDate(report.created_at)];
        if (report.status_label) pieces.push(report.status_label);
        if (report.warnings !== undefined) pieces.push(msg("labelWarnings") + ": " + report.warnings);
        main.appendChild(el("small", "", pieces.join(" · ")));
        var actions = el("div", "report-row-actions");
        var view = el("a", "button button-secondary", msg("labelView"));
        view.href = "/reports/" + encodeURIComponent(report.report_id) + "/view";
        view.target = "_blank";
        view.rel = "noopener noreferrer";
        var download = el("a", "button button-ghost", msg("labelDownload"));
        download.href = "/reports/" + encodeURIComponent(report.report_id) + "/download";
        actions.appendChild(view);
        actions.appendChild(download);
        row.appendChild(main);
        row.appendChild(actions);
        container.appendChild(row);
      });
    } catch (error) {
      clear(container);
      container.appendChild(el("p", "muted", msg("errorGeneric")));
    }
  }

  /* Reports -------------------------------------------------------------- */
  async function generateReport(options) {
    options = options || {};
    if (reportPromise) return reportPromise;
    document.querySelectorAll("[data-generate-report]").forEach(function (button) {
      button.disabled = true;
    });
    if (!options.silent) toast(msg("reportGenerating"), "info");
    reportPromise = (async function () {
      var data = await api("/api/reports/generate", { method: "POST", body: {} });
      var record = {
        id: data.report.report_id,
        url: data.url,
        download: data.download_url,
        created_at: data.report.created_at,
        status: data.report.status
      };
      saveLastReport(record);
      if (!options.silent) toast(msg("reportGenerated"), "success");
      if (page === "technician") loadReports();
      if (page === "user") renderReportReady(record);
      return record;
    })();
    try {
      return await reportPromise;
    } catch (error) {
      toast(msg("reportFailed"), "error");
      throw error;
    } finally {
      reportPromise = null;
      document.querySelectorAll("[data-generate-report]").forEach(function (button) {
        button.disabled = false;
      });
    }
  }

  function renderReportReady(record) {
    if (page !== "user") return;
    var panel = document.getElementById("user-results");
    var content = document.getElementById("user-results-body");
    if (!panel || !content) return;
    panel.hidden = false;
    setText("#user-results-title", msg("labelReportReady"));
    clear(content);
    var callout = el("div", "callout callout-success");
    callout.appendChild(icon("check-circle", 19));
    var text = el("div");
    text.appendChild(el("strong", "", msg("reportGenerated")));
    text.appendChild(el("p", "", msg("labelGenerated") + ": " + formatDate(record.created_at)));
    callout.appendChild(text);
    content.appendChild(callout);
    var actions = el("div", "hero-actions");
    var open = el("a", "button button-primary", msg("labelOpenReport"));
    open.href = record.url;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.appendChild(icon("external", 16));
    var share = el("button", "button button-secondary", msg("shareButton", "Share report"));    share.type = "button";
    share.setAttribute("data-open-share", "");
    share.addEventListener("click", openShareModal);
    actions.appendChild(open);
    actions.appendChild(share);
    content.appendChild(actions);
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /* Share ---------------------------------------------------------------- */
  function shareElements() {
    return {
      modal: document.getElementById("share-modal"),
      loading: document.getElementById("share-summary-loading"),
      confirm: document.getElementById("share-confirm"),
      progress: document.getElementById("share-progress"),
      progressText: document.getElementById("share-progress-text"),
      active: document.getElementById("share-active"),
      error: document.getElementById("share-error"),
      errorText: document.getElementById("share-error-text"),
      stopped: document.getElementById("share-stopped"),
      stoppedText: document.getElementById("share-stopped-text"),
      start: document.getElementById("share-start-btn"),
      stop: document.getElementById("share-stop-btn"),
      retry: document.getElementById("share-retry-btn"),
      url: document.getElementById("share-url"),
      countdown: document.getElementById("share-countdown"),
      open: document.getElementById("share-open-link"),
      whatsapp: document.getElementById("share-whatsapp"),
      reportId: document.getElementById("share-report-id"),
      reportStatus: document.getElementById("share-report-status"),
      summaryWindows: document.getElementById("share-summary-windows"),
      summaryOffice: document.getElementById("share-summary-office"),
      summaryHardware: document.getElementById("share-summary-hardware"),
      summaryChecks: document.getElementById("share-summary-checks")
    };
  }

  function hideSharePanels(except) {
    var ui = shareElements();
    ["loading", "confirm", "progress", "active", "error", "stopped"].forEach(function (name) {
      if (ui[name]) ui[name].hidden = name !== except;
    });
  }

  function stopSharePolling() {
    if (sharePollTimer) {
      window.clearTimeout(sharePollTimer);
      sharePollTimer = null;
    }
    if (shareCountdownTimer) {
      window.clearInterval(shareCountdownTimer);
      shareCountdownTimer = null;
    }
  }

  async function openShareModal() {
    var ui = shareElements();
    if (!ui.modal) return;
    ui.modal.hidden = false;
    body.classList.add("modal-open");
    // Check whether a publication already exists.
    try {
      var current = await api("/api/share/status");
      var status = current.share || {};
      if (["preparing", "starting_server", "connecting", "active"].indexOf(status.state) >= 0) {
        if (status.report_id) saveLastReport({ id: status.report_id, url: status.url || "", created_at: status.started_at });
        hideSharePanels(status.state === "active" ? "active" : "progress");
        renderShareStatus(status);
        startSharePolling();
        return;
      }
    } catch (error) {
      /* Continue with the normal flow. */
    }
    hideSharePanels("loading");
    if (ui.start) ui.start.hidden = true;
    if (ui.stop) ui.stop.hidden = true;
    if (ui.retry) ui.retry.hidden = true;
    try {
      var record = lastReport;
      if (!record) {
        toast(msg("generateFirst"), "info");
        record = await generateReport({ silent: true });
      }
      await loadShareSummary(record);
    } catch (error) {
      hideSharePanels("error");
      if (ui.errorText) ui.errorText.textContent = msg("shareFailed");
    }
  }

  async function loadShareSummary(record) {
    var ui = shareElements();
    var data;
    try {
      data = await api("/api/reports/" + encodeURIComponent(record.id) + "/summary");
    } catch (error) {
      if (error.status === 404) {
        lastReport = null;
        try { window.sessionStorage.removeItem("zbcheck-last-report"); } catch (ignored) {}
        if (!record.__retried) {
          var fresh = await generateReport({ silent: true });
          fresh.__retried = true;
          return loadShareSummary(fresh);
        }
      }
      throw error;
    }
    var summary = data.summary || {};
    hideSharePanels("confirm");
    if (ui.start) {
      ui.start.hidden = false;
      ui.start.disabled = false;
    }
    if (ui.stop) ui.stop.hidden = true;
    if (ui.retry) ui.retry.hidden = true;
    if (ui.reportId) ui.reportId.textContent = summary.report_id || record.id;
    if (ui.reportStatus) {
      ui.reportStatus.className = "badge badge-" + safeLevel(summary.status);
      ui.reportStatus.textContent = summary.status_label || statusLabel(summary.status);
    }
    if (ui.summaryWindows) {
      var win = summary.windows || {};
      ui.summaryWindows.textContent = [win.edition, win.version].filter(Boolean).join(" · ") || msg("notAvailable");
    }
    if (ui.summaryOffice) {
      var office = summary.office || {};
      ui.summaryOffice.textContent = office.available ? (office.products || []).join(", ") || msg("available") : msg("notAvailable");
    }
    if (ui.summaryHardware) {
      var hw = summary.hardware || {};
      ui.summaryHardware.textContent = [hw.cpu, hw.memory].filter(Boolean).join(" · ") || msg("notAvailable");
    }
    if (ui.summaryChecks) {
      var parts = [String(summary.total_checks || 0)];
      if (summary.warnings) parts.push(msg("labelWarnings") + ": " + summary.warnings);
      if (summary.errors) parts.push(msg("labelErrors") + ": " + summary.errors);
      ui.summaryChecks.textContent = parts.join(" · ");
    }
  }

  function renderShareStatus(status) {
    var ui = shareElements();
    activeShare = status;
    var state = status.state || "idle";
    if (state === "active") {
      hideSharePanels("active");
      if (ui.url) ui.url.value = status.url || "";
      if (ui.open) {
        if (status.url && /^https:\/\/[a-z0-9-]+\.trycloudflare\.com\/r\/[A-Za-z0-9_-]+\//.test(status.url)) {
          ui.open.href = status.url;
        } else {
          ui.open.removeAttribute("href");
        }
      }
      if (ui.whatsapp) {
        ui.whatsapp.href = status.url ? "https://wa.me/?text=" + encodeURIComponent(status.url) : "#";
      }
      if (ui.countdown) ui.countdown.textContent = formatCountdown(status.remaining_seconds);
      if (ui.stop) ui.stop.hidden = false;
      if (ui.start) ui.start.hidden = true;
      if (ui.retry) ui.retry.hidden = true;
      startCountdown(status.remaining_seconds);
    } else if (["preparing", "starting_server", "connecting", "stopping"].indexOf(state) >= 0) {
      hideSharePanels("progress");
      if (ui.progressText) ui.progressText.textContent = status.message || msg("sharePreparing");
      if (ui.stop) ui.stop.hidden = state === "stopping";
      if (ui.start) ui.start.hidden = true;
    } else if (state === "error") {
      hideSharePanels("error");
      if (ui.errorText) ui.errorText.textContent = status.message || msg("shareFailed");
      if (ui.retry) ui.retry.hidden = false;
      if (ui.stop) ui.stop.hidden = true;
      if (ui.start) ui.start.hidden = true;
      stopSharePolling();
    } else if (state === "stopped") {
      hideSharePanels("stopped");
      if (ui.stoppedText) ui.stoppedText.textContent = status.message || msg("shareStopped");
      if (ui.stop) ui.stop.hidden = true;
      if (ui.retry) ui.retry.hidden = false;
      if (ui.start) ui.start.hidden = true;
      stopSharePolling();
    }
  }

  function startCountdown(remaining) {
    var ui = shareElements();
    if (shareCountdownTimer) window.clearInterval(shareCountdownTimer);
    var seconds = Math.max(0, Number(remaining) || 0);
    if (ui.countdown) ui.countdown.textContent = formatCountdown(seconds);
    shareCountdownTimer = window.setInterval(function () {
      seconds = Math.max(0, seconds - 1);
      if (ui.countdown) ui.countdown.textContent = formatCountdown(seconds);
      if (seconds <= 0) window.clearInterval(shareCountdownTimer);
    }, 1000);
  }

  function startSharePolling() {
    if (sharePollTimer) return;
    var poll = async function () {
      sharePollTimer = null;
      if (!shareElements().modal || shareElements().modal.hidden) return;
      try {
        var data = await api("/api/share/status");
        var status = data.share || {};
        renderShareStatus(status);
        if (["preparing", "starting_server", "connecting", "active"].indexOf(status.state) >= 0) {
          sharePollTimer = window.setTimeout(poll, status.state === "active" ? 5000 : 1000);
        }
      } catch (error) {
        sharePollTimer = window.setTimeout(poll, 2500);
      }
    };
    sharePollTimer = window.setTimeout(poll, 700);
  }

  async function startShare() {
    var ui = shareElements();
    if (!lastReport) {
      toast(msg("noReport"), "warning");
      return;
    }
    hideSharePanels("progress");
    if (ui.start) ui.start.hidden = true;
    if (ui.stop) ui.stop.hidden = true;
    if (ui.progressText) ui.progressText.textContent = msg("sharePreparing");
    try {
      var data = await api("/api/share/start", { method: "POST", body: { report_id: lastReport.id } });
      renderShareStatus(data.share || {});
      startSharePolling();
    } catch (error) {
      if (error.code === "already_active") {
        try {
          var status = await api("/api/share/status");
          renderShareStatus(status.share || {});
          startSharePolling();
          return;
        } catch (ignored) { /* fall through */ }
      }
      hideSharePanels("error");
      if (ui.errorText) {
        ui.errorText.textContent = error.code === "cloudflared_not_found"
          ? msg("cloudflaredMissing")
          : msg("shareFailed");
      }
      if (ui.retry) ui.retry.hidden = false;
    }
  }

  async function stopShare() {
    if (!window.confirm(msg("confirmStopShare"))) return;
    try {
      var data = await api("/api/share/stop", { method: "POST", body: {} });
      renderShareStatus(data.share || {});
      toast(msg("shareStopped"), "info");
    } catch (error) {
      toast(msg("shareStopFailed"), "error");
    }
  }

  async function copyShareLink() {
    var ui = shareElements();
    if (!ui.url || !ui.url.value) return;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(ui.url.value);
      } else {
        ui.url.focus();
        ui.url.select();
        document.execCommand("copy");
      }
      toast(msg("copied"), "success");
    } catch (error) {
      toast(msg("copyFailed"), "error");
    }
  }

  function closeShareModal() {
    var ui = shareElements();
    if (!ui.modal) return;
    ui.modal.hidden = true;
    body.classList.remove("modal-open");
    stopSharePolling();
  }

  function setupShareModal() {
    var ui = shareElements();
    if (!ui.modal) return;
    document.querySelectorAll("[data-share-close]").forEach(function (node) {
      node.addEventListener("click", closeShareModal);
    });
    document.querySelectorAll("[data-open-share]").forEach(function (button) {
      button.addEventListener("click", openShareModal);
    });
    if (ui.start) ui.start.addEventListener("click", startShare);
    if (ui.stop) ui.stop.addEventListener("click", stopShare);
    if (ui.retry) {
      ui.retry.addEventListener("click", function () {
        if (lastReport) {
          loadShareSummary(lastReport).catch(function () {
            hideSharePanels("error");
            if (ui.errorText) ui.errorText.textContent = msg("shareFailed");
          });
        } else {
          openShareModal();
        }
      });
    }
    var copy = document.getElementById("share-copy-btn");
    if (copy) copy.addEventListener("click", copyShareLink);
  }

  /* Settings and global actions ----------------------------------------- */
  function setupSettings() {
    if (page !== "settings") return;
    var badge = document.getElementById("cloudflared-badge");
    var container = document.getElementById("cloudflared-status");
    api("/api/cloudflared/status").then(function (data) {
      var status = data.status || {};
      if (badge) {
        badge.className = "badge " + (status.available ? "badge-ok" : "badge-warning");
        badge.textContent = status.available ? msg("available") : msg("unavailable");
      }
      if (container) {
        clear(container);
        var location = status.location === "bundled"
          ? msg("cloudflaredBundled")
          : (status.location || msg("notAvailable"));
        var grid = factsGrid([
          [msg("commonStatus", "Status"), status.available ? msg("available") : msg("unavailable")],
          [msg("labelVersion", "Version"), status.version || msg("notAvailable")],
          [msg("labelLocation", "Location"), location]
        ]);
        container.appendChild(grid);
      }
    }).catch(function () {
      if (badge) {
        badge.className = "badge badge-warning";
        badge.textContent = msg("unavailable");
      }
      if (container) {
        clear(container);
        container.appendChild(el("p", "muted", msg("errorGeneric")));
      }
    });
    document.querySelectorAll("[data-shutdown-app]").forEach(function (button) {
      button.addEventListener("click", async function () {
        if (!window.confirm(msg("confirmShutdown"))) return;
        button.disabled = true;
        try {
          await api("/api/shutdown", { method: "POST", body: {} });
          toast(msg("shutdown"), "info");
          document.querySelectorAll(".content").forEach(function (content) {
            clear(content);
            var card = el("div", "card");
            var bodyNode = el("div", "card-body");
            bodyNode.appendChild(el("h2", "", msg("shuttingDown")));
            card.appendChild(bodyNode);
            content.appendChild(card);
          });
        } catch (error) {
          button.disabled = false;
          toast(msg("errorGeneric"), "error");
        }
      });
    });
  }

  function setupPwa() {
    if (!("serviceWorker" in navigator)) return;
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {
        /* The app still works without the service worker. */
      });
    });
  }

  function setupGlobalActions() {
    document.addEventListener("click", function (event) {
      var generateButton = event.target.closest("[data-generate-report]");
      if (generateButton) {
        event.preventDefault();
        generateReport({ silent: page === "technician" }).catch(function () {});
        return;
      }
      var exportButton = event.target.closest("[data-export-json]");
      if (exportButton) {
        event.preventDefault();
        window.location.href = "/api/diagnostics/export?refresh=0";
      }
    });
  }

  function setupKeyboard() {
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var shareModal = document.getElementById("share-modal");
      if (shareModal && !shareModal.hidden) closeShareModal();
      var logs = document.getElementById("logs-modal");
      if (logs && !logs.hidden) {
        logs.hidden = true;
        body.classList.remove("modal-open");
      }
      body.classList.remove("sidebar-open");
    });
  }

  function init() {
    setupTheme();
    setupLanguage();
    setupSidebar();
    setupKeyboard();
    setupShareModal();
    setupPwa();
    setupGlobalActions();
    setupUserMode();
    setupTechnician();
    setupSettings();
    refreshHealth();
    loadDashboardSummary();
    window.setInterval(refreshHealth, 30000);
    if (page === "technician") loadReports();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
