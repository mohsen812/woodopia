(function () {
    "use strict";

    function initPageCodeEditor(root) {
        if (!root || root.dataset.initialized === "true") return;
        root.dataset.initialized = "true";

        var tabs = Array.prototype.slice.call(root.querySelectorAll("[data-code-tab]"));
        var panels = Array.prototype.slice.call(root.querySelectorAll("[data-code-panel]"));
        var htmlField = root.querySelector('[name="html_content"]');
        var cssField = root.querySelector('[name="css_content"]');
        var jsField = root.querySelector('[name="js_content"]');
        var frame = root.querySelector("[data-code-preview]");
        var refreshButton = root.querySelector("[data-preview-refresh]");

        function activateTab(name) {
            tabs.forEach(function (tab) {
                var active = tab.getAttribute("data-code-tab") === name;
                tab.classList.toggle("active", active);
                tab.setAttribute("aria-selected", active ? "true" : "false");
            });
            panels.forEach(function (panel) {
                panel.hidden = panel.getAttribute("data-code-panel") !== name;
            });
        }

        tabs.forEach(function (tab) {
            tab.addEventListener("click", function () {
                activateTab(tab.getAttribute("data-code-tab"));
            });
        });

        function refreshPreview() {
            if (!frame) return;

            var html = htmlField ? htmlField.value : "";
            var css = cssField ? cssField.value : "";
            var js = jsField ? jsField.value : "";

            var payload = {
                html: encodeURIComponent(html),
                css: encodeURIComponent(css),
                js: encodeURIComponent(js)
            };

            var documentSource = `<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: https:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none';">
<style>body{margin:16px;font-family:Tahoma,Arial,sans-serif;overflow-wrap:anywhere}#preview-root{min-height:40px}</style>
</head>
<body>
<div id="preview-root"></div>
<script>
(function () {
    "use strict";
    var data = ${JSON.stringify(payload)};
    var html = decodeURIComponent(data.html);
    var css = decodeURIComponent(data.css);
    var js = decodeURIComponent(data.js);
    var root = document.getElementById("preview-root");
    root.innerHTML = html;

    var style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);

    if (js) {
        var script = document.createElement("script");
        script.textContent = js;
        document.body.appendChild(script);
    }
}());
<\/script>
</body>
</html>`;

            frame.srcdoc = documentSource;
        }

        if (refreshButton) {
            refreshButton.addEventListener("click", refreshPreview);
        }

        [htmlField, cssField, jsField].forEach(function (field) {
            if (field) field.addEventListener("input", refreshPreview);
        });

        activateTab("html");
        refreshPreview();
    }

    function start() {
        document.querySelectorAll("[data-page-code-editor]").forEach(initPageCodeEditor);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
}());
