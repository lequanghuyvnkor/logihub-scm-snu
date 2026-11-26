/* Shared by the HTML shell and compiled modules; apply before first paint. */
(function () {
  "use strict";
  var key = "logihub.theme";
  var valid = function (value) { return value === "light" || value === "dark"; };
  function apply(value, persist) {
    var theme = valid(value) ? value : "light";
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    if (persist) { try { localStorage.setItem(key, theme); } catch (_) {} }
    window.dispatchEvent(new CustomEvent("logihub:theme-changed", { detail: theme }));
    document.querySelectorAll("iframe").forEach(function (frame) {
      frame.contentWindow?.postMessage({ type: "logihub:theme", version: 1, theme: theme }, location.origin);
    });
    return theme;
  }
  var saved;
  try { saved = localStorage.getItem(key); } catch (_) {}
  apply(saved, false);
  window.LogiHubTheme = {
    get: function () { return document.documentElement.dataset.theme || "light"; },
    set: function (theme) { return apply(theme, true); },
  };
  window.addEventListener("storage", function (event) { if (event.key === key) apply(event.newValue, false); });
  window.addEventListener("message", function (event) {
    if (window.parent === window || event.source !== window.parent || event.origin !== location.origin) return;
    if (event.data?.type === "logihub:theme" && event.data.version === 1 && valid(event.data.theme)) apply(event.data.theme, false);
  });
})();
