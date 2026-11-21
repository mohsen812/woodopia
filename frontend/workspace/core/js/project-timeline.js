(function () {
    "use strict";

    if (window.ProjectTimeline) return;

    const MODAL_ID = "fe-project-timeline-modal";
    let activeProjectId = null;
    let previousFocus = null;
    let previousBodyOverflow = "";
    let modalContext = null;
    const inlineContexts = new WeakMap();

    const EVENT_LABELS = {
        "project.created": "پروژه ایجاد شد",
        "project.sent_to_consultant": "پروژه برای مشاور ارسال شد",
        "project.consultant_claimed": "مسئولیت مشاوره پروژه پذیرفته شد",
        "project.consultant_reassigned": "مسئولیت مشاوره تغییر کرد",
        "project.attachment_uploaded": "فایل جدید به پروژه اضافه شد",
        "project.attachment_deleted": "یک فایل از پروژه حذف شد"
    };

    const ROLE_LABELS = {
        customer: "مشتری",
        consultant: "مشاور",
        workshop: "کارگاه",
        designer: "طراح",
        qc: "کنترل کیفیت",
        owner: "مدیر",
        manager: "مدیر",
        staff: "تیم FEENET"
    };

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) {
            node.textContent = String(text);
        }
        return node;
    }

    function getModal() {
        return document.getElementById(MODAL_ID);
    }

    function createModal() {
        if (getModal()) return getModal();

        const modal = element("div", "fe-timeline-overlay");
        modal.id = MODAL_ID;
        modal.setAttribute("aria-hidden", "true");
        modal.innerHTML = `
            <div class="fe-timeline-backdrop" data-timeline-close></div>
            <section class="fe-timeline-window" role="dialog"
                aria-modal="true" aria-labelledby="fe-timeline-title">
                <header class="fe-timeline-header">
                    <div class="fe-timeline-heading">
                        <span class="fe-timeline-eyebrow">FEENET · PROJECT HISTORY</span>
                        <h2 id="fe-timeline-title">تاریخچه فعالیت پروژه</h2>
                        <p class="fe-timeline-project-name" data-timeline-project-name></p>
                    </div>
                    <div class="fe-timeline-actions">
                        <button type="button" class="fe-timeline-action"
                            data-timeline-refresh title="بارگذاری مجدد">
                            <span aria-hidden="true">↻</span>
                            <span>بروزرسانی</span>
                        </button>
                        <button type="button" class="fe-timeline-action"
                            data-timeline-print title="چاپ یا ذخیره PDF">
                            <span aria-hidden="true">⇩</span>
                            <span>چاپ / ذخیره PDF</span>
                        </button>
                        <button type="button" class="fe-timeline-close"
                            data-timeline-close aria-label="بستن پنجره">×</button>
                    </div>
                </header>
                <div class="fe-timeline-summary" data-timeline-summary>
                    تاریخچه رویدادهای ثبت‌شده پروژه
                </div>
                <div class="fe-timeline-body" data-timeline-body
                    tabindex="0" aria-live="polite">
                    <div class="fe-timeline-state">
                        <span class="fe-timeline-spinner"></span>
                        <p>در حال دریافت تاریخچه پروژه...</p>
                    </div>
                </div>
                <footer class="fe-timeline-footer">
                    <span>رویدادهای قابل مشاهده بر اساس سطح دسترسی حساب شما</span>
                    <span class="fe-timeline-footer-mark">FEENET</span>
                </footer>
            </section>
        `;

        document.body.appendChild(modal);

        modalContext = {
            body: modal.querySelector("[data-timeline-body]"),
            summary: modal.querySelector("[data-timeline-summary]"),
            controller: null,
            version: 0
        };

        modal.querySelectorAll("[data-timeline-close]").forEach(function (button) {
            button.addEventListener("click", close);
        });

        modal.querySelector("[data-timeline-refresh]").addEventListener("click", function () {
            if (activeProjectId !== null) load(activeProjectId, modalContext);
        });

        modal.querySelector("[data-timeline-print]").addEventListener("click", printTimeline);

        return modal;
    }

    function showState(body, message, type) {
        if (!body) return;
        body.replaceChildren();

        const state = element("div", "fe-timeline-state fe-timeline-state-" + (type || "info"));
        if (type === "loading") {
            state.appendChild(element("span", "fe-timeline-spinner"));
        } else {
            state.appendChild(element("span", "fe-timeline-state-icon",
                type === "error" ? "!" : type === "empty" ? "—" : "•"));
        }
        state.appendChild(element("p", "", message));
        body.appendChild(state);
    }

    function formatDate(value) {
        if (!value) return "زمان ثبت نشده";
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "زمان نامعتبر";
        try {
            return new Intl.DateTimeFormat("fa-IR", {
                year: "numeric",
                month: "long",
                day: "numeric",
                hour: "2-digit",
                minute: "2-digit"
            }).format(date);
        } catch (_) {
            return date.toLocaleString();
        }
    }

    function roleLabel(value) {
        if (!value) return "";
        return ROLE_LABELS[String(value).toLowerCase()] || String(value);
    }

    function eventDescription(event) {
        const metadata = event && event.metadata && typeof event.metadata === "object"
            ? event.metadata : {};
        const parts = [];

        if (metadata.file_name) parts.push(["نام فایل", metadata.file_name]);
        else if (metadata.attachment_name) parts.push(["نام فایل", metadata.attachment_name]);

        if (metadata.from_status || metadata.to_status) {
            const from = metadata.from_status || "—";
            const to = metadata.to_status || "—";
            parts.push(["تغییر وضعیت", from + " ← " + to]);
        }

        if (metadata.version !== undefined && metadata.version !== null) {
            parts.push(["نسخه", metadata.version]);
        }

        return parts;
    }

    function renderEvent(event) {
        const metadata = event && event.metadata && typeof event.metadata === "object"
            ? event.metadata : {};
        const item = element("article", "fe-timeline-event");
        const marker = element("span", "fe-timeline-marker");
        const content = element("div", "fe-timeline-event-content");
        const top = element("div", "fe-timeline-event-top");
        const title = EVENT_LABELS[event.event_type] ||
            String(event.event_type || "رویداد پروژه").replace(/[._]/g, " ");

        top.appendChild(element("h3", "fe-timeline-event-title", title));
        top.appendChild(element("time", "fe-timeline-event-time", formatDate(event.created_at)));
        content.appendChild(top);

        const actorRole = roleLabel(event.actor_role);

        content.appendChild(element(
            "p",
            "fe-timeline-event-actor",
            actorRole || "نقش ثبت‌کننده مشخص نیست"
        ));

        const details = eventDescription(event);
        if (details.length) {
            const detailList = element("div", "fe-timeline-event-details");
            details.forEach(function (entry) {
                const line = element("span", "fe-timeline-detail");
                line.appendChild(element("strong", "", entry[0] + ": "));
                line.appendChild(element("span", "", entry[1]));
                detailList.appendChild(line);
            });
            content.appendChild(detailList);
        }

        item.appendChild(marker);
        item.appendChild(content);
        return item;
    }

    function renderEvents(events, body, summary) {
        if (!body || !summary) return;
        body.replaceChildren();

        if (!Array.isArray(events) || events.length === 0) {
            showState(body, "هنوز رویدادی برای این پروژه ثبت نشده است.", "empty");
            summary.textContent = "تعداد رویدادهای ثبت‌شده: ۰";
            return;
        }

        const sorted = events.slice().sort(function (a, b) {
            return new Date(b.created_at || 0).getTime() -
                new Date(a.created_at || 0).getTime();
        });

        const list = element("div", "fe-timeline-list");
        sorted.forEach(function (event) {
            list.appendChild(renderEvent(event));
        });
        body.appendChild(list);

        summary.textContent =
            "تعداد رویدادهای ثبت‌شده: " + new Intl.NumberFormat("fa-IR").format(sorted.length);
    }

    async function load(projectId, context) {
        if (!context || !context.body || !context.summary) return;

        if (context.controller) context.controller.abort();

        const controller = new AbortController();
        context.controller = controller;
        const version = ++context.version;

        showState(context.body, "در حال دریافت تاریخچه پروژه...", "loading");
        context.summary.textContent = "در حال دریافت اطلاعات...";

        try {
            const response = await fetch(
                "/api/projects/" + encodeURIComponent(projectId) + "/activity/",
                {
                    method: "GET",
                    credentials: "same-origin",
                    headers: { "Accept": "application/json" },
                    signal: controller.signal
                }
            );

            if (!response.ok) {
                throw new Error(response.status === 403 || response.status === 404
                    ? "به تاریخچه این پروژه دسترسی ندارید."
                    : "دریافت تاریخچه پروژه با خطا مواجه شد.");
            }

            const data = await response.json();
            if (version !== context.version) return;

            const events = Array.isArray(data) ? data :
                (data && Array.isArray(data.results) ? data.results : null);

            if (!events) throw new Error("ساختار پاسخ تاریخچه معتبر نیست.");
            renderEvents(events, context.body, context.summary);
        } catch (error) {
            if (error.name === "AbortError") return;
            if (version !== context.version) return;
            showState(context.body, error.message || "خطا در دریافت تاریخچه پروژه.", "error");
            context.summary.textContent = "دریافت اطلاعات ناموفق بود";
        } finally {
            if (context.controller === controller) context.controller = null;
        }
    }

    function mount(options) {
        const settings = options || {};
        const projectId = settings.projectId;
        const container = settings.container;

        if (projectId === undefined || projectId === null || projectId === "" ||
            !container || !container.querySelector) {
            console.error("ProjectTimeline.mount: project ID or container is missing");
            return;
        }

        const existing = inlineContexts.get(container);
        if (existing && String(existing.projectId) === String(projectId)) {
            if (!existing.loaded) {
                load(projectId, existing.context);
                existing.loaded = true;
            }
            return;
        }

        if (existing && existing.context.controller) {
            existing.context.controller.abort();
        }

        container.replaceChildren();

        const section = element("section", "fe-timeline-inline");
        section.setAttribute("dir", "rtl");

        const header = element("div", "fe-timeline-inline-header");
        const heading = element("div", "fe-timeline-inline-heading");
        heading.appendChild(element("span", "fe-timeline-eyebrow", "FEENET · PROJECT HISTORY"));
        heading.appendChild(element("h3", "", "تاریخچه فعالیت پروژه"));

        const refresh = element("button", "fe-timeline-action");
        refresh.type = "button";
        refresh.innerHTML = '<span aria-hidden="true">↻</span><span>بروزرسانی</span>';
        refresh.setAttribute("title", "بارگذاری مجدد تاریخچه");

        header.appendChild(heading);
        header.appendChild(refresh);

        const summary = element("div", "fe-timeline-summary",
            "در حال دریافت اطلاعات...");
        const body = element("div", "fe-timeline-body");
        body.setAttribute("tabindex", "0");
        body.setAttribute("aria-live", "polite");

        section.appendChild(header);
        section.appendChild(summary);
        section.appendChild(body);
        container.appendChild(section);

        const context = {
            body: body,
            summary: summary,
            controller: null,
            version: 0
        };

        const record = {
            projectId: projectId,
            context: context,
            loaded: true
        };

        inlineContexts.set(container, record);

        refresh.addEventListener("click", function () {
            load(projectId, context);
        });

        load(projectId, context);
    }

    function open(projectId, projectTitle) {
        if (projectId === undefined || projectId === null || projectId === "") {
            console.error("ProjectTimeline.open: project ID is missing");
            return;
        }

        const modal = createModal();
        previousFocus = document.activeElement;
        activeProjectId = projectId;
        previousBodyOverflow = document.body.style.overflow;
        document.body.style.overflow = "hidden";

        modal.querySelector("[data-timeline-project-name]").textContent =
            projectTitle || ("پروژه #" + projectId);
        modal.classList.add("is-open");
        modal.setAttribute("aria-hidden", "false");

        load(projectId, modalContext);
        modal.querySelector("[data-timeline-close]").focus();
    }

    function close() {
        const modal = getModal();
        if (!modal || !modal.classList.contains("is-open")) return;

        activeProjectId = null;
        if (modalContext) {
            modalContext.version += 1;
            if (modalContext.controller) {
                modalContext.controller.abort();
                modalContext.controller = null;
            }
        }

        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden", "true");
        document.body.style.overflow = previousBodyOverflow;

        if (previousFocus && typeof previousFocus.focus === "function") {
            previousFocus.focus();
        }
    }

    function printTimeline() {
        const modal = getModal();
        if (!modal || !modal.classList.contains("is-open")) return;

        document.body.classList.add("fe-timeline-print-mode");
        const cleanup = function () {
            document.body.classList.remove("fe-timeline-print-mode");
            window.removeEventListener("afterprint", cleanup);
        };
        window.addEventListener("afterprint", cleanup);
        window.print();
        setTimeout(cleanup, 1500);
    }

    document.addEventListener("keydown", function (event) {
        const modal = getModal();
        if (!modal || !modal.classList.contains("is-open")) return;

        if (event.key === "Escape") {
            close();
            return;
        }

        if (event.key === "Tab") {
            const focusable = Array.from(modal.querySelectorAll(
                'button:not([disabled]), [tabindex="0"]'
            )).filter(function (node) {
                return node.offsetParent !== null;
            });
            if (!focusable.length) return;

            const first = focusable[0];
            const last = focusable[focusable.length - 1];

            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        }
    });

    window.ProjectTimeline = {
        open: open,
        close: close,
        refresh: function () {
            if (activeProjectId !== null) load(activeProjectId, modalContext);
        },
        mount: mount
    };
})();
