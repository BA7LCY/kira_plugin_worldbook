/* Entry list: stats, filters, table, enable toggle, import and export. */
(function () {
  "use strict";

  var D = WB_DOM;
  var el = D.el;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  var state = {
    entries: [],
    status: null,
    query: "",
    template: "",
    enabled: "",
    selected: Object.create(null),
    loading: false,
    importReplace: false
  };

  var TEMPLATE_COLORS = {
    default: "gray",
    common: "gray",
    resident: "green",
    chance: "yellow",
    schedule: "purple",
    user: "blue",
    group: "blue"
  };

  function templateLabel(name) {
    var key = "template." + name;
    var text = t(key);
    return text === key ? name : text;
  }

  function templateDefaults(name) {
    var status = state.status;
    if (!status || !status.template_defaults) return null;
    return status.template_defaults[name] || null;
  }

  function badge(text, color) {
    return el("span", { className: "badge " + (color || "gray"), text: text });
  }

  function preview(entry) {
    var text = String(entry.content || "").replace(/\s+/g, " ").trim();
    if (text.length > 90) text = text.slice(0, 90) + "…";
    return text;
  }

  function triggersFor(entry) {
    var chips = [];
    var keywords = entry.keywords || [];
    if (keywords.length) {
      chips.push(el("span", {
        className: "chip kw",
        text: t("entries.keywordCount", { n: keywords.length }),
        attrs: { title: keywords.join("  ") }
      }));
    }

    var cron = String(entry.cron || "").trim();
    if (cron) {
      chips.push(el("span", { className: "chip cron", text: t("entries.cronChip", { expr: cron }) }));
    }

    var scope = entry.scope || [];
    if (scope.length) {
      chips.push(el("span", {
        className: "chip scope",
        text: t("entries.scopeChip", { n: scope.length }),
        attrs: { title: scope.join(", ") }
      }));
    }

    var probability = Number(entry.probability);
    if (!isNaN(probability) && probability < 1) {
      chips.push(el("span", { className: "chip prob", text: t("entries.probabilityChip", { v: probability }) }));
    }

    var duration = Number(entry.duration || 0);
    if (duration > 0) {
      chips.push(el("span", { className: "chip faint", text: t("entries.chipWindow", { v: D.formatSeconds(duration) }) }));
    }

    var times = Number(entry.times || 0);
    if (times > 0) {
      chips.push(el("span", { className: "chip faint", text: t("entries.chipTimes", { v: times }) }));
    }

    if (!chips.length) chips.push(el("span", { className: "chip faint", text: t("common.none") }));
    return el("div", { className: "triggers" }, chips);
  }

  function filtered() {
    var query = state.query.trim().toLowerCase();
    return state.entries.filter(function (entry) {
      if (state.template && entry.template !== state.template) return false;
      if (state.enabled === "on" && !entry.enabled) return false;
      if (state.enabled === "off" && entry.enabled) return false;
      if (!query) return true;
      var haystack = [
        entry.name || "",
        entry.content || "",
        (entry.keywords || []).join(" "),
        (entry.scope || []).join(" "),
        entry.cron || ""
      ].join(" ").toLowerCase();
      return haystack.indexOf(query) >= 0;
    });
  }

  function selectedNames() {
    return Object.keys(state.selected).filter(function (name) {
      return state.selected[name];
    });
  }

  function renderStats() {
    var host = D.clear(D.$("#stats"));
    var entries = state.entries;
    var enabledCount = entries.filter(function (e) { return e.enabled; }).length;
    var status = state.status || {};
    var limit = status.config ? status.config.max_inject_count : 0;
    var cards = [
      { label: t("entries.statTotal"), value: String(entries.length), note: "" },
      { label: t("entries.statEnabled"), value: String(enabledCount), note: "" },
      { label: t("entries.statSessions"), value: String(status.session_count || 0), note: "" },
      {
        label: t("entries.statLimit"),
        value: limit > 0 ? String(limit) : "∞",
        note: limit > 0 ? "" : t("entries.statLimitNote")
      }
    ];
    cards.forEach(function (card) {
      host.appendChild(el("div", { className: "stat" }, [
        el("div", { className: "label", text: card.label }),
        el("div", { className: "value", text: card.value }),
        card.note ? el("div", { className: "note", text: card.note }) : null
      ]));
    });
  }

  function buildRow(entry) {
    var checkbox = el("input", {
      attrs: { type: "checkbox", "aria-label": entry.name },
      on: {
        click: function (event) { event.stopPropagation(); },
        change: function (event) {
          state.selected[entry.name] = event.target.checked;
          renderTable();
        }
      }
    });
    checkbox.checked = !!state.selected[entry.name];

    var toggle = el("input", {
      attrs: { type: "checkbox" },
      on: {
        change: function (event) {
          toggleEntry(entry, event.target.checked);
        }
      }
    });
    toggle.checked = !!entry.enabled;

    var stateCell = el("div", { className: "card-row" }, [
      el("label", { className: "switch", on: { click: function (event) { event.stopPropagation(); } } }, [
        toggle,
        el("span")
      ]),
      entry.active ? badge(t("editor.runtimeActive"), "green") : null
    ]);

    var editButton = el("button", {
      attrs: { type: "button" },
      className: "btn ghost sm",
      text: t("entries.edit"),
      on: {
        click: function (event) {
          event.stopPropagation();
          WB_EDITOR.open(entry);
        }
      }
    });

    var deleteButton = el("button", {
      attrs: { type: "button" },
      className: "btn danger sm",
      text: t("common.delete"),
      on: {
        click: function (event) {
          event.stopPropagation();
          removeEntry(entry);
        }
      }
    });

    var row = el("tr", {
      className: "entry-row",
      attrs: { "data-id": entry.name },
      on: {
        click: function () {
          WB_EDITOR.open(entry);
        }
      }
    }, [
      el("td", { className: "pick" }, [checkbox]),
      el("td", null, [
        el("div", { className: "entry-name" }, [
          el("span", { className: "name", text: entry.name }),
          el("span", { className: "preview", text: preview(entry) })
        ])
      ]),
      el("td", null, [badge(templateLabel(entry.template), TEMPLATE_COLORS[entry.template] || "gray")]),
      el("td", { className: "col-priority mono", text: entry.priority_active === false ? t("common.notApplicable") : String(entry.priority) }),
      el("td", { className: "col-triggers" }, [triggersFor(entry)]),
      el("td", null, [stateCell]),
      el("td", null, [el("div", { className: "row-actions" }, [editButton, deleteButton])])
    ]);

    return row;
  }

  function renderTable() {
    var host = D.clear(D.$("#entries-body"));
    var rows = filtered();

    if (!state.entries.length) {
      host.appendChild(D.stateBlock(t("entries.empty")));
      return;
    }
    if (!rows.length) {
      host.appendChild(D.stateBlock(t("entries.emptyFiltered")));
      return;
    }

    var allChecked = rows.every(function (entry) { return state.selected[entry.name]; });
    var selectAll = el("input", {
      attrs: { type: "checkbox", "aria-label": t("entries.selectAll") },
      on: {
        change: function (event) {
          var checked = event.target.checked;
          rows.forEach(function (entry) { state.selected[entry.name] = checked; });
          renderTable();
        }
      }
    });
    selectAll.checked = allChecked;

    var thead = el("thead", null, [
      el("tr", null, [
        el("th", { className: "pick" }, [
          selectAll,
          el("span", { className: "pick-label", text: t("entries.selectAll") })
        ]),
        el("th", { text: t("entries.colName") }),
        el("th", { text: t("entries.colTemplate") }),
        el("th", { className: "col-priority", text: t("entries.colPriority") }),
        el("th", { className: "col-triggers", text: t("entries.colTriggers") }),
        el("th", { text: t("entries.colState") }),
        el("th", { text: t("entries.colActions") })
      ])
    ]);

    var tbody = el("tbody");
    rows.forEach(function (entry) { tbody.appendChild(buildRow(entry)); });

    host.appendChild(el("div", { className: "table-wrap" }, [
      el("table", { className: "entries" }, [thead, tbody])
    ]));

    var count = selectedNames().length;
    if (count) {
      host.appendChild(el("p", { className: "hint", text: t("entries.selected", { n: count }) }));
    }
  }

  function render() {
    renderStats();
    renderTable();
  }

  function reportError(err, key) {
    if (WB_API.isAuthError(err)) {
      D.toast(t("error.sessionExpired"), "error");
      return;
    }
    D.toast(t(key, { message: WB_API.errorMessage(err) }), "error");
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await WB_API.get("/entries");
      state.entries = (data && data.entries) || [];
      var names = Object.create(null);
      state.entries.forEach(function (entry) { names[entry.name] = true; });
      Object.keys(state.selected).forEach(function (name) {
        if (!names[name]) delete state.selected[name];
      });
      render();
    } catch (err) {
      reportError(err, "error.loadEntries");
      D.clear(D.$("#entries-body")).appendChild(D.stateBlock(t("error.loadEntries", { message: WB_API.errorMessage(err) }), "error"));
    } finally {
      state.loading = false;
    }
  }

  async function toggleEntry(entry, next) {
    try {
      await WB_API.put("/entries/" + encodeURIComponent(entry.name), { enabled: !!next });
      entry.enabled = !!next;
      D.toast(t(next ? "entries.toggledOn" : "entries.toggledOff", { name: entry.name }), "success");
      render();
    } catch (err) {
      reportError(err, "error.loadEntries");
      render();
    }
  }

  async function removeEntry(entry) {
    var ok = await D.confirm(
      t("entries.deleteTitle"),
      t("entries.deleteBody", { name: entry.name })
    );
    if (!ok) return;
    try {
      await WB_API.del("/entries/" + encodeURIComponent(entry.name));
      delete state.selected[entry.name];
      D.toast(t("entries.deleted", { name: entry.name }), "success");
      await load();
    } catch (err) {
      reportError(err, "error.loadEntries");
    }
  }

  async function exportEntries(format) {
    var names = selectedNames();
    var body = { format: format };
    var count = state.entries.length;
    if (names.length) {
      body.names = names;
      count = names.length;
    }
    try {
      var data = await WB_API.post("/entries/export", body);
      D.downloadText(data.filename, data.content, data.mime);
      D.toast(t("entries.exported", { n: count }), "success");
    } catch (err) {
      if (err && err.status === 400 && /no entries/i.test(String(err.message))) {
        D.toast(t("entries.exportEmpty"), "error");
        return;
      }
      reportError(err, "entries.exportFailed");
    }
  }

  function openImport() {
    D.$("#i-replace").checked = !!state.importReplace;
    D.$("#import-mask").classList.remove("hidden");
  }

  function closeImport() {
    D.$("#import-mask").classList.add("hidden");
  }

  async function importFile(file) {
    if (!file) return;
    var replace = !!state.importReplace;
    var text;
    try {
      text = await file.text();
    } catch (err) {
      D.toast(t("entries.importFailed", { message: String(err) }), "error");
      return;
    }
    try {
      var data = await WB_API.post("/entries/import", {
        filename: file.name,
        content: text,
        replace: replace
      });
      if (data && data.replaced) {
        D.toast(t("entries.importedReplace", {
          added: data.added_count || 0,
          removed: data.removed_count || 0
        }), "success");
      } else {
        D.toast(t("entries.imported", {
          added: (data && data.added_count) || 0,
          skipped: (data && data.skipped_count) || 0
        }), "success");
      }
      await load();
      if (window.WB_SESSIONS) window.WB_SESSIONS.invalidate();
    } catch (err) {
      reportError(err, "entries.importFailed");
    }
  }

  function fillTemplateSelect() {
    var select = D.$("#f-template");
    var current = select.value;
    D.clear(select);
    select.appendChild(el("option", { attrs: { value: "" }, text: t("entries.templateAll") }));
    var names = (state.status && state.status.templates) || Object.keys(TEMPLATE_COLORS);
    names.forEach(function (name) {
      select.appendChild(el("option", { attrs: { value: name }, text: templateLabel(name) }));
    });
    select.value = current;
  }

  function init() {
    var search = D.$("#f-q");
    search.setAttribute("placeholder", t("entries.searchPlaceholder"));
    search.addEventListener("input", function (event) {
      state.query = event.target.value || "";
      renderTable();
    });

    var templateSelect = D.$("#f-template");
    templateSelect.addEventListener("change", function (event) {
      state.template = event.target.value || "";
      renderTable();
    });

    var stateSelect = D.$("#f-state");
    stateSelect.appendChild(el("option", { attrs: { value: "" }, text: t("entries.stateAll") }));
    stateSelect.appendChild(el("option", { attrs: { value: "on" }, text: t("entries.stateEnabled") }));
    stateSelect.appendChild(el("option", { attrs: { value: "off" }, text: t("entries.stateDisabled") }));
    stateSelect.addEventListener("change", function (event) {
      state.enabled = event.target.value || "";
      renderTable();
    });

    D.$("#b-refresh").addEventListener("click", function () {
      if (window.WB_APP) window.WB_APP.refreshAll();
      else load();
    });

    D.$("#b-new").addEventListener("click", function () {
      WB_EDITOR.open(null);
    });

    D.$("#b-import").addEventListener("click", openImport);
    D.$("#i-cancel").addEventListener("click", closeImport);
    D.$("#i-pick").addEventListener("click", function () {
      state.importReplace = D.$("#i-replace").checked;
      // Keep the dialog (and the replace checkbox) visible while the native
      // picker is open; it closes once a file has been chosen.
      D.$("#import-file").click();
    });
    D.$("#import-mask").addEventListener("click", function (event) {
      if (event.target === D.$("#import-mask")) closeImport();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !D.$("#import-mask").classList.contains("hidden")) {
        closeImport();
      }
    });

    D.$("#import-file").addEventListener("change", function (event) {
      var file = event.target.files && event.target.files[0];
      event.target.value = "";
      if (!file) return;
      importFile(file).then(closeImport, closeImport);
    });

    D.$("#b-export-json").addEventListener("click", function () { exportEntries("json"); });
    D.$("#b-export-yaml").addEventListener("click", function () { exportEntries("yaml"); });
  }

  window.WB_ENTRIES = {
    init: init,
    load: load,
    render: render,
    setStatus: function (status) {
      state.status = status;
      fillTemplateSelect();
      renderStats();
    },
    getEntries: function () { return state.entries; },
    templateDefaults: templateDefaults
  };
}());
