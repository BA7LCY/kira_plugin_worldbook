/* About tab: runtime facts, template defaults and supported variables. */
(function () {
  "use strict";

  var D = WB_DOM;
  var el = D.el;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  function defRow(label, value) {
    return [el("dt", { text: label }), el("dd", { text: value })];
  }

  function codeRow(label, value) {
    return [el("dt", { text: label }), el("dd", null, [el("code", { text: value })])];
  }

  function renderStatus() {
    var host = D.clear(D.$("#about-body"));
    var status = window.WB_STATE ? window.WB_STATE.status : null;
    if (!status) {
      host.appendChild(D.stateBlock(t("common.loading")));
      return;
    }

    var config = status.config || {};
    var limit = config.max_inject_count || 0;

    var rows = [];
    rows = rows.concat(defRow(t("about.version"), status.version || "?"));
    rows = rows.concat(codeRow(t("about.dataDir"), status.data_dir || "?"));
    rows = rows.concat(defRow(
      t("about.cron"),
      status.croniter_available ? t("about.cronOk") : t("about.cronMissing")
    ));
    rows = rows.concat(defRow(t("about.maxInject"), limit > 0 ? String(limit) : "∞"));
    rows = rows.concat(defRow(
      t("about.allowSame"),
      config.allow_same_priority ? t("about.allowSameOn") : t("about.allowSameOff")
    ));
    rows = rows.concat(defRow(
      t("about.llmWrite"),
      config.allow_llm_write ? t("about.on") : t("about.off")
    ));

    host.appendChild(el("dl", { className: "about-grid" }, rows));

    host.appendChild(el("p", { className: "about-section", text: t("about.notes") }));
    var notes = el("ul");
    ["about.noteInject", "about.noteAdmin", "about.noteSubagent", "about.noteSource"].forEach(function (key) {
      notes.appendChild(el("li", { className: "hint", text: t(key) }));
    });
    host.appendChild(notes);
  }

  function describeKeywords(keywords) {
    var list = keywords || [];
    if (!list.length) return t("common.none");
    var joined = list.join(", ");
    if (joined.length > 40) joined = joined.slice(0, 40) + "…";
    return joined;
  }

  function templateLabel(name) {
    var key = "template." + name;
    var label = t(key);
    return label === key ? name : label;
  }

  function renderTemplates() {
    var host = D.clear(D.$("#about-templates"));
    var status = window.WB_STATE ? window.WB_STATE.status : null;
    var defaults = status && status.template_defaults ? status.template_defaults : null;
    if (!defaults) {
      host.appendChild(D.stateBlock(t("common.loading")));
      return;
    }

    var tbody = el("tbody");
    Object.keys(defaults).forEach(function (name) {
      var item = defaults[name] || {};
      var windowText = D.formatSeconds(item.duration) + " / " + (item.times > 0 ? item.times : "∞");

      tbody.appendChild(el("tr", null, [
        el("td", { attrs: { "data-label": t("about.templateCol") } }, [
          el("span", { className: "badge gray", text: templateLabel(name) })
        ]),
        el("td", { className: "mono", attrs: { "data-label": t("about.priority") }, text: name === "resident" ? t("common.notApplicable") : String(item.priority) }),
        el("td", { className: "mono", attrs: { "data-label": t("about.keywords") }, text: describeKeywords(item.keywords) }),
        el("td", { className: "mono", attrs: { "data-label": t("about.window") }, text: windowText }),
        el("td", { className: "mono", attrs: { "data-label": t("field.cron") }, text: item.cron ? item.cron : t("common.none") }),
        el("td", { className: "mono", attrs: { "data-label": t("field.probability") }, text: String(item.probability) })
      ]));
    });

    host.appendChild(el("div", { className: "table-wrap" }, [
      el("table", { className: "entries" }, [
        el("thead", null, [
          el("tr", null, [
            el("th", { text: t("about.templateCol") }),
            el("th", { text: t("about.priority") }),
            el("th", { text: t("about.keywords") }),
            el("th", { text: t("about.window") }),
            el("th", { text: t("field.cron") }),
            el("th", { text: t("field.probability") })
          ])
        ]),
        tbody
      ])
    ]));
  }

  function renderVariables() {
    var host = D.clear(D.$("#about-variables"));
    var rows = [
      ["{user_id}", t("about.varUserId")],
      ["{user_name}", t("about.varUserName")],
      ["{user}", t("about.varUser")],
      ["{group_id}", t("about.varGroupId")],
      ["{time}", t("about.varTime")],
      ["{entry_name}", t("about.varEntryName")]
    ];

    var tbody = el("tbody");
    rows.forEach(function (row) {
      tbody.appendChild(el("tr", null, [
        el("td", { className: "mono", text: row[0] }),
        el("td", { text: row[1] })
      ]));
    });

    host.appendChild(el("div", { className: "table-wrap" }, [
      el("table", { className: "entries" }, [
        el("thead", null, [
          el("tr", null, [
            el("th", { text: t("about.variableCol") }),
            el("th", { text: t("about.variableDesc") })
          ])
        ]),
        tbody
      ])
    ]));
  }

  function init() {
    renderVariables();
  }

  window.WB_ABOUT = {
    init: init,
    render: function () {
      renderStatus();
      renderTemplates();
    }
  };
}());
