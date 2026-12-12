/* Active sessions tab: which entries are attached to which session right now. */
(function () {
  "use strict";

  var D = WB_DOM;
  var el = D.el;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  var state = { sessions: [], loaded: false, loading: false };

  function reportError(err) {
    if (WB_API.isAuthError(err)) {
      D.toast(t("error.sessionExpired"), "error");
      return;
    }
    D.toast(t("error.loadSessions", { message: WB_API.errorMessage(err) }), "error");
  }

  function remainingText(entry) {
    var parts = [];
    if (entry.remaining_time !== null && entry.remaining_time !== undefined && entry.remaining_time > 0) {
      parts.push(t("sessions.leftTime", { v: D.formatSeconds(entry.remaining_time) }));
    }
    if (entry.remaining_times !== null && entry.remaining_times !== undefined) {
      parts.push(t("sessions.leftTimes", { v: entry.remaining_times }));
    }
    return parts.join(" · ");
  }

  function entryChip(sessionId, entry) {
    var remove = el("button", {
      attrs: { type: "button", title: t("sessions.clearOne"), "aria-label": t("sessions.clearOne") },
      text: "×",
      on: {
        click: function () {
          removeEntry(sessionId, entry.name);
        }
      }
    });

    return el("span", { className: "session-entry", attrs: { title: remainingText(entry) } }, [
      el("span", { text: entry.name }),
      el("span", { className: "left", text: remainingText(entry) }),
      remove
    ]);
  }

  function render() {
    var host = D.clear(D.$("#sessions-body"));

    if (!state.sessions.length) {
      host.appendChild(D.stateBlock(t("sessions.empty")));
      return;
    }

    var tbody = el("tbody");
    state.sessions.forEach(function (session) {
      var chips = (session.entries || []).map(function (entry) {
        return entryChip(session.session_id, entry);
      });
      if (!chips.length) chips.push(el("span", { className: "chip faint", text: t("common.none") }));

      var clearButton = el("button", {
        attrs: { type: "button" },
        className: "btn danger sm",
        text: t("sessions.clearOne"),
        on: {
          click: function () {
            clearSession(session.session_id);
          }
        }
      });

      tbody.appendChild(el("tr", { attrs: { "data-id": session.session_id } }, [
        el("td", { className: "mono", text: session.session_id }),
        el("td", null, [el("div", { className: "session-entries" }, chips)]),
        el("td", null, [el("div", { className: "row-actions" }, [clearButton])])
      ]));
    });

    var table = el("table", { className: "entries" }, [
      el("thead", null, [
        el("tr", null, [
          el("th", { text: t("sessions.colSession") }),
          el("th", { text: t("sessions.colEntries") }),
          el("th", { text: t("sessions.colActions") })
        ])
      ]),
      tbody
    ]);

    host.appendChild(el("div", { className: "table-wrap" }, [table]));
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await WB_API.get("/sessions");
      state.sessions = (data && data.sessions) || [];
      state.loaded = true;
      render();
    } catch (err) {
      reportError(err);
      D.clear(D.$("#sessions-body")).appendChild(
        D.stateBlock(t("error.loadSessions", { message: WB_API.errorMessage(err) }), "error")
      );
    } finally {
      state.loading = false;
    }
  }

  async function removeEntry(sessionId, name) {
    var ok = await D.confirm(
      t("sessions.removeEntryTitle"),
      t("sessions.removeEntryBody", { sid: sessionId, name: name })
    );
    if (!ok) return;
    try {
      await WB_API.post("/sessions/remove", { session_id: sessionId, names: [name] });
      D.toast(t("sessions.entryRemoved", { name: name }), "success");
      await load();
    } catch (err) {
      reportError(err);
    }
  }

  async function clearSession(sessionId) {
    var ok = await D.confirm(
      t("sessions.clearSessionTitle"),
      t("sessions.clearSessionBody", { sid: sessionId })
    );
    if (!ok) return;
    try {
      await WB_API.post("/sessions/clear", { session_id: sessionId });
      D.toast(t("sessions.cleared", { sid: sessionId }), "success");
      await load();
    } catch (err) {
      reportError(err);
    }
  }

  async function clearAll() {
    var ok = await D.confirm(t("sessions.clearAllTitle"), t("sessions.clearAllBody"));
    if (!ok) return;
    try {
      await WB_API.post("/sessions/clear", {});
      D.toast(t("sessions.clearedAll"), "success");
      await load();
    } catch (err) {
      reportError(err);
    }
  }

  function init() {
    D.$("#b-sessions-refresh").addEventListener("click", function () { load(); });
    D.$("#b-sessions-clear").addEventListener("click", clearAll);
  }

  window.WB_SESSIONS = {
    init: init,
    load: load,
    invalidate: function () {
      state.loaded = false;
    },
    ensureLoaded: function () {
      if (!state.loaded) load();
    }
  };
}());
