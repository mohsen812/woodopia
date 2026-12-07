(function () {
    "use strict";

    const API = "/api/projects/";
    const navItems = document.querySelectorAll("[data-designer-view]");
    const panels = document.querySelectorAll("[data-designer-panel]");
    const sectionTitle = document.getElementById("designer-current-section");

    const sectionNames = {
        dashboard: "پیشخوان طراح",
        projects: "پروژه‌های مشتری",
        studio: "استودیوی طراحی من",
        files: "آرشیو فایل‌ها",
        "member-page": "صفحه اختصاصی من"
    };

    let projectResults = [];
    let loadingProjects = false;
    let toastTimer = null;
    let uploadQueueSequence = 0;
    let projectTransitionId = null;

    function showSection(name) {
        panels.forEach(function (panel) {
            panel.hidden = panel.getAttribute("data-designer-panel") !== name;
        });

        navItems.forEach(function (item) {
            const active = item.getAttribute("data-designer-view") === name;
            item.classList.toggle("active", active);
            item.setAttribute("aria-current", active ? "page" : "false");
        });

        if (sectionTitle) {
            sectionTitle.textContent = sectionNames[name] || sectionNames.dashboard;
        }
    }

    function showNotice(message) {
        let toast = document.querySelector("[data-designer-toast]");
        if (!toast) {
            toast = document.createElement("div");
            toast.className = "designer-toast";
            toast.setAttribute("data-designer-toast", "");
            document.body.appendChild(toast);
        }

        toast.textContent = message;
        toast.classList.add("is-visible");
        window.clearTimeout(toastTimer);
        toastTimer = window.setTimeout(function () {
            toast.classList.remove("is-visible");
        }, 3200);
    }

    function escapeHtml(value) {
        return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
            return {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            }[char];
        });
    }

    function csrfToken() {
        const match = document.cookie.match(/(?:^|;)\s*csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    async function request(url, options) {
        const config = Object.assign({
            credentials: "same-origin"
        }, options || {});

        config.headers = Object.assign({}, config.headers || {});

        if (config.method && config.method.toUpperCase() !== "GET") {
            const token = csrfToken();
            if (token) {
                config.headers["X-CSRFToken"] = token;
            }
        }

        const response = await fetch(url, config);
        let data = {};

        try {
            data = await response.json();
        } catch (error) {
            data = {};
        }

        if (!response.ok) {
            const detail = data.detail || data.error || data.message;
            throw new Error(detail || "درخواست با خطا مواجه شد.");
        }

        return data;
    }

    function statusLabel(status) {
        const labels = {
            pending: "در انتظار پاسخ",
            viewed: "مشاهده‌شده؛ در انتظار پاسخ",
            accepted: "دعوت پذیرفته شده",
            rejected: "رد شده",
            closed: "بسته‌شده",
            draft: "پیش‌نویس",
            consulting: "مرحله مشاوره",
            tender: "مرحله مناقصه",
            production: "مرحله تولید",
            completed: "تکمیل‌شده",
            cancelled: "لغوشده"
        };

        return labels[status] || status || "نامشخص";
    }

    function formatDate(value) {
        if (!value) return "—";

        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "—";

        return new Intl.DateTimeFormat("fa-IR", {
            year: "numeric",
            month: "long",
            day: "numeric"
        }).format(date);
    }

    function projectDetailContent(project) {
        const accepted = project.status === "accepted" ||
            project.participation_status === "active";

        const requestDescription = project.request_description
            ? '<div class="designer-project-request"><strong>توضیحات دعوت</strong><p>' +
                escapeHtml(project.request_description) + '</p></div>'
            : "";

        return `
            <section class="designer-project-tab-panel is-active" data-project-content="summary">
                <div class="designer-project-summary">
                    <div><span>موقعیت پروژه</span><strong>${escapeHtml(project.project_location || "ثبت نشده")}</strong></div>
                    <div><span>وضعیت پروژه</span><strong>${escapeHtml(statusLabel(project.project_status))}</strong></div>
                    <div><span>مهلت تحویل</span><strong>${project.required_delivery_days ? escapeHtml(project.required_delivery_days) + " روز" : "مشخص نشده"}</strong></div>
                    <div><span>تاریخ دعوت / شروع همکاری</span><strong>${escapeHtml(formatDate(project.created_at))}</strong></div>
                </div>
                <div class="designer-project-description">
                    <h4>شرح پروژه</h4>
                    <p>${escapeHtml(project.project_description || "توضیحی برای این پروژه ثبت نشده است.")}</p>
                </div>
                ${requestDescription}
            </section>

            <section class="designer-project-tab-panel" data-project-content="files">
                <div class="designer-project-files" data-project-files>
                    <p class="designer-inline-loading">برای مشاهده فایل‌ها این بخش را باز کنید.</p>
                </div>
                <div class="designer-upload-area" data-designer-upload ${accepted ? "" : "hidden"}>
                    <div class="designer-upload-area__heading">
                        <span class="designer-upload-area__icon">↑</span>
                        <div><strong>افزودن فایل طراحی</strong><p>نسخه جدید طرح یا مستندات مرتبط با این پروژه را بارگذاری کنید.</p></div>
                    </div>
                    <form data-upload-form>
                        <label class="designer-upload-dropzone" data-upload-dropzone>
                            <input type="file" name="file" multiple>
                            <span class="designer-upload-dropzone__plus">+</span>
                            <strong>انتخاب فایل‌های طراحی</strong>
                            <span data-upload-file-name>برای انتخاب فایل کلیک کنید یا فایل‌ها را اینجا رها کنید</span>
                            <small>انتخاب چند فایل هم‌زمان و افزودن مرحله‌ای به صف امکان‌پذیر است</small>
                        </label>
                        <div class="designer-upload-queue" data-upload-queue aria-live="polite">
                            <p class="designer-upload-queue__empty">هنوز فایلی به صف اضافه نشده است.</p>
                        </div>
                        <button type="submit"><span>+</span> بارگذاری فایل‌های صف</button>
                    </form>
                </div>
                ${accepted ? "" : '<p class="designer-access-note">پس از پذیرش دعوت، امکان بارگذاری فایل طراحی فعال می‌شود.</p>'}
            </section>

            <section class="designer-project-tab-panel" data-project-content="chat">
                ${accepted
                    ? '<div class="designer-chat-launch"><p>گفتگوی اختصاصی این پروژه را باز کنید.</p><button type="button" data-open-project-chat>باز کردن گفتگو</button></div><div data-project-chat-host hidden></div>'
                    : '<p class="designer-access-note">گفتگو پس از پذیرش دعوت در دسترس قرار می‌گیرد.</p>'}
            </section>

            <section class="designer-project-tab-panel" data-project-content="members">
                <div class="designer-members-status">
                    <strong>${accepted ? "عضویت فعال در پروژه" : "دعوت از شما برای همکاری"}</strong>
                    <span>${accepted
                        ? "نقش شما: " + escapeHtml(project.participation_role === "lead" ? "طراح اصلی" : "طراح همکار")
                        : escapeHtml(statusLabel(project.status))}</span>
                </div>
                ${accepted
                    ? '<p class="designer-access-note">دعوت پذیرفته شده و مشارکت شما در این پروژه فعال است.</p>'
                    : `<p class="designer-access-note">برای شروع همکاری، دعوت را بررسی و پاسخ خود را ثبت کنید.</p>
                       <div class="designer-invitation-actions">
                           <button type="button" class="is-primary" data-invitation-action="accept" data-invitation-id="${Number(project.invitation_id || 0)}">پذیرش دعوت</button>
                           <button type="button" class="is-danger" data-invitation-action="reject" data-invitation-id="${Number(project.invitation_id || 0)}">رد دعوت</button>
                       </div>`}
                <p class="designer-invitation-deadline">مهلت پاسخ: ${escapeHtml(formatDate(project.response_deadline))}</p>
            </section>
        `;
    }

    function projectStatusClass(status) {
        const known = ["draft", "consulting", "tender", "production", "completed", "cancelled"];
        return known.indexOf(status) >= 0 ? "is-" + status : "is-unknown";
    }

    function projectCard(project) {
        const projectId = Number(project.project_id);
        const accepted = project.status === "accepted" ||
            project.participation_status === "active";
        const arriving = accepted && projectTransitionId === projectId;

        return `
            <article class="designer-project-card designer-project-card--compact${arriving ? " designer-project-card--arriving" : ""}">
                <button type="button" class="designer-project-card__open"
                        data-open-project="${projectId}">
                    <span class="designer-project-card__status-dot ${projectStatusClass(project.project_status)}"
                          aria-hidden="true"></span>
                    <span class="designer-project-card__main">
                        <span class="designer-project-card__eyebrow">${accepted ? "پروژه فعال" : "دعوت همکاری"}</span>
                        <strong class="designer-project-card__title">${escapeHtml(project.project_title || "پروژه بدون عنوان")}</strong>
                        <span class="designer-project-card__meta">
                            ${escapeHtml(project.project_location || "موقعیت ثبت نشده")}
                            <span aria-hidden="true">·</span>
                            ${escapeHtml(statusLabel(project.project_status))}
                        </span>
                    </span>
                    <span class="designer-project-card__side">
                        <span class="designer-project-status ${accepted ? "is-accepted" : "is-pending"}">
                            ${escapeHtml(statusLabel(project.status))}
                        </span>
                        <span class="designer-project-card__action">مشاهده جزئیات <span aria-hidden="true">←</span></span>
                    </span>
                </button>
            </article>
        `;
    }

    function renderProjects() {
        const queue = projectResults.filter(function (project) {
            return project.status === "pending" || project.status === "viewed";
        });
        const mine = projectResults.filter(function (project) {
            return project.status === "accepted" || project.participation_status === "active";
        });

        const groups = {
            "queue-dashboard": queue,
            "mine-dashboard": mine,
            "queue-projects": queue,
            "mine-projects": mine
        };

        document.querySelectorAll("[data-designer-project-list]").forEach(function (container) {
            const key = container.getAttribute("data-designer-project-list");
            const projects = groups[key] || [];
            const isQueue = key.indexOf("queue-") === 0;
            const emptyTitle = isQueue ? "صف دعوت‌ها خالی است" : "هنوز پروژه فعالی ندارید";
            const emptyText = isQueue
                ? "دعوت‌نامه‌های جدید همکاری در این قسمت نمایش داده می‌شوند."
                : "پروژه‌هایی که دعوت آن‌ها را پذیرفته‌اید در این قسمت قرار می‌گیرند.";

            container.innerHTML = projects.length
                ? projects.map(projectCard).join("")
                : `<div class="designer-project-empty"><strong>${emptyTitle}</strong><p>${emptyText}</p></div>`;
        });

        document.querySelectorAll("[data-designer-count]").forEach(function (badge) {
            badge.textContent = String(queue.length + mine.length);
        });

        projectTransitionId = null;
    }

    async function loadProjects(force) {
        if (loadingProjects) return;
        if (projectResults.length && !force) {
            renderProjects();
            return;
        }

        loadingProjects = true;

        document.querySelectorAll("[data-designer-project-list]").forEach(function (container) {
            container.innerHTML = '<p class="designer-inline-loading">در حال دریافت پروژه‌ها...</p>';
        });

        try {
            const data = await request(API + "designer/invitations/");
            projectResults = Array.isArray(data.results) ? data.results : [];
            renderProjects();
        } catch (error) {
            document.querySelectorAll("[data-designer-project-list]").forEach(function (container) {
                container.innerHTML = '<div class="designer-empty-state"><p>' +
                    escapeHtml(error.message) + '</p><button type="button" data-reload-projects>تلاش مجدد</button></div>';
            });
        } finally {
            loadingProjects = false;
        }
    }

    let designerProjectModalPreviousFocus = null;

    function hasActiveDesignerUpload(modal) {
        return !!(modal && modal.querySelector(
            '[data-upload-form][data-uploading="true"]'
        ));
    }

    function openDesignerProjectModal(projectId) {
        const project = projectResults.find(function (item) {
            return Number(item.project_id) === Number(projectId);
        });
        const modal = document.querySelector("[data-designer-project-modal]");

        if (!project || !modal) {
            showNotice("اطلاعات پروژه یا پنجره جزئیات پیدا نشد.");
            return;
        }

        if (modal.classList.contains("is-open") && hasActiveDesignerUpload(modal)) {
            showNotice("تا پایان بارگذاری فایل‌ها، امکان تغییر پروژه وجود ندارد.");
            return;
        }

        const title = modal.querySelector("[data-designer-project-title]");
        const subtitle = modal.querySelector("[data-designer-project-subtitle]");
        const detail = modal.querySelector("[data-designer-project-detail]");
        const closeButton = modal.querySelector(".designer-project-modal__close");

        if (!detail) {
            showNotice("بخش جزئیات پروژه در پنجره پیدا نشد.");
            return;
        }

        designerProjectModalPreviousFocus = document.activeElement;
        modal.setAttribute("data-project-card", String(project.project_id));
        delete modal.dataset.invitationViewed;

        if (title) title.textContent = project.project_title || "پروژه بدون عنوان";
        if (subtitle) {
            subtitle.textContent = [
                project.project_location || "موقعیت ثبت نشده",
                statusLabel(project.project_status)
            ].join(" · ");
        }

        detail.innerHTML = projectDetailContent(project);
        modal.classList.add("is-open");
        modal.setAttribute("aria-hidden", "false");
        document.body.classList.add("designer-project-modal-open");

        activateTab(modal, "summary");

        if (closeButton) closeButton.focus();
    }

    function closeDesignerProjectModal() {
        const modal = document.querySelector("[data-designer-project-modal]");
        if (!modal || !modal.classList.contains("is-open")) return;

        if (hasActiveDesignerUpload(modal)) {
            showNotice("تا پایان بارگذاری فایل‌ها، امکان بستن پنجره وجود ندارد.");
            return;
        }

        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden", "true");
        modal.removeAttribute("data-project-card");
        document.body.classList.remove("designer-project-modal-open");

        if (designerProjectModalPreviousFocus &&
            typeof designerProjectModalPreviousFocus.focus === "function") {
            designerProjectModalPreviousFocus.focus();
        }
        designerProjectModalPreviousFocus = null;
    }

    function activateTab(card, tabName) {
        card.querySelectorAll("[data-project-tab]").forEach(function (button) {
            const active = button.getAttribute("data-project-tab") === tabName;
            button.classList.toggle("is-active", active);
            button.setAttribute("aria-selected", active ? "true" : "false");
        });

        card.querySelectorAll("[data-project-content]").forEach(function (panel) {
            const active = panel.getAttribute("data-project-content") === tabName;
            panel.classList.toggle("is-active", active);
            panel.hidden = !active;
        });

        const projectId = card.getAttribute("data-project-card");
        const project = projectResults.find(function (item) {
            return String(item.project_id) === String(projectId);
        });

        if (tabName === "members" && project && project.invitation_id &&
            (project.status === "pending" || project.status === "viewed") &&
            !card.dataset.invitationViewed) {
            card.dataset.invitationViewed = "1";
            request(API + "designer/invitations/" + project.invitation_id + "/view/", {
                method: "POST"
            }).then(function () {
                project.status = "viewed";
            }).catch(function () {});
        }

        if (tabName === "files") {
            loadProjectFiles(card, project);
        }
    }

    async function loadProjectFiles(card, project) {
        const host = card.querySelector("[data-project-files]");
        if (!host || host.dataset.loaded === "1") return;

        host.innerHTML = '<p class="designer-inline-loading">در حال دریافت فایل‌ها...</p>';

        try {
            const data = await request(API + project.project_id + "/files/");
            const roles = [
                { key: "customer", title: "مشتری", icon: "👤", accent: "customer" },
                { key: "consultant", title: "مشاور", icon: "✦", accent: "consultant" },
                { key: "workshop", title: "کارگاه", icon: "🏭", accent: "workshop" },
                { key: "designer", title: "طراح", icon: "◆", accent: "designer" },
                { key: "company", title: "FEEMAAS", icon: "⚙", accent: "company" }
            ];

            function extensionOf(file) {
                const source = file.file || file.url || file.title || file.name || "";
                const clean = String(source).split("?")[0].split("#")[0];
                const parts = clean.split(".");
                return parts.length > 1 ? parts.pop().toLowerCase() : "";
            }

            function kindOf(file, ext) {
                if (file.file_type === "image" ||
                    ["jpg", "jpeg", "png", "gif", "webp", "bmp", "svg"].includes(ext)) return "image";
                if (file.file_type === "design" ||
                    ["dwg", "dxf", "step", "stp", "iges", "igs", "skp", "obj", "fbx"].includes(ext)) return "design";
                if (file.file_type === "document" ||
                    ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv"].includes(ext)) return "document";
                return "other";
            }

            function kindLabel(kind, ext) {
                if (ext) return ext.toUpperCase();
                return ({ image: "تصویر", document: "سند", design: "فایل طراحی", other: "فایل" })[kind];
            }

            function kindIcon(kind) {
                return ({ image: "▧", document: "▤", design: "◇", other: "◆" })[kind];
            }

            let html = '<div class="designer-file-center">';
            html += '<div class="designer-file-center__head"><div><span>PROJECT FILE CENTER</span><h3>مرکز فایل‌های پروژه</h3><p>فایل‌ها بر اساس نقش اعضای پروژه تفکیک شده‌اند.</p></div></div>';
            html += '<div class="designer-file-role-grid">';

            roles.forEach(function (role) {
                const files = Array.isArray(data[role.key]) ? data[role.key] : [];
                html += '<section class="designer-file-role-card designer-file-role--' + role.accent + '">';
                html += '<header class="designer-file-role-card__head"><div class="designer-file-role-card__identity"><span class="designer-file-role-card__icon">' + role.icon + '</span><div><h4>فایل‌های ' + role.title + '</h4><small>' + (files.length ? files.length + ' فایل ثبت‌شده' : 'هنوز فایلی ثبت نشده') + '</small></div></div>';
                html += '<span class="designer-file-role-card__count">' + files.length + '</span></header>';

                if (!files.length) {
                    html += '<div class="designer-file-empty"><span>＋</span><p>فایلی در این بخش وجود ندارد.</p></div>';
                } else {
                    html += '<div class="designer-file-grid">';
                    files.forEach(function (file) {
                        const url = file.file || file.url || "";
                        const title = file.title || file.name || file.specification_title || "فایل پروژه";
                        const ext = extensionOf(file);
                        const kind = kindOf(file, ext);
                        const label = kindLabel(kind, ext);
                        const description = file.description || "";
                        const source = file.source === "standardization"
                            ? "استانداردسازی مشاور"
                            : (file.version ? "نسخه " + file.version : "فایل پروژه");

                        html += '<article class="designer-file-card designer-file-card--' + kind + '">';
                        html += '<div class="designer-file-card__visual">';
                        if (kind === "image" && url) {
                            html += '<img src="' + escapeHtml(url) + '" alt="' + escapeHtml(title) + '" loading="lazy">';
                        } else {
                            html += '<span>' + kindIcon(kind) + '</span>';
                        }
                        html += '<b>' + escapeHtml(label) + '</b></div>';
                        html += '<div class="designer-file-card__content"><strong title="' + escapeHtml(title) + '">' + escapeHtml(title) + '</strong>';
                        html += '<small>' + escapeHtml(description || source) + '</small>';
                        html += '<span class="designer-file-card__meta">' + escapeHtml(label) + ' · ' + escapeHtml(source) + '</span></div>';
                        html += '<div class="designer-file-card__actions">';
                        if (url) {
                            html += '<button type="button" class="designer-file-preview" data-preview-file="' + escapeHtml(url) +
                                '" data-preview-title="' + escapeHtml(title) + '" data-preview-kind="' + kind +
                                '" data-preview-extension="' + escapeHtml(ext) + '" aria-label="پیش‌نمایش فایل" title="پیش‌نمایش فایل"><span aria-hidden="true">◉</span></button>';
                        }
                        if (role.key === "designer" && file.id) {
                            html += '<button type="button" class="designer-file-delete" data-delete-file="' + Number(file.id) + '" aria-label="حذف فایل طراحی" title="حذف فایل"><span aria-hidden="true">×</span></button>';
                        }
                        html += '</div></article>';
                    });
                    html += '</div>';
                }
                html += '</section>';
            });

            html += '</div></div>';
            host.innerHTML = html;
            host.dataset.loaded = "1";
        } catch (error) {
            host.innerHTML = '<p class="designer-access-note">' +
                escapeHtml(error.message) + '</p><button type="button" data-reload-files>تلاش مجدد</button>';
        }
    }

    function openFilePreview(rawUrl, title, kind, extension) {
        const modal = document.querySelector("[data-file-preview]");
        const body = modal && modal.querySelector("[data-file-preview-body]");
        if (!modal || !body) return;

        let fileUrl;
        try {
            fileUrl = new URL(rawUrl, window.location.origin);
        } catch (error) {
            showNotice("نشانی فایل معتبر نیست.");
            return;
        }

        if (!["http:", "https:"].includes(fileUrl.protocol)) {
            showNotice("نوع نشانی فایل برای پیش‌نمایش مجاز نیست.");
            return;
        }

        const path = fileUrl.pathname.toLowerCase();
        const ext = (extension || path.split(".").pop() || "").toLowerCase();
        const isImage = kind === "image" || /\.(png|jpe?g|gif|webp|svg|bmp)$/.test(path);
        const isPdf = ext === "pdf" || /\.pdf$/.test(path);
        const safeUrl = escapeHtml(fileUrl.href);
        const safeTitle = escapeHtml(title || "پیش‌نمایش فایل");
        const titleNode = modal.querySelector("[data-file-preview-title]");
        const download = modal.querySelector("[data-file-preview-download]");

        if (titleNode) titleNode.textContent = title || "پیش‌نمایش فایل";
        if (download) {
            download.href = fileUrl.href;
            download.setAttribute("download", title || "project-file");
            download.hidden = false;
        }

        if (isImage) {
            body.innerHTML = '<img class="designer-preview-image" src="' + safeUrl + '" alt="' + safeTitle + '">';
        } else if (isPdf) {
            body.innerHTML = '<iframe class="designer-preview-frame" src="' + safeUrl + '" title="' + safeTitle + '"></iframe>';
        } else {
            body.innerHTML = '<div class="designer-preview-fallback"><span>📎</span><p>پیش‌نمایش این نوع فایل در مرورگر پشتیبانی نمی‌شود.</p><a href="' +
                safeUrl + '" download>دریافت فایل</a></div>';
        }

        if (typeof modal.showModal === "function") {
            if (!modal.open) modal.showModal();
        } else {
            modal.setAttribute("open", "");
        }
    }

    function closeFilePreview() {
        const modal = document.querySelector("[data-file-preview]");
        if (!modal) return;
        if (typeof modal.close === "function" && modal.open) modal.close();
        else modal.removeAttribute("open");

        const body = modal.querySelector("[data-file-preview-body]");
        if (body) body.innerHTML = "";
    }

    function uploadDesignerFile(projectId, file, onProgress) {
        return new Promise(function (resolve, reject) {
            const formData = new FormData();
            formData.append("file", file);
            formData.append("file_type", "design");

            const xhr = new XMLHttpRequest();
            xhr.open("POST", API + projectId + "/attachments/", true);
            xhr.withCredentials = true;

            const token = csrfToken();
            if (token) xhr.setRequestHeader("X-CSRFToken", token);

            xhr.upload.addEventListener("progress", function (event) {
                if (!event.lengthComputable || typeof onProgress !== "function") return;
                const percent = Math.round((event.loaded / event.total) * 100);
                onProgress(percent);
            });

            xhr.addEventListener("load", function () {
                let data = {};
                try {
                    data = xhr.responseText ? JSON.parse(xhr.responseText) : {};
                } catch (error) {
                    data = {};
                }

                if (xhr.status >= 200 && xhr.status < 300) {
                    resolve(data);
                    return;
                }

                reject(new Error(
                    data.detail || data.error || data.message ||
                    "بارگذاری فایل با خطا مواجه شد."
                ));
            });

            xhr.addEventListener("error", function () {
                reject(new Error("ارتباط هنگام بارگذاری فایل قطع شد."));
            });

            xhr.addEventListener("abort", function () {
                reject(new Error("بارگذاری فایل لغو شد."));
            });

            xhr.send(formData);
        });
    }

    function formatUploadFileSize(bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
        return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    }

    function renderUploadQueue(form) {
        const host = form.querySelector("[data-upload-queue]");
        if (!host) return;

        const queue = form.__designerUploadQueue || [];
        if (!queue.length) {
            host.innerHTML = '<p class="designer-upload-queue__empty">هنوز فایلی به صف اضافه نشده است.</p>';
            return;
        }

        host.innerHTML = queue.map(function (item) {
            const labels = {
                queued: "در صف انتظار",
                uploading: "در حال بارگذاری",
                completed: "تکمیل شد",
                failed: "ناموفق"
            };
            const progress = Math.max(0, Math.min(100, Number(item.progress) || 0));
            const removable = item.status === "queued" || item.status === "failed";
            return `
                <div class="designer-upload-queue__item is-${item.status}" data-upload-item="${item.id}">
                    <div class="designer-upload-queue__file">
                        <strong>${escapeHtml(item.file.name)}</strong>
                        <span>${formatUploadFileSize(item.file.size)} · ${labels[item.status]}</span>
                    </div>
                    <div class="designer-upload-queue__progress" role="progressbar"
                         aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}">
                        <span style="width:${progress}%"></span>
                    </div>
                    ${item.error ? `<small class="designer-upload-queue__error">${escapeHtml(item.error)}</small>` : ""}
                    ${removable ? `<button type="button" data-upload-remove="${item.id}">حذف</button>` : ""}
                    ${item.status === "failed" ? `<button type="button" data-upload-retry="${item.id}">تلاش مجدد</button>` : ""}
                </div>
            `;
        }).join("");
    }

    function appendUploadFiles(form, files) {
        const incoming = Array.from(files || []);
        if (!incoming.length) return;

        if (!form.__designerUploadQueue) {
            form.__designerUploadQueue = [];
        }

        incoming.forEach(function (file) {
            form.__designerUploadQueue.push({
                id: ++uploadQueueSequence,
                file: file,
                status: "queued",
                progress: 0,
                error: ""
            });
        });

        const label = form.querySelector("[data-upload-file-name]");
        if (label) {
            const total = form.__designerUploadQueue.length;
            label.textContent = incoming.length + " فایل جدید اضافه شد؛ مجموع صف: " + total + " فایل";
        }

        renderUploadQueue(form);
    }

    async function handleUpload(card, form) {
        const projectId = card.getAttribute("data-project-card");
        const queue = form.__designerUploadQueue || [];
        const submitButton = form.querySelector('button[type="submit"]');
        const dropzone = form.querySelector("[data-upload-dropzone]");

        if (form.dataset.uploading === "true") return;

        if (!queue.some(function (item) { return item.status === "queued"; })) {
            showNotice("ابتدا فایل‌ها را به صف اضافه کنید یا برای فایل ناموفق تلاش مجدد را بزنید.");
            return;
        }

        form.dataset.uploading = "true";
        if (submitButton) submitButton.disabled = true;
        if (dropzone) dropzone.classList.remove("is-dragover");

        let uploadedCount = 0;
        let failedCount = 0;

        try {
            while (true) {
                const item = queue.find(function (entry) {
                    return entry.status === "queued";
                });
                if (!item) break;

                item.status = "uploading";
                item.progress = 0;
                item.error = "";
                renderUploadQueue(form);

                try {
                    await uploadDesignerFile(projectId, item.file, function (percent) {
                        item.progress = percent;
                        renderUploadQueue(form);
                    });
                    item.status = "completed";
                    item.progress = 100;
                    uploadedCount += 1;
                } catch (error) {
                    item.status = "failed";
                    item.error = error.message || "بارگذاری ناموفق بود.";
                    failedCount += 1;
                }

                renderUploadQueue(form);
            }

            if (uploadedCount > 0) {
                const project = projectResults.find(function (entry) {
                    return String(entry.project_id) === String(projectId);
                });
                const fileHost = card.querySelector("[data-project-files]");
                if (fileHost) {
                    fileHost.dataset.loaded = "";
                    await loadProjectFiles(card, project);
                }
            }

            if (failedCount > 0) {
                showNotice(uploadedCount + " فایل بارگذاری شد؛ " + failedCount + " فایل ناموفق ماند. می‌توانید برای فایل‌های ناموفق تلاش مجدد کنید.");
            } else if (uploadedCount > 0) {
                showNotice(uploadedCount + " فایل با موفقیت بارگذاری شد.");
            }
        } finally {
            form.dataset.uploading = "false";
            if (submitButton) submitButton.disabled = false;
            renderUploadQueue(form);
        }
    }

    async function handleInvitation(card, button) {
        const action = button.getAttribute("data-invitation-action");
        const invitationId = Number(button.getAttribute("data-invitation-id"));
        const projectId = Number(card.getAttribute("data-project-card"));

        if (!invitationId) {
            showNotice("شناسه دعوت معتبر نیست.");
            return;
        }

        const confirmText = action === "accept"
            ? "آیا از پذیرش دعوت همکاری مطمئن هستید؟"
            : "آیا از رد دعوت همکاری مطمئن هستید؟";

        if (!window.confirm(confirmText)) return;

        const actionButtons = Array.from(
            card.querySelectorAll("[data-invitation-action]")
        );

        actionButtons.forEach(function (item) {
            item.disabled = true;
            item.setAttribute("aria-disabled", "true");
        });

        button.dataset.originalText = button.textContent;
        button.classList.add("is-processing");
        button.setAttribute("aria-busy", "true");
        button.textContent = action === "accept"
            ? "در حال ثبت پذیرش..."
            : "در حال ثبت پاسخ...";

        try {
            await request(API + "designer/invitations/" + invitationId + "/" + action + "/", {
                method: "POST"
            });

            if (action === "accept") {
                projectTransitionId = projectId;
            }

            closeDesignerProjectModal();
            await loadProjects(true);

            showNotice(action === "accept"
                ? "دعوت با موفقیت پذیرفته شد؛ پروژه به فهرست پروژه‌های شما اضافه شد."
                : "دعوت با موفقیت رد شد.");
        } catch (error) {
            projectTransitionId = null;

            actionButtons.forEach(function (item) {
                item.disabled = false;
                item.removeAttribute("aria-disabled");
            });

            button.classList.remove("is-processing");
            button.removeAttribute("aria-busy");
            button.textContent = button.dataset.originalText || (
                action === "accept" ? "پذیرش دعوت" : "رد دعوت"
            );

            showNotice(error.message || "ثبت پاسخ دعوت انجام نشد.");
        }
    }

    async function handleDeleteFile(card, button) {
        const fileId = Number(button.getAttribute("data-delete-file"));
        const projectId = Number(card.getAttribute("data-project-card"));

        if (!fileId || !window.confirm("فایل طراحی حذف شود؟")) return;

        button.disabled = true;

        try {
            await request(
                API + projectId + "/attachments/" + fileId + "/designer-delete/",
                { method: "DELETE" }
            );

            showNotice("فایل حذف شد.");

            const host = card.querySelector("[data-project-files]");
            if (host) host.dataset.loaded = "";

            await loadProjectFiles(card, projectResults.find(function (item) {
                return Number(item.project_id) === projectId;
            }));
        } catch (error) {
            button.disabled = false;
            showNotice(error.message);
        }
    }

    function openChat(card) {
        const projectId = Number(card.getAttribute("data-project-card"));
        const host = card.querySelector("[data-project-chat-host]");

        if (!host || !window.ProjectChat || typeof window.ProjectChat.mount !== "function") {
            showNotice("ماژول گفتگو بارگذاری نشده است.");
            return;
        }

        host.hidden = false;

        window.ProjectChat.mount({
            projectId: projectId,
            container: host
        }).then(function (result) {
            if (result === false) {
                showNotice("گفتگو برای این پروژه در دسترس نیست.");
            }
        }).catch(function () {
            showNotice("امکان بازکردن گفتگوی پروژه وجود ندارد.");
        });
    }

    document.addEventListener("click", function (event) {
        const nav = event.target.closest("[data-designer-view]");
        if (nav) {
            event.preventDefault();
            const name = nav.getAttribute("data-designer-view");
            showSection(name);
            if (name === "dashboard" || name === "projects") loadProjects(false);
            return;
        }

        const go = event.target.closest("[data-designer-go]");
        if (go) {
            event.preventDefault();
            const name = go.getAttribute("data-designer-go");
            showSection(name);
            if (name === "dashboard" || name === "projects") loadProjects(false);
            return;
        }

        const openProjectButton = event.target.closest("[data-open-project]");
        if (openProjectButton) {
            openDesignerProjectModal(openProjectButton.getAttribute("data-open-project"));
            return;
        }

        if (event.target.closest("[data-close-designer-project-modal]")) {
            closeDesignerProjectModal();
            return;
        }

        const tab = event.target.closest("[data-project-tab]");
        if (tab) {
            const card = tab.closest("[data-project-card]");
            if (card && !tab.disabled) {
                activateTab(card, tab.getAttribute("data-project-tab"));
            }
            return;
        }

        const removeUploadButton = event.target.closest("[data-upload-remove]");
        if (removeUploadButton) {
            const form = removeUploadButton.closest("[data-upload-form]");
            const itemId = Number(removeUploadButton.getAttribute("data-upload-remove"));
            if (form && Array.isArray(form.__designerUploadQueue)) {
                form.__designerUploadQueue = form.__designerUploadQueue.filter(function (item) {
                    return item.id !== itemId || item.status === "uploading" || item.status === "completed";
                });
                renderUploadQueue(form);
            }
            return;
        }

        const retryUploadButton = event.target.closest("[data-upload-retry]");
        if (retryUploadButton) {
            const form = retryUploadButton.closest("[data-upload-form]");
            const card = form && form.closest("[data-project-card]");
            const itemId = Number(retryUploadButton.getAttribute("data-upload-retry"));
            const item = form && (form.__designerUploadQueue || []).find(function (entry) {
                return entry.id === itemId;
            });
            if (item && item.status === "failed") {
                item.status = "queued";
                item.progress = 0;
                item.error = "";
                renderUploadQueue(form);
                if (card) handleUpload(card, form);
            }
            return;
        }

        const invitationButton = event.target.closest("[data-invitation-action]");
        if (invitationButton) {
            const card = invitationButton.closest("[data-project-card]");
            if (card) handleInvitation(card, invitationButton);
            return;
        }

        const chatButton = event.target.closest("[data-open-project-chat]");
        if (chatButton) {
            const card = chatButton.closest("[data-project-card]");
            if (card) openChat(card);
            return;
        }

        const previewButton = event.target.closest("[data-preview-file]");
        if (previewButton) {
            openFilePreview(
                previewButton.getAttribute("data-preview-file"),
                previewButton.getAttribute("data-preview-title"),
                previewButton.getAttribute("data-preview-kind"),
                previewButton.getAttribute("data-preview-extension")
            );
            return;
        }

        if (event.target.closest("[data-close-file-preview]")) {
            closeFilePreview();
            return;
        }

        const previewDialog = event.target.closest("[data-file-preview]");
        if (previewDialog && event.target === previewDialog) {
            closeFilePreview();
            return;
        }

        const deleteButton = event.target.closest("[data-delete-file]");
        if (deleteButton) {
            const card = deleteButton.closest("[data-project-card]");
            if (card) handleDeleteFile(card, deleteButton);
            return;
        }

        if (event.target.closest("[data-reload-projects]")) {
            loadProjects(true);
            return;
        }

        if (event.target.closest("[data-reload-files]")) {
            const card = event.target.closest("[data-project-card]");
            const host = card && card.querySelector("[data-project-files]");
            if (host) host.dataset.loaded = "";
            if (card) {
                loadProjectFiles(card, projectResults.find(function (item) {
                    return String(item.project_id) === card.getAttribute("data-project-card");
                }));
            }
        }
    });

    document.addEventListener("keydown", function (event) {
        if (event.key !== "Escape") return;
        closeFilePreview();
        closeDesignerProjectModal();
    });

    document.addEventListener("change", function (event) {
        const input = event.target;
        if (!input.matches('[data-upload-form] input[type="file"]')) return;

        const form = input.closest("[data-upload-form]");
        if (!form) return;

        appendUploadFiles(form, input.files);
        input.value = "";
    });

    document.addEventListener("dragover", function (event) {
        const dropzone = event.target.closest("[data-upload-dropzone]");
        if (!dropzone) return;
        event.preventDefault();
        dropzone.classList.add("is-dragover");
    });

    document.addEventListener("dragleave", function (event) {
        const dropzone = event.target.closest("[data-upload-dropzone]");
        if (!dropzone) return;
        if (event.relatedTarget && dropzone.contains(event.relatedTarget)) return;
        dropzone.classList.remove("is-dragover");
    });

    document.addEventListener("drop", function (event) {
        const dropzone = event.target.closest("[data-upload-dropzone]");
        if (!dropzone) return;

        event.preventDefault();
        dropzone.classList.remove("is-dragover");

        const form = dropzone.closest("[data-upload-form]");
        const files = event.dataTransfer && event.dataTransfer.files;
        if (!form || !files || !files.length) return;

        appendUploadFiles(form, files);
    });

    document.addEventListener("submit", function (event) {
        const form = event.target.closest("[data-upload-form]");
        if (!form) return;

        event.preventDefault();
        const card = form.closest("[data-project-card]");
        if (card) handleUpload(card, form);
    });

    document.querySelectorAll('[data-designer-action="new-design"]').forEach(function (button) {
        button.addEventListener("click", function () {
            showNotice("برای ایجاد طرح، ابتدا یک پروژه فعال را از بخش پروژه‌ها انتخاب کنید.");
        });
    });

    showSection("dashboard");
    loadProjects(false);
})();
