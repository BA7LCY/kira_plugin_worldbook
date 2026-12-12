/* Thin fetch wrapper for the plugin API. The host page bridge does not expose PUT,
   so this module talks to /api/plugin/<id>/... directly with same-origin cookies. */
(function () {
  "use strict";

  var FALLBACK_PLUGIN_ID = "kira_plugin_worldbook";

  function pluginId() {
    try {
      var ctx = window.PluginPageContext && window.PluginPageContext.getContext
        ? window.PluginPageContext.getContext()
        : null;
      if (ctx && ctx.pluginId) return String(ctx.pluginId);
    } catch (err) {
      return FALLBACK_PLUGIN_ID;
    }
    return FALLBACK_PLUGIN_ID;
  }

  function url(path) {
    var clean = String(path || "");
    if (clean.charAt(0) === "/") clean = clean.slice(1);
    return "/api/plugin/" + encodeURIComponent(pluginId()) + "/" + clean;
  }

  function ApiError(message, status) {
    this.name = "ApiError";
    this.message = message;
    this.status = status;
  }
  ApiError.prototype = Object.create(Error.prototype);

  async function request(method, path, body) {
    var init = {
      method: method,
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    };
    if (body !== undefined && body !== null) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    var response;
    try {
      response = await fetch(url(path), init);
    } catch (err) {
      throw new ApiError("network", 0);
    }
    var text = "";
    try {
      text = await response.text();
    } catch (err) {
      text = "";
    }
    var payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (err) {
        payload = null;
      }
    }
    if (!response.ok) {
      var detail = "";
      if (payload && typeof payload.detail === "string") detail = payload.detail;
      else if (payload && payload.detail) detail = JSON.stringify(payload.detail);
      else if (text) detail = text.slice(0, 400);
      if (response.status === 401 || response.status === 403) {
        throw new ApiError("session_expired", response.status);
      }
      throw new ApiError(detail || ("HTTP " + response.status), response.status);
    }
    return payload;
  }

  window.WB_API = {
    get: function (path) { return request("GET", path); },
    post: function (path, body) { return request("POST", path, body === undefined ? {} : body); },
    put: function (path, body) { return request("PUT", path, body === undefined ? {} : body); },
    del: function (path) { return request("DELETE", path); },
    errorMessage: function (err) {
      if (!err) return "unknown error";
      if (err.message === "network") return "network error";
      if (err.message === "session_expired") return "session expired";
      return err.message || String(err);
    },
    isAuthError: function (err) {
      return !!err && (err.status === 401 || err.status === 403 || err.message === "session_expired");
    }
  };
}());
