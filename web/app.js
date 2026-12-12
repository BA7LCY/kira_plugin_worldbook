/* Page bootstrap: locale, tabs, data loading and theme fallback. */
(function () {
  "use strict";

  var D = WB_DOM;
  var el = D.el;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  window.WB_STATE = { status: null };

  var TABS = [
    { id: "entries", label: "tab.entries", panel: "#panel-entries" },
    { id: "sessions", label: "tab.sessions", panel: "#panel-sessions" },
    { id: "settings", label: "tab.settings", panel: "#panel-settings" },
    { id: "about", label: "tab.about", panel: "#panel-about" }
  ];

  var activeTab = "entries";

  function buildTabs() {
    var host = D.clear(D.$("#tabs"));
    TABS.forEach(function (tab) {
      var button = el("button", {
        attrs: {
          type: "button",
          role: "tab",
          id: "tab-" + tab.id,
          "aria-controls": tab.panel.slice(1),
          "aria-selected": tab.id === activeTab ? "true" : "false"
        },
        className: "tab",
        text: t(tab.label),
        on: {
          click: function () {
            activate(tab.id);
          }
        }
      });
      host.appendChild(button);
    });
  }

  function activate(id) {
    activeTab = id;
    TABS.forEach(function (tab) {
      var button = D.$("#tab-" + tab.id);
      var panel = D.$(tab.panel);
      var selected = tab.id === id;
      if (button) button.setAttribute("aria-selected", selected ? "true" : "false");
      if (panel) panel.hidden = !selected;
    });

    if (id === "sessions" && window.WB_SESSIONS) window.WB_SESSIONS.ensureLoaded();
    if (id === "settings" && window.WB_SETTINGS) window.WB_SETTINGS.ensureLoaded();
    if (id === "about" && window.WB_ABOUT) window.WB_ABOUT.render();
  }

  function applyThemeFallback() {
    var root = document.documentElement;
    if (root.hasAttribute("data-theme")) return;
    var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.setAttribute("data-theme", dark ? "dark" : "light");
  }

  async function loadStatus() {
    try {
      var status = await WB_API.get("/status");
      window.WB_STATE.status = status;
      WB_ENTRIES.setStatus(status);
      WB_ABOUT.render();
    } catch (err) {
      if (WB_API.isAuthError(err)) {
        D.toast(t("error.sessionExpired"), "error");
        return;
      }
      D.toast(t("error.loadStatus", { message: WB_API.errorMessage(err) }), "error");
    }
  }

  async function refreshAll() {
    await loadStatus();
    await WB_ENTRIES.load();
    if (window.WB_SESSIONS) window.WB_SESSIONS.invalidate();
    if (activeTab === "sessions" && window.WB_SESSIONS) await WB_SESSIONS.load();
  }

  function boot() {
    applyThemeFallback();
    WB_I18N.setLocale(WB_I18N.detect());

    D.bindConfirm();
    buildTabs();
    WB_ENTRIES.init();
    WB_EDITOR.init();
    WB_SESSIONS.init();
    WB_SETTINGS.init();
    WB_ABOUT.init();

    activate("entries");
    loadStatus();
    WB_ENTRIES.load();
  }

  window.WB_APP = { refreshAll: refreshAll, refreshStatus: loadStatus };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
}());
