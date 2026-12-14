/* Create and edit dialog for a single worldbook entry. The form is generated
   from WB_FORMS so each AstrBot template shows its own fields, labels and
   hints instead of one generic set of inputs. */
(function () {
  "use strict";

  var D = WB_DOM;
  var el = D.el;

  function t(key, vars) {
    return WB_I18N.t(key, vars);
  }

  function pick(text) {
    if (!text) return "";
    var lang = WB_I18N.getLocale();
    return text[lang] || text.zh || "";
  }

  var current = { entry: null, originalName: "", template: "default", values: {} };

  function templateLabel(name) {
    var key = "template." + name;
    var text = t(key);
    return text === key ? name : text;
  }

  function holidayLabel(value) {
    var key = "holiday." + value;
    var text = t(key);
    return text === key ? value : text;
  }

  function cloneValue(value) {
    return Array.isArray(value) ? value.slice() : value;
  }

  function setValue(key, value) {
    current.values[key] = cloneValue(value);
  }

  function fillTemplateSelect() {
    var select = D.$("#e-template");
    D.clear(select);
    WB_FORMS.order.forEach(function (name) {
      select.appendChild(el("option", { attrs: { value: name }, text: templateLabel(name) }));
    });
  }

  function renderTemplateHint() {
    var hint = D.$("#e-template-hint");
    var text = pick(WB_FORMS.templateHint(current.template));
    hint.textContent = text;
    hint.classList.toggle("hidden", !text);
  }

  function numberInput(id, value, meta, onChange) {
    var input = el("input", {
      attrs: {
        id: id,
        type: "number",
        step: meta.slider ? meta.slider.step : (meta.type === "float" ? "0.01" : "1"),
        min: meta.slider ? meta.slider.min : 0,
        max: meta.slider ? meta.slider.max : (meta.type === "float" ? 1 : 999)
      }
    });
    input.value = value === null || value === undefined ? "" : String(value);
    input.addEventListener("input", function () { onChange(input.value); });
    return input;
  }

  function sliderField(field, value) {
    var slider = field.slider;
    var unit = field.unit ? pick(field.unit) : "";
    var range = el("input", {
      className: "slider-range",
      attrs: {
        id: "e-f-" + field.key + "-range",
        type: "range",
        min: slider.min,
        max: slider.max,
        step: slider.step
      }
    });
    range.value = String(value);
    var sync = function (raw, writeNumberBox) {
      var number = Number(raw);
      if (isNaN(number)) number = slider.min;
      if (number < slider.min) number = slider.min;
      if (number > slider.max) number = slider.max;
      setValue(field.key, number);
      range.value = String(number);
      if (writeNumberBox) numberBox.value = String(number);
    };
    // 输入中保留 0. 等小数中间态，结束编辑后再回写格式化值。
    var numberBox = numberInput("e-f-" + field.key, value, field, function (raw) { sync(raw, false); });
    numberBox.addEventListener("blur", function () { sync(numberBox.value, true); });
    range.addEventListener("input", function () { sync(range.value, true); });
    var row = el("div", { className: "slider-row" }, [range, numberBox]);
    if (unit) row.appendChild(el("span", { className: "slider-unit", text: unit }));
    return row;
  }

  function listField(field, value) {
    var values = Array.isArray(value) ? value.slice() : [];
    var chips = el("div", { className: "chips" });
    var addInput = el("input", {
      attrs: {
        type: "text",
        id: "e-f-" + field.key + "-add",
        placeholder: t("editor.addPlaceholder")
      }
    });
    var redraw = function () {
      D.clear(chips);
      chips.classList.toggle("hidden", !values.length);
      values.forEach(function (item, index) {
        var remove = el("button", {
          className: "chip-x",
          attrs: { type: "button", "aria-label": t("common.delete") },
          text: "×",
          on: {
            click: function () {
              values.splice(index, 1);
              setValue(field.key, values);
              redraw();
            }
          }
        });
        chips.appendChild(el("span", { className: "chip" }, [el("span", { text: item }), remove]));
      });
    };
    var add = function () {
      var text = addInput.value.trim();
      if (!text) return;
      if (values.indexOf(text) === -1) values.push(text);
      addInput.value = "";
      setValue(field.key, values);
      redraw();
      addInput.focus();
    };
    addInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        add();
      }
    });
    var addRow = el("div", { className: "list-add" }, [
      addInput,
      el("button", {
        className: "btn ghost sm",
        attrs: { type: "button" },
        text: t("editor.addMore"),
        on: { click: add }
      })
    ]);
    redraw();
    return el("div", { className: "list-field" }, [chips, addRow]);
  }

  function buildField(field) {
    var value = current.values[field.key];
    var labelText = pick(field.label);
    var hintText = pick(field.hint);
    var inputId = "e-f-" + field.key;

    if (field.type === "switch") {
      var box = el("input", { attrs: { id: inputId, type: "checkbox" } });
      box.checked = !!value;
      box.addEventListener("change", function () { setValue(field.key, box.checked); });
      return el("div", { className: "field switch-field" }, [
        el("div", { className: "field-label" }, [
          el("label", { attrs: { for: inputId }, text: labelText }),
          hintText ? el("p", { className: "hint", text: hintText }) : null
        ]),
        el("div", { className: "field-control" }, [
          el("label", { className: "switch" }, [box, el("span")])
        ])
      ]);
    }

    var control = null;
    if (field.type === "textarea") {
      var area = el("textarea", { attrs: { id: inputId, rows: field.key === "content" ? 4 : 3 } });
      area.value = value === null || value === undefined ? "" : String(value);
      area.addEventListener("input", function () { setValue(field.key, area.value); });
      control = area;
    } else if (field.type === "list") {
      control = listField(field, value);
    } else if (field.type === "select") {
      var select = el("select", { attrs: { id: inputId } });
      (field.options || []).forEach(function (option) {
        select.appendChild(el("option", { attrs: { value: option }, text: holidayLabel(option) }));
      });
      select.value = String(value || (field.options || [])[0] || "");
      select.addEventListener("change", function () { setValue(field.key, select.value); });
      control = select;
    } else if (field.slider) {
      control = sliderField(field, value);
    } else {
      var input = el("input", {
        attrs: {
          id: inputId,
          type: "text",
          placeholder: field.placeholder || "",
          maxlength: field.key === "name" ? 60 : null,
          spellcheck: "false"
        }
      });
      input.value = value === null || value === undefined ? "" : String(value);
      input.addEventListener("input", function () { setValue(field.key, input.value); });
      control = input;
    }

    return el("div", { className: "field" }, [
      el("div", { className: "field-label" }, [
        el("label", {
          attrs: { for: field.type === "list" ? inputId + "-add" : inputId },
          text: labelText
        }),
        hintText ? el("p", { className: "hint", text: hintText }) : null
      ]),
      el("div", { className: "field-control" }, [control])
    ]);
  }

  function renderFields() {
    var host = D.$("#editor-fields");
    D.clear(host);
    WB_FORMS.fieldList(current.template).forEach(function (field) {
      host.appendChild(buildField(field));
    });
  }

  function renderTitle() {
    D.$("#editor-title").textContent = current.entry
      ? t("editor.editTitle", { name: current.originalName })
      : templateLabel(current.template);
  }

  function renderAll() {
    D.$("#e-template").value = current.template;
    renderTitle();
    renderTemplateHint();
    renderFields();
  }

  function showError(message) {
    var box = D.$("#e-error");
    if (!box) return;
    box.textContent = message || "";
    box.classList.toggle("show", !!message);
  }

  function renderRuntime(entry) {
    var box = D.$("#e-runtime");
    if (!box) return;
    if (!entry) {
      box.textContent = "";
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    var extraParts = [];
    if (entry.active) {
      extraParts.push(t("sessions.leftTime", { v: D.formatSeconds(entry.remaining_time) }));
      extraParts.push(t("sessions.leftTimes", { v: entry.remaining_times === null ? "∞" : entry.remaining_times }));
    }
    var extra = extraParts.length ? " · " + extraParts.join(" · ") : "";
    box.textContent = t("editor.runtime", {
      state: entry.active ? t("editor.runtimeActive") : t("editor.runtimeInactive"),
      count: entry.inject_count || 0,
      extra: extra
    });
  }

  function open(entry) {
    fillTemplateSelect();
    showError("");

    current.entry = entry || null;
    current.originalName = entry ? entry.name : "";
    current.template = entry && WB_FORMS.order.indexOf(entry.template) >= 0 ? entry.template : "default";

    var defaults = WB_FORMS.defaults(current.template);
    var values = {};
    Object.keys(defaults).forEach(function (key) {
      var fromEntry = entry ? entry[key] : undefined;
      values[key] = fromEntry === undefined || fromEntry === null ? cloneValue(defaults[key]) : cloneValue(fromEntry);
    });
    current.values = values;

    renderAll();
    D.$("#e-delete").classList.toggle("hidden", !entry);
    renderRuntime(entry);

    var mask = D.$("#editor-mask");
    mask.classList.remove("hidden");
    var nameInput = D.$("#e-f-name");
    if (nameInput) nameInput.focus();
  }

  function close() {
    D.$("#editor-mask").classList.add("hidden");
    current.entry = null;
    current.originalName = "";
  }

  // Switching the template rebuilds the visible fields with that template's
  // defaults. Text the user already typed (name, enabled, content) and an
  // existing scope are kept so changing the template never loses content.
  function changeTemplate() {
    var next = D.$("#e-template").value;
    if (next === current.template) return;
    var old = current.values;
    var values = WB_FORMS.defaults(next);
    if (old.name !== undefined) values.name = old.name;
    if (old.enabled !== undefined) values.enabled = old.enabled;
    if (old.content !== undefined) values.content = old.content;
    if (Array.isArray(old.scope) && old.scope.length) values.scope = old.scope.slice();
    current.template = next;
    current.values = values;
    renderAll();
  }

  function toNumber(value, fallback, min, max) {
    var number = Number(value);
    if (isNaN(number)) number = fallback;
    if (min !== undefined && number < min) number = min;
    if (max !== undefined && number > max) number = max;
    return number;
  }

  function collect() {
    var defaults = WB_FORMS.defaults(current.template);
    var payload = {};
    Object.keys(defaults).forEach(function (key) {
      var value = current.values[key];
      if (value === undefined || value === null) value = defaults[key];
      payload[key] = cloneValue(value);
    });

    payload.template = current.template;
    payload.name = String(payload.name || "").trim();
    payload.content = String(payload.content || "");
    payload.enabled = !!payload.enabled;
    if (current.template === "resident") delete payload.priority;
    else payload.priority = toNumber(payload.priority, defaults.priority, 0, 999);
    payload.duration = Math.max(0, Math.round(toNumber(payload.duration, defaults.duration, 0)));
    payload.times = Math.max(0, Math.round(toNumber(payload.times, defaults.times, 0)));
    payload.probability = toNumber(payload.probability, defaults.probability, 0, 1);
    payload.cron = String(payload.cron || "").trim();
    payload.holiday_filter = String(payload.holiday_filter || "ignore");
    payload.scope = (Array.isArray(payload.scope) ? payload.scope : []).map(function (item) {
      return String(item).trim();
    }).filter(function (item) { return !!item; });
    payload.keywords = (Array.isArray(payload.keywords) ? payload.keywords : []).map(function (item) {
      return String(item).trim();
    }).filter(function (item) { return !!item; });
    return payload;
  }

  async function save() {
    showError("");
    var payload = collect();

    if (!payload.name) {
      showError(t("editor.validateName"));
      return;
    }
    if (!payload.content.trim()) {
      showError(t("editor.validateContent"));
      return;
    }
    if ((current.template === "group" || current.template === "user") && !payload.scope.length) {
      showError(t("editor.validateScope"));
      return;
    }

    var button = D.$("#e-save");
    D.setBusy(button, true, t("common.loading"));
    try {
      if (current.entry) {
        await WB_API.put("/entries/" + encodeURIComponent(current.originalName), payload);
      } else {
        await WB_API.post("/entries", payload);
      }
      D.toast(t("editor.saved", { name: payload.name }), "success");
      close();
      await WB_ENTRIES.load();
      if (window.WB_APP) window.WB_APP.refreshStatus();
      if (window.WB_SESSIONS) window.WB_SESSIONS.invalidate();
    } catch (err) {
      if (WB_API.isAuthError(err)) {
        showError(t("error.sessionExpired"));
      } else {
        showError(WB_API.errorMessage(err));
      }
    } finally {
      D.setBusy(button, false);
    }
  }

  async function remove() {
    if (!current.entry) return;
    var entry = current.entry;
    var ok = await D.confirm(
      t("entries.deleteTitle"),
      t("entries.deleteBody", { name: entry.name })
    );
    if (!ok) return;

    try {
      await WB_API.del("/entries/" + encodeURIComponent(entry.name));
      D.toast(t("entries.deleted", { name: entry.name }), "success");
      close();
      await WB_ENTRIES.load();
      if (window.WB_APP) window.WB_APP.refreshStatus();
      if (window.WB_SESSIONS) window.WB_SESSIONS.invalidate();
    } catch (err) {
      showError(WB_API.errorMessage(err));
    }
  }

  function init() {
    D.$("#entry-form").addEventListener("submit", function (event) {
      event.preventDefault();
      save();
    });
    D.$("#e-cancel").addEventListener("click", close);
    D.$("#e-delete").addEventListener("click", remove);
    D.$("#e-template").addEventListener("change", changeTemplate);

    var mask = D.$("#editor-mask");
    mask.addEventListener("mousedown", function (event) {
      if (event.target === mask) close();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      // 确认框打开时 Esc 只关确认层，不连带关闭编辑器。
      var confirmMask = D.$("#confirm-mask");
      if (confirmMask && !confirmMask.classList.contains("hidden")) return;
      if (!D.$("#editor-mask").classList.contains("hidden")) {
        close();
      }
    });
  }

  window.WB_EDITOR = { init: init, open: open, close: close };
}());
