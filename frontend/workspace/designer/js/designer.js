(function () {
    "use strict";

    var navItems = document.querySelectorAll("[data-designer-view]");
    var panels = document.querySelectorAll("[data-designer-panel]");
    var sectionTitle = document.getElementById("designer-current-section");

    var sectionNames = {
        dashboard: "پیشخوان طراح",
        projects: "پروژه‌های مشتری",
        studio: "استودیوی طراحی من",
        files: "آرشیو فایل‌ها"
    };

    function showSection(name) {
        if (!sectionNames[name]) {
            return;
        }

        panels.forEach(function (panel) {
            var isActive = panel.getAttribute("data-designer-panel") === name;
            panel.hidden = !isActive;
            panel.classList.toggle("active", isActive);
        });

        navItems.forEach(function (item) {
            var isActive = item.getAttribute("data-designer-view") === name;
            item.classList.toggle("active", isActive);
            item.setAttribute("aria-current", isActive ? "page" : "false");
        });

        if (sectionTitle) {
            sectionTitle.textContent = sectionNames[name];
        }
    }

    navItems.forEach(function (item) {
        item.addEventListener("click", function () {
            showSection(item.getAttribute("data-designer-view"));
        });
    });

    document.querySelectorAll("[data-designer-go]").forEach(function (button) {
        button.addEventListener("click", function () {
            showSection(button.getAttribute("data-designer-go"));
        });
    });

    var toastTimer = null;

    function showNotice(message) {
        var toast = document.querySelector(".designer-toast");

        if (!toast) {
            toast = document.createElement("div");
            toast.className = "designer-toast";
            toast.setAttribute("role", "status");
            toast.setAttribute("aria-live", "polite");
            document.body.appendChild(toast);
        }

        toast.textContent = message;
        toast.classList.add("is-visible");

        if (toastTimer) {
            window.clearTimeout(toastTimer);
        }

        toastTimer = window.setTimeout(function () {
            toast.classList.remove("is-visible");
        }, 3200);
    }

    document.querySelectorAll('[data-designer-action="new-design"]').forEach(function (button) {
        button.addEventListener("click", function () {
            showNotice("قابلیت ایجاد و ذخیره طرح در مرحله بعد به زیرساخت طراحی متصل می‌شود.");
        });
    });

    showSection("dashboard");
})();
