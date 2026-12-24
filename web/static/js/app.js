/* Shared shell helpers for the static dashboard.
 * Reads window.APP_CONFIG (injected by base.html) and exposes window.AppShell
 * for page controllers such as nightly.js.
 */
(function () {
  "use strict";

  var config = window.APP_CONFIG || {};
  var rawBasePath = typeof config.base_path === "string" ? config.base_path : "";
  var basePath = rawBasePath.replace(/\/+$/, "");

  /**
   * Prefix a site-relative path with the configured deployment base path.
   * appUrl("") -> "/" or "/<base>/"; appUrl("/api/x.json") -> "<base>/api/x.json".
   */
  function appUrl(path) {
    var value = typeof path === "string" ? path : "";
    if (value === "") {
      return basePath + "/";
    }
    return basePath + (value.charAt(0) === "/" ? value : "/" + value);
  }

  /**
   * Format an ISO timestamp as "Updated X ago" text.
   * Missing or unparseable values stay as an em dash, never 0 or "now".
   */
  function formatUpdatedAgo(value, now) {
    if (typeof value !== "string" || value.trim() === "") {
      return "\u2014";
    }
    var then = new Date(value);
    if (isNaN(then.getTime())) {
      return "\u2014";
    }
    var current = now instanceof Date ? now : new Date();
    var seconds = Math.max(
      0,
      Math.floor((current.getTime() - then.getTime()) / 1000)
    );
    if (seconds < 60) {
      return "just now";
    }
    var minutes = Math.floor(seconds / 60);
    if (minutes < 60) {
      return minutes + " min ago";
    }
    var hours = Math.floor(minutes / 60);
    if (hours < 24) {
      return hours + (hours === 1 ? " hour ago" : " hours ago");
    }
    var days = Math.floor(hours / 24);
    return days + (days === 1 ? " day ago" : " days ago");
  }

  /**
   * Update every [data-updated-at] label from an ISO timestamp.
   * Returns the rendered label ("\u2014" for missing/invalid input).
   */
  function setUpdatedAt(value, now) {
    var label = formatUpdatedAgo(value, now);
    var nodes = document.querySelectorAll("[data-updated-at]");
    for (var i = 0; i < nodes.length; i += 1) {
      nodes[i].textContent = label;
      if (label === "\u2014") {
        nodes[i].removeAttribute("datetime");
      } else {
        nodes[i].setAttribute("datetime", value);
      }
    }
    return label;
  }

  /** Recompute relative labels in place (called once a minute). */
  function refreshUpdatedLabels() {
    var nodes = document.querySelectorAll("[data-updated-at][datetime]");
    for (var i = 0; i < nodes.length; i += 1) {
      var value = nodes[i].getAttribute("datetime");
      nodes[i].textContent = formatUpdatedAgo(value);
    }
  }

  if (typeof window.setInterval === "function") {
    window.setInterval(refreshUpdatedLabels, 60000);
  }

  window.AppShell = {
    appUrl: appUrl,
    basePath: basePath,
    config: config,
    formatUpdatedAgo: formatUpdatedAgo,
    refreshUpdatedLabels: refreshUpdatedLabels,
    setUpdatedAt: setUpdatedAt,
  };
})();
