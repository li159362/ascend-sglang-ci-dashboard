/* Shared shell helpers for the static dashboard.
 * Reads window.APP_CONFIG (injected by base.html) and exposes window.AppShell
 * for page controllers such as nightly.js.
 *
 * Mirrors the AMD SGLang CI dashboard's base.html shell:
 *  - a Bootstrap navbar, static-snapshot banner and footer;
 *  - a "Last Updated" stamp plus the timezone selector (Local / Beijing /
 *    Pacific / UTC, remembered in localStorage) and the shared time helpers
 *    pages use to format wall-clock times in the selected zone;
 *  - GitHub dropdown links (three NPU workflow Actions, repo, status) and the
 *    GitHub incident status dot/text read from GitHub's public Statuspage.
 * External links are filled here instead of being hard-coded in the static
 * HTML; snapshot-specific links are overridden by page controllers.
 */
(function () {
  "use strict";

  var config = window.APP_CONFIG || {};
  var rawBasePath = typeof config.base_path === "string" ? config.base_path : "";
  var basePath = rawBasePath.replace(/\/+$/, "");

  /* --- Timezone selection (mirrors AMD base.html) -------------------------- */

  var TIME_ZONE_KEY = "display_time_zone";
  var TIME_ZONES = {
    local: undefined,
    beijing: "Asia/Shanghai",
    pt: "America/Los_Angeles",
    utc: "UTC",
  };
  var zoneChoice = "local";
  try {
    var savedZone = window.localStorage
      ? window.localStorage.getItem(TIME_ZONE_KEY)
      : null;
    if (savedZone && Object.prototype.hasOwnProperty.call(TIME_ZONES, savedZone)) {
      zoneChoice = savedZone;
    }
  } catch (error) {
    /* private mode: keep the default */
  }

  var zoneHandlers = [];
  var lastStamp = null;

  /** The key stored in localStorage / the value of #timeZoneSelect. */
  function getDisplayTimeZone() {
    return zoneChoice;
  }

  /** The IANA zone to pass as `timeZone`, or undefined for the viewer's. */
  function displayTimeZoneId() {
    return TIME_ZONES[zoneChoice];
  }

  function localTimeZoneId() {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    } catch (error) {
      return "UTC";
    }
  }

  /** Human-readable zone name for the "Updated X ago" tooltip. */
  function zoneLabel() {
    return displayTimeZoneId() || localTimeZoneId();
  }

  /** `toLocaleString` options with the chosen zone applied and named. */
  function zoneOptions(options) {
    var out = {};
    var key;
    if (options && typeof options === "object") {
      for (key in options) {
        if (Object.prototype.hasOwnProperty.call(options, key)) {
          out[key] = options[key];
        }
      }
    }
    var timeZone = displayTimeZoneId();
    if (timeZone) out.timeZone = timeZone;
    out.timeZoneName = "short";
    return out;
  }

  /**
   * Single definition of how an absolute moment is shown, so a new one cannot
   * be added without the zone. Values that are not dates pass through.
   */
  function formatTimestamp(value) {
    var parsed = new Date(value);
    if (isNaN(parsed.getTime())) return String(value);
    try {
      return parsed.toLocaleString(undefined, zoneOptions({}));
    } catch (error) {
      return String(value);
    }
  }

  /** Compact form for table cells, e.g. "Oct 8, 14:02 PDT". */
  function formatShortTime(value) {
    var parsed = value ? new Date(value) : null;
    if (!parsed || isNaN(parsed.getTime())) return "";
    try {
      return parsed.toLocaleString(
        undefined,
        zoneOptions({
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hourCycle: "h23",
        })
      );
    } catch (error) {
      return "";
    }
  }

  var BARE_DATE = /^\d{4}-\d{2}-\d{2}$/;

  function zonedDate(value, locale) {
    if (!value) return "";
    var bare = BARE_DATE.test(value);
    var parsed = new Date(bare ? value + "T12:00:00Z" : value);
    if (isNaN(parsed.getTime())) return String(value);
    try {
      return parsed.toLocaleDateString(locale, {
        timeZone: bare ? "UTC" : displayTimeZoneId(),
      });
    } catch (error) {
      return String(value);
    }
  }

  /** The calendar date of a moment in the chosen zone (viewer's locale). */
  function formatDate(value) {
    return zonedDate(value, undefined);
  }

  /** The calendar date of a moment in the chosen zone as YYYY-MM-DD. */
  function formatIsoDate(value) {
    return zonedDate(value, "en-CA");
  }

  /**
   * A UTC clock time ("16:00") as the chosen zone reads it on `on` (default
   * today, which decides DST): its clock, the zone's short name and how many
   * days it moved (-1, 0, +1).
   */
  function zonedClock(hhmm, on) {
    var pieces = String(hhmm).split(":");
    var hours = Number(pieces[0]) || 0;
    var minutes = Number(pieces[1]) || 0;
    var ref = on ? new Date(on) : new Date();
    var at = new Date(
      Date.UTC(ref.getUTCFullYear(), ref.getUTCMonth(), ref.getUTCDate(), hours, minutes)
    );
    var parts = {};
    try {
      new Intl.DateTimeFormat(
        "en-US",
        zoneOptions({
          year: "numeric",
          month: "numeric",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hourCycle: "h23",
        })
      )
        .formatToParts(at)
        .forEach(function (part) {
          parts[part.type] = part.value;
        });
    } catch (error) {
      return { clock: String(hhmm), zone: "", dayShift: 0 };
    }
    var zonedDay = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day));
    var utcDay = Date.UTC(at.getUTCFullYear(), at.getUTCMonth(), at.getUTCDate());
    return {
      clock: parts.hour + ":" + parts.minute,
      zone: parts.timeZoneName || "",
      dayShift: Math.round((zonedDay - utcDay) / 86400000),
    };
  }

  var WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var WEEKDAY_LIST = /^ ((?:Sun|Mon|Tue|Wed|Thu|Fri|Sat)(?:, (?:Sun|Mon|Tue|Wed|Thu|Fri|Sat))*(?: & (?:Sun|Mon|Tue|Wed|Thu|Fri|Sat))?)$/;

  /**
   * Cron summaries are written in UTC ("16:00 UTC daily", ...). Each clock time
   * is shown in the chosen zone; a time that lands on another date moves its
   * weekdays with it. Odd/even and every-N-days counts are UTC dates and keep
   * the UTC schedule with the zone's time beside it.
   */
  function localizeSchedule(text) {
    if (!text || zoneChoice === "utc") return text;
    return String(text)
      .split(" + ")
      .map(function (segment) {
        var match = /^(\d{1,2}:\d{2}(?: & \d{1,2}:\d{2})*) UTC(.*)$/.exec(segment);
        if (!match) return segment;
        var clocks = match[1].split(" & ").map(function (clock) {
          return zonedClock(clock);
        });
        var times = clocks
          .map(function (clock) {
            return clock.clock;
          })
          .join(" & ") + " " + clocks[0].zone;
        var suffix = match[2];
        var shifts = new Set(
          clocks.map(function (clock) {
            return clock.dayShift;
          })
        );
        var shift = shifts.size === 1 ? Array.from(shifts)[0] : null;
        if (shift === 0 || suffix.trim() === "daily") return times + suffix;
        if (shift !== null && WEEKDAY_LIST.test(suffix)) {
          return (
            times +
            suffix.replace(/Sun|Mon|Tue|Wed|Thu|Fri|Sat/g, function (day) {
              return WEEKDAYS[(WEEKDAYS.indexOf(day) + shift + 7) % 7];
            })
          );
        }
        var when = shift === 1 ? " next day" : shift === -1 ? " previous day" : "";
        return segment + " (" + times + when + ")";
      })
      .join(" + ");
  }

  /**
   * Static markup names a time that recurs every day as
   * <span data-utc-clock="16:00">16:00 UTC</span>; rewrite it here, on load
   * and on every zone change.
   */
  function localizeClocks() {
    var nodes = document.querySelectorAll("[data-utc-clock]");
    for (var i = 0; i < nodes.length; i += 1) {
      var clock = nodes[i].getAttribute("data-utc-clock");
      nodes[i].textContent = localizeSchedule(clock + " UTC daily").replace(/ daily$/, "");
    }
  }

  function onTimeZoneChange(handler) {
    if (typeof handler === "function") zoneHandlers.push(handler);
  }

  function syncTimeZoneSelect() {
    var select = document.getElementById("timeZoneSelect");
    if (!select) return;
    select.value = zoneChoice;
    var localOption = select.querySelector('option[value="local"]');
    if (!localOption) return;
    try {
      var local = new Intl.DateTimeFormat("en-US", { timeZoneName: "short" })
        .formatToParts(new Date())
        .find(function (part) {
          return part.type === "timeZoneName";
        });
      if (local) localOption.textContent = "Local time (" + local.value + ")";
    } catch (error) {
      /* keep the plain "Local time" label */
    }
  }

  function setDisplayTimeZone(choice) {
    if (!Object.prototype.hasOwnProperty.call(TIME_ZONES, choice) || choice === zoneChoice) {
      return;
    }
    zoneChoice = choice;
    try {
      window.localStorage.setItem(TIME_ZONE_KEY, choice);
    } catch (error) {
      /* private mode */
    }
    var select = document.getElementById("timeZoneSelect");
    if (select) select.value = choice;
    // A page that can redraw its times in place registers here; one that
    // cannot is reloaded so nothing is left in the old zone.
    if (!zoneHandlers.length) {
      window.location.reload();
      return;
    }
    if (lastStamp) renderStamp(lastStamp);
    localizeClocks();
    for (var i = 0; i < zoneHandlers.length; i += 1) zoneHandlers[i](choice);
  }

  /* --- Last Updated stamp -------------------------------------------------- */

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
   * Format an ISO timestamp as "YYYY-MM-DD HH:MM:SS" in the selected display
   * zone (or an explicitly passed IANA zone). Returns an em dash for missing
   * or unparseable input. Page controllers that want the AMD locale format
   * with the zone name should use formatTimestamp().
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
        timeZone: timeZone || displayTimeZoneId(),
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

  function renderStamp(value) {
    if (!value) return;
    lastStamp = value;
    var label = formatTimestamp(value);
    var title = "Updated " + formatUpdatedAgo(value) + " (" + zoneLabel() + ")";
    var nodes = document.querySelectorAll("[data-updated-at]");
    for (var i = 0; i < nodes.length; i += 1) {
      nodes[i].textContent = label;
      nodes[i].setAttribute("datetime", value);
      nodes[i].setAttribute("title", title);
    }
    if (!nodes.length) {
      var out = document.getElementById("page-last-updated");
      if (out) out.textContent = label;
    }
  }

  function clearStamp() {
    lastStamp = null;
    var nodes = document.querySelectorAll("[data-updated-at]");
    for (var i = 0; i < nodes.length; i += 1) {
      nodes[i].textContent = "\u2014";
      nodes[i].removeAttribute("datetime");
      nodes[i].removeAttribute("title");
    }
    if (!nodes.length) {
      var out = document.getElementById("page-last-updated");
      if (out) out.textContent = "\u2014";
    }
  }

  /**
   * Update every [data-updated-at] label from an ISO timestamp. The visible
   * text is the absolute time in the selected zone (AMD format, e.g.
   * "2026/12/25 GMT+8 13:51:03"); the title carries the relative "Updated X
   * ago" reading. Returns the rendered label ("\u2014" for missing/invalid).
   */
  function setUpdatedAt(value, now) {
    var text = typeof value === "string" ? value.trim() : "";
    if (text === "" || isNaN(new Date(text).getTime())) {
      clearStamp();
      return "\u2014";
    }
    renderStamp(text);
    if (now instanceof Date) {
      var relative = formatUpdatedAgo(text, now);
      var nodes = document.querySelectorAll("[data-updated-at][datetime]");
      for (var i = 0; i < nodes.length; i += 1) {
        nodes[i].setAttribute(
          "title",
          "Updated " + relative + " (" + zoneLabel() + ")"
        );
      }
    }
    return formatTimestamp(text);
  }

  /** AMD's page-controller hook: pages report the timestamp of their data. */
  function setPageLastUpdated(value) {
    if (!value) return;
    setUpdatedAt(value);
  }

  /** Recompute relative tooltips in place (called once a minute). */
  function refreshUpdatedLabels() {
    var nodes = document.querySelectorAll("[data-updated-at][datetime]");
    for (var i = 0; i < nodes.length; i += 1) {
      var value = nodes[i].getAttribute("datetime");
      nodes[i].title =
        "Updated " + formatUpdatedAgo(value) + " (" + zoneLabel() + ")";
    }
  }

  /* --- Site URLs and GitHub links ------------------------------------------ */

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

  /**
   * GitHub's own incident status, read straight from its public Statuspage in
   * the browser (no backend involved), so the live site and the static
   * snapshot both show a current value. The dot next to the GitHub menu makes
   * an ongoing incident visible without opening the menu; a failed check
   * leaves the link working and says to check githubstatus.com.
   */
  function loadGithubStatus() {
    var text = document.getElementById("github-status-text");
    var dot = document.getElementById("github-status-dot");
    var link = document.getElementById("github-status-link");
    if (typeof window.fetch !== "function") return;
    var dotColors = {
      none: "#5cd97b",
      minor: "#ffd43b",
      major: "#ff922b",
      critical: "#ff6b6b",
    };
    window
      .fetch("https://www.githubstatus.com/api/v2/status.json")
      .then(function (response) {
        return response.ok ? response.json() : Promise.reject();
      })
      .then(function (data) {
        var status = (data && data.status) || {};
        var description = status.description || "Status unknown";
        if (text) text.textContent = description;
        if (link) link.title = "GitHub Status: " + description;
        var color = dotColors[status.indicator];
        if (dot && color) {
          dot.style.color = color;
          dot.classList.remove("d-none");
        }
      })
      .catch(function () {
        if (text) text.textContent = "check on githubstatus.com";
      });
  }

  /* --- Boot ---------------------------------------------------------------- */

  if (typeof window.setInterval === "function") {
    window.setInterval(refreshUpdatedLabels, 60000);
  }

  syncTimeZoneSelect();
  localizeClocks();
  loadGithubStatus();

  // Shell links that do not depend on a page snapshot: the three NPU
  // workflows (so the GitHub dropdown is complete on pages that do not load
  // the Nightly snapshot; Nightly overrides them with the snapshot URLs), the
  // upstream repository and the GitHub status page.
  setGithubLinks({
    nightly:
      "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
    pr_test:
      "https://github.com/sgl-project/sglang/actions/workflows/nightly-pr-test-npu.yml",
    image:
      "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml",
    repo: "https://github.com/sgl-project/sglang",
    status: "https://www.githubstatus.com/",
  });

  // AMD-compatible globals for page controllers (base.html in the AMD
  // dashboard defines these before page scripts run).
  window.getDisplayTimeZone = getDisplayTimeZone;
  window.displayTimeZoneId = displayTimeZoneId;
  window.onTimeZoneChange = onTimeZoneChange;
  window.setDisplayTimeZone = setDisplayTimeZone;
  window.zoneOptions = zoneOptions;
  window.formatTimestamp = formatTimestamp;
  window.formatShortTime = formatShortTime;
  window.formatDate = formatDate;
  window.formatIsoDate = formatIsoDate;
  window.zonedClock = zonedClock;
  window.localizeSchedule = localizeSchedule;
  window.setPageLastUpdated = setPageLastUpdated;

  window.AppShell = {
    appUrl: appUrl,
    basePath: basePath,
    config: config,
    get displayTimezone() {
      return zoneLabel();
    },
    formatUpdatedAgo: formatUpdatedAgo,
    formatUpdatedAt: formatUpdatedAt,
    refreshUpdatedLabels: refreshUpdatedLabels,
    setGithubLinks: setGithubLinks,
    setUpdatedAt: setUpdatedAt,
    formatTimestamp: formatTimestamp,
    formatShortTime: formatShortTime,
    formatDate: formatDate,
    formatIsoDate: formatIsoDate,
    getDisplayTimeZone: getDisplayTimeZone,
    setDisplayTimeZone: setDisplayTimeZone,
    onTimeZoneChange: onTimeZoneChange,
    setPageLastUpdated: setPageLastUpdated,
    zoneOptions: zoneOptions,
  };
})();