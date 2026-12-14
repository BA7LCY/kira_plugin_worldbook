/* Small DOM helpers shared by the Worldbook page scripts. */
(function () {
  "use strict";

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function el(tag, options, children) {
    var node = document.createElement(tag);
    var opts = options || {};
    if (opts.text !== undefined && opts.text !== null) node.textContent = String(opts.text);
    if (opts.html !== undefined) node.innerHTML = opts.html;
    if (opts.className) node.className = opts.className;
    if (opts.attrs) {
      Object.keys(opts.attrs).forEach(function (key) {
        var value = opts.attrs[key];
        if (value === false || value === null || value === undefined) return;
        node.setAttribute(key, value === true ? "" : String(value));
      });
    }
    if (opts.on) {
      Object.keys(opts.on).forEach(function (event) {
        node.addEventListener(event, opts.on[event]);
      });
    }
    if (children) {
      [].concat(children).forEach(function (child) {
        if (child === null || child === undefined) return;
        node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
      });
    }
    return node;
  }

  function clear(node) {
    if (!node) return node;
    while (node.firstChild) node.removeChild(node.firstChild);
    return node;
  }

  function toast(message, kind, timeout) {
    var host = $("#toasts");
    if (!host) return;
    var node = el("div", { className: "toast" + (kind ? " " + kind : ""), text: message });
    host.appendChild(node);
    window.setTimeout(function () {
      if (node.parentNode) node.parentNode.removeChild(node);
    }, timeout || (kind === "error" ? 6000 : 3200));
  }

  var confirmResolve = null;
  function confirmDialog(title, content) {
    var mask = $("#confirm-mask");
    if (!mask) return Promise.resolve(false);
    $("#confirm-title").textContent = title || "";
    $("#confirm-content").textContent = content || "";
    mask.classList.remove("hidden");
    return new Promise(function (resolve) {
      confirmResolve = resolve;
    });
  }

  function settleConfirm(value) {
    var mask = $("#confirm-mask");
    if (mask) mask.classList.add("hidden");
    var resolve = confirmResolve;
    confirmResolve = null;
    if (resolve) resolve(value);
  }

  function bindConfirm() {
    var ok = $("#confirm-ok");
    var cancel = $("#confirm-cancel");
    var mask = $("#confirm-mask");
    if (ok) ok.addEventListener("click", function () { settleConfirm(true); });
    if (cancel) cancel.addEventListener("click", function () { settleConfirm(false); });
    if (mask) {
      mask.addEventListener("click", function (event) {
        if (event.target === mask) settleConfirm(false);
      });
    }
    // Esc 只关闭确认层，避免误关下层编辑器。
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var current = $("#confirm-mask");
      if (current && !current.classList.contains("hidden")) {
        settleConfirm(false);
        event.stopPropagation();
      }
    }, true);
  }

  function formatSeconds(value) {
    if (value === null || value === undefined) return "∞";
    var total = Math.max(0, Math.round(Number(value)));
    if (total < 60) return total + "s";
    var minutes = Math.floor(total / 60);
    if (minutes < 60) return minutes + "m " + (total % 60) + "s";
    var hours = Math.floor(minutes / 60);
    return hours + "h " + (minutes % 60) + "m";
  }

  function downloadText(filename, text, mime) {
    var blob = new Blob([text], { type: mime || "text/plain;charset=utf-8" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    window.setTimeout(function () {
      URL.revokeObjectURL(link.href);
      if (link.parentNode) link.parentNode.removeChild(link);
    }, 0);
  }

  function setBusy(button, busy, label) {
    if (!button) return;
    if (busy) {
      button.dataset.originalText = button.textContent;
      button.disabled = true;
      button.textContent = label || "…";
    } else {
      button.disabled = false;
      if (button.dataset.originalText) {
        button.textContent = button.dataset.originalText;
        delete button.dataset.originalText;
      }
    }
  }

  function stateBlock(message, kind) {
    return el("div", {
      className: "state" + (kind ? " " + kind : ""),
      text: message
    });
  }

  window.WB_DOM = {
    $: $,
    el: el,
    clear: clear,
    toast: toast,
    confirm: confirmDialog,
    bindConfirm: bindConfirm,
    formatSeconds: formatSeconds,
    downloadText: downloadText,
    setBusy: setBusy,
    stateBlock: stateBlock
  };
}());
