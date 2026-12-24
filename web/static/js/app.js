/* Shared shell helpers for the static dashboard.
 * Reads window.APP_CONFIG (injected by base.html) and exposes window.AppShell
 * for page controllers such as nightly.js.
 *
 * The shell mirrors the AMD SGLang CI dashboard: a Bootstrap navbar, a
 * static-snapshot banner, a right-aligned "Last Updated" stamp with a fixed
 * Asia/Shanghai timezone badge, and GitHub links filled from the snapshot
 * (never hard-coded external URLs in the HTML).
 */
(function () {
  "use strict";

  var config = window.APP_CONFIG || {};
  var rawBasePath = typeof config.base_path === "string" ? config.base_path : "";
  var basePath = rawBasePath.replace(/\/+$/, "");
  var DISPLAY_TIMEZONE = "Asia/Shanghai";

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
   * Format an ISO timestamp as "YYYY-MM-DD HH:MM:SS" in Asia/Shanghai.
   * Returns an em dash for missing or unparseable input.
   */
  function formatUpdatedAt(value, timeZone) {
    if (typeof value !== "string" || value.trim() === "") {
      return "\u2014";
    }
    var date = new Date(value);
    if (isNaN(date.getTime())) {
      return "\u2014";
    }
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: timeZone || DISPLAY_TIMEZONE,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hourCycle: "h23",
      }).formatToParts(date);
      var lookup = function (type) {
        var part = parts.find(function (item) {
          return item.type === type;
        });
        return part ? part.value : "";
      };
      var year = lookup("year");
      var month = lookup("month");
      var day = lookup("day");
      var hour = lookup("hour");
      var minute = lookup("minute");
      var second = lookup("second");
      if (!year || !month || !day || !hour || !minute || !second) {
        return "\u2014";
      }
      return year + "-" + month + "-" + day + " " + hour + ":" + minute + ":" + second;
    } catch (error) {
      return "\u2014";
    }
  }

  /**
   * Update every [data-updated-at] label from an ISO timestamp.
   * The visible text is the absolute Asia/Shanghai time (AMD style); the
   * title carries the relative "Updated X ago" reading. Returns the label
   * ("\u2014" for missing/invalid input).
   */
  function setUpdatedAt(value, now) {
    var label = formatUpdatedAt(value);
    var relative = formatUpdatedAgo(value, now);
    var nodes = document.querySelectorAll("[data-updated-at]");
    for (var i = 0; i < nodes.length; i += 1) {
      nodes[i].textContent = label;
      if (label === "\u2014") {
        nodes[i].removeAttribute("datetime");
        nodes[i].removeAttribute("title");
      } else {
        nodes[i].setAttribute("datetime", value);
        nodes[i].setAttribute(
          "title",
          "Updated " + relative + " (" + DISPLAY_TIMEZONE + ")"
        );
      }
    }
    return label;
  }

  /** Recompute relative tooltips in place (called once a minute). */
  function refreshUpdatedLabels() {
    var nodes = document.querySelectorAll("[data-updated-at][datetime]");
    for (var i = 0; i < nodes.length; i += 1) {
      var value = nodes[i].getAttribute("datetime");
      nodes[i].title =
        "Updated " + formatUpdatedAgo(value) + " (" + DISPLAY_TIMEZONE + ")";
    }
  }

  /**
   * Fill [data-github-key] links from a map of key -> absolute http(s) URL.
   * A key with no safe URL is hidden. Snapshot-specific dropdown items carry
   * the `hidden` attribute in the static HTML so a failed snapshot never
   * leaves a dead link behind.
   */
  function setGithubLinks(links) {
    var safe = links && typeof links === "object" ? links : {};
    var nodes = document.querySelectorAll("[data-github-key]");
    for (var i = 0; i < nodes.length; i += 1) {
      var node = nodes[i];
      var key = node.getAttribute("data-github-key");
      var url = typeof safe[key] === "string" ? safe[key].trim() : "";
      if (/^https?:\/\//i.test(url)) {
        node.href = url;
        node.hidden = false;
        node.removeAttribute("aria-disabled");
        node.removeAttribute("tabindex");
      } else {
        node.removeAttribute("href");
        node.hidden = true;
        node.setAttribute("aria-disabled", "true");
        node.setAttribute("tabindex", "-1");
      }
    }
  }

  if (typeof window.setInterval === "function") {
    window.setInterval(refreshUpdatedLabels, 60000);
  }

  // Generic links that do not depend on a snapshot: the GitHub status page and
  // the upstream SGLang repository. Snapshot-specific links are filled by the
  // page controller after its JSON loads.
  setGithubLinks({
    status: "https://www.githubstatus.com/",
    repo: "https://github.com/sgl-project/sglang",
  });

  window.AppShell = {
    appUrl: appUrl,
    basePath: basePath,
    config: config,
    displayTimezone: DISPLAY_TIMEZONE,
    formatUpdatedAgo: formatUpdatedAgo,
    formatUpdatedAt: formatUpdatedAt,
    refreshUpdatedLabels: refreshUpdatedLabels,
    setGithubLinks: setGithubLinks,
    setUpdatedAt: setUpdatedAt,
  };
})();
