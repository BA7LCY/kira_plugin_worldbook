/* Settings tab: the three plugin options, saved without a plugin restart. */
(function () {
  "use strict";

  var D = WB_DOM;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  var state = { loaded: false, busy: false };

  function fill(config) {
    var cfg = config || {};
    var limit = cfg.max_inject_count;
    D.$("#s-max").value = limit === undefined || limit === null ? "0" : String(limit);
    D.$("#s-same").checked = cfg.allow_same_priority !== false;
    D.$("#s-llm").checked = !!cfg.allow_llm_write;
  }

  function collect() {
    var limit = parseInt(D.$("#s-max").value, 10);
    if (isNaN(limit) || limit < 0) limit = 0;
    return {
      max_inject_count: limit,
      allow_same_priority: D.$("#s-same").checked,
      allow_llm_write: D.$("#s-llm").checked
    };
  }

  function reportError(err) {
    if (WB_API.isAuthError(err)) {
      D.toast(t("error.sessionExpired"), "error");
      return;
    }
    D.toast(t("settings.saveFailed", { message: WB_API.errorMessage(err) }), "error");
  }

  async function load() {
    try {
      var data = await WB_API.get("/settings");
      fill(data ? data.config : null);
      state.loaded = true;
    } catch (err) {
      reportError(err);
    }
  }

  async function ensureLoaded() {
    if (!state.loaded) await load();
  }

  async function save() {
    if (state.busy) return;
    state.busy = true;
    var button = D.$("#s-save");
    D.setBusy(button, true);
    try {
      var data = await WB_API.post("/settings", collect());
      fill(data ? data.config : null);
      state.loaded = true;
      D.toast(t("settings.saved"), "success");
      if (window.WB_APP && WB_APP.refreshStatus) await WB_APP.refreshStatus();
    } catch (err) {
      reportError(err);
    } finally {
      state.busy = false;
      D.setBusy(button, false);
    }
  }

  function init() {
    D.$("#s-save").addEventListener("click", save);
    D.$("#settings-form").addEventListener("submit", function (event) {
      event.preventDefault();
      save();
    });
  }

  window.WB_SETTINGS = { init: init, ensureLoaded: ensureLoaded };
}());