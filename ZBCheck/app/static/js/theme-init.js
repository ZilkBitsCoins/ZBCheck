/* Apply the saved theme before first paint to avoid a flash. */
(function () {
  "use strict";
  try {
    var root = document.documentElement;
    var fallback = root.getAttribute("data-default-theme") || "dark";
    var saved = window.localStorage.getItem("zbcheck-theme");
    if (saved !== "light" && saved !== "dark") {
      saved = fallback === "light" ? "light" : "dark";
    }
    root.setAttribute("data-theme", saved);
  } catch (error) {
    document.documentElement.setAttribute("data-theme", "dark");
  }
})();
