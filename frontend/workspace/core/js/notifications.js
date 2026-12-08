(function () {
    "use strict";

    const API_URL = "/api/notifications/";
    const POLL_INTERVAL = 60000;

    function getCookie(name) {
        const prefix = name + "=";
        const cookie = document.cookie
            .split(";")
            .map(function (item) { return item.trim(); })
            .find(function (item) { return item.indexOf(prefix) === 0; });

        return cookie ? decodeURIComponent(cookie.slice(prefix.length)) : null;
    }

    function getCsrfToken(root) {
        return getCookie("csrftoken") ||
            (root.querySelector('input[name="csrfmiddlewaretoken"]') || {}).value ||
            "";
    }

    function createElement(tag, className, text) {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text !== undefined && text !== null) element.textContent = String(text);
        return element;
    }

    function formatDate(value) {
        if (!value) return "";

        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "";

        try {
            return new Intl.DateTimeFormat("fa-IR", {
                dateStyle: "medium",
                timeStyle: "short"
            }).format(date);
        } catch (error) {
            return date.toLocaleString();
        }
    }

    function init(root) {
        const toggle = root.querySelector("[data-notifications-toggle]");
        const panel = root.querySelector("[data-notifications-panel]");
        const count = root.querySelector("[data-notifications-count]");
        const list = root.querySelector("[data-notifications-list]");
        const readAllButton = root.querySelector("[data-notifications-read-all]");
        const retryButton = root.querySelector("[data-notifications-retry]");
        const summary = root.querySelector("[data-notifications-summary]");

        if (!toggle || !panel || !count || !list) return;

        let unreadCount = 0;
        let loading = false;
        let refreshAgain = false;
        let notifications = [];

        function setPanelOpen(open) {
            panel.hidden = !open;
            toggle.setAttribute("aria-expanded", open ? "true" : "false");
            if (open) {
                refresh();
            }
        }

        function updateCount(value) {
            unreadCount = Math.max(0, Number(value) || 0);
            count.textContent = unreadCount > 99 ? "99+" : String(unreadCount);
            count.hidden = unreadCount === 0;
            readAllButton.disabled = unreadCount === 0;
            summary.textContent = unreadCount
                ? unreadCount.toLocaleString("fa-IR") + " اعلان خوانده‌نشده"
                : "همه اعلان‌ها بررسی شده‌اند";
        }

        function showState(message) {
            list.replaceChildren(
                createElement("p", "feenet-notifications__state", message)
            );
        }

        function renderItems(items) {
            list.replaceChildren();

            if (!items.length) {
                showState("در حال حاضر اعلانی برای نمایش وجود ندارد.");
                return;
            }

            items.forEach(function (item) {
                const card = createElement(
                    "article",
                    "feenet-notifications__item" + (item.is_read ? "" : " is-unread")
                );

                card.appendChild(
                    createElement("strong", "feenet-notifications__item-title", item.title || "اعلان جدید")
                );

                card.appendChild(
                    createElement("p", "feenet-notifications__item-message", item.message || "")
                );

                const meta = createElement("div", "feenet-notifications__item-meta");
                const details = [
                    item.sender || "",
                    formatDate(item.created_at)
                ].filter(Boolean).join(" · ");

                meta.appendChild(createElement("span", "", details));

                if (!item.is_read) {
                    const button = createElement("button", "", "علامت‌گذاری به‌عنوان خوانده‌شده");
                    button.type = "button";
                    button.dataset.notificationRead = String(item.id);
                    meta.appendChild(button);
                } else {
                    meta.appendChild(createElement("span", "", "خوانده‌شده"));
                }

                card.appendChild(meta);
                list.appendChild(card);
            });
        }

        async function request(url, options) {
            const response = await fetch(url, Object.assign({
                credentials: "same-origin",
                headers: { "Accept": "application/json" }
            }, options || {}));

            if (!response.ok) {
                throw new Error("HTTP " + response.status);
            }

            return response.json();
        }

        async function refresh() {
            if (loading) {
                refreshAgain = true;
                return;
            }

            loading = true;
            list.setAttribute("aria-busy", "true");

            if (!notifications.length) {
                showState("در حال دریافت اعلان‌ها...");
            }

            try {
                const data = await request(API_URL);
                notifications = Array.isArray(data.results) ? data.results : [];
                updateCount(data.unread_count);
                renderItems(notifications);
            } catch (error) {
                console.error("FEENET notifications load failed:", error);
                showState("دریافت اعلان‌ها با خطا مواجه شد. دوباره تلاش کنید.");
            } finally {
                loading = false;
                list.setAttribute("aria-busy", "false");

                if (refreshAgain) {
                    refreshAgain = false;
                    refresh();
                }
            }
        }

        async function markRead(id, button) {
            if (button) button.disabled = true;

            try {
                await request(API_URL + encodeURIComponent(id) + "/read/", {
                    method: "POST",
                    headers: {
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "X-CSRFToken": getCsrfToken(root)
                    },
                    body: JSON.stringify({})
                });
                await refresh();
            } catch (error) {
                console.error("FEENET notification mark-read failed:", error);
                if (button) button.disabled = false;
            }
        }

        async function markAllRead() {
            if (readAllButton.disabled) return;

            readAllButton.disabled = true;

            try {
                await request(API_URL + "read-all/", {
                    method: "POST",
                    headers: {
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "X-CSRFToken": getCsrfToken(root)
                    },
                    body: JSON.stringify({})
                });
                await refresh();
            } catch (error) {
                console.error("FEENET mark-all-read failed:", error);
                readAllButton.disabled = false;
            }
        }

        toggle.addEventListener("click", function () {
            setPanelOpen(panel.hidden);
        });

        readAllButton.addEventListener("click", markAllRead);
        retryButton.addEventListener("click", refresh);

        list.addEventListener("click", function (event) {
            const button = event.target.closest("[data-notification-read]");
            if (!button || !list.contains(button)) return;
            markRead(button.dataset.notificationRead, button);
        });

        document.addEventListener("click", function (event) {
            if (!root.contains(event.target) && !panel.hidden) {
                setPanelOpen(false);
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !panel.hidden) {
                setPanelOpen(false);
                toggle.focus();
            }
        });

        document.addEventListener("visibilitychange", function () {
            if (!document.hidden) refresh();
        });

        refresh();

        window.setInterval(function () {
            if (!document.hidden) refresh();
        }, POLL_INTERVAL);
    }

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll("[data-notifications-root]").forEach(init);
    });
})();
