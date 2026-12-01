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
        files: "آرشیو فایل‌ها"
    };

    let projectResults = [];
    let loadingProjects = false;
    let toastTimer = null;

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

    function projectCard(project) {
        const accepted = project.status === "accepted" ||
            project.participation_status === "active";

        const requestDescription = project.request_description
            ? '<div class="designer-project-request"><strong>توضیحات دعوت</strong><p>' +
                escapeHtml(project.request_description) + '</p></div>'
            : "";

        return `
            <article class="designer-project-card" data-project-card="${Number(project.project_id)}">
                <header class="designer-project-card__header">
                    <div>
                        <span class="designer-project-card__eyebrow">پروژه مشتری</span>
                        <h3>${escapeHtml(project.project_title || "پروژه بدون عنوان")}</h3>
                    </div>
                    <span class="designer-project-status ${accepted ? "is-accepted" : "is-pending"}">
                        ${escapeHtml(statusLabel(project.status))}
                    </span>
                </header>

                <nav class="designer-project-tabs" aria-label="بخش‌های پروژه">
                    <button type="button" class="is-active" data-project-tab="summary">خلاصه</button>
                    <button type="button" data-project-tab="files">فایل‌ها</button>
                    <button type="button" data-project-tab="chat" ${accepted ? "" : "disabled"}>گفتگو</button>
                    <button type="button" data-project-tab="members">اعضای پروژه</button>
                </nav>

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
                        <form data-upload-form>
                            <label>عنوان فایل طراحی
                                <input type="text" name="title" maxlength="255" placeholder="مثلاً طرح اولیه">
                            </label>
                            <label>انتخاب فایل
                                <input type="file" name="file" required>
                            </label>
                            <button type="submit">بارگذاری فایل طراحی</button>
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
            </article>
        `;
    }

    function renderProjects() {
        document.querySelectorAll("[data-designer-project-list]").forEach(function (container) {
            if (!projectResults.length) {
                container.innerHTML = `
                    <div class="designer-empty-state">
                        <h3>هنوز پروژه‌ای برای شما ثبت نشده است</h3>
                        <p>پس از ارسال دعوت‌نامه یا فعال‌شدن همکاری، پروژه‌ها در این قسمت نمایش داده می‌شوند.</p>
                    </div>`;
                return;
            }

            container.innerHTML = projectResults.map(projectCard).join("");
        });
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
                ["customer", "فایل‌های کارفرما"],
                ["consultant", "فایل‌های مشاور"],
                ["workshop", "فایل‌های کارگاه"],
                ["designer", "فایل‌های طراح"],
                ["company", "فایل‌های شرکت"]
            ];

            let html = "";

            roles.forEach(function (entry) {
                const files = Array.isArray(data[entry[0]]) ? data[entry[0]] : [];
                if (!files.length) return;

                html += '<div class="designer-file-group"><h4>' + entry[1] + '</h4><ul>';

                files.forEach(function (file) {
                    const url = file.file || file.url || "";
                    const title = file.title || file.name || "فایل پروژه";
                    html += '<li><div><strong>' + escapeHtml(title) + '</strong>' +
                        '<small>' + escapeHtml(file.description || "") + '</small></div>';

                    if (url) {
                        html += '<a href="' + escapeHtml(url) + '" target="_blank" rel="noopener">مشاهده / دریافت</a>';
                    }

                    if (entry[0] === "designer" && file.id) {
                        html += '<button type="button" class="designer-file-delete" data-delete-file="' +
                            Number(file.id) + '">حذف</button>';
                    }

                    html += '</li>';
                });

                html += '</ul></div>';
            });

            host.innerHTML = html || '<p class="designer-access-note">فایلی برای نمایش وجود ندارد.</p>';
            host.dataset.loaded = "1";
        } catch (error) {
            host.innerHTML = '<p class="designer-access-note">' +
                escapeHtml(error.message) + '</p><button type="button" data-reload-files>تلاش مجدد</button>';
        }
    }

    async function handleUpload(card, form) {
        const projectId = card.getAttribute("data-project-card");
        const formData = new FormData(form);
        const fileInput = form.querySelector('input[name="file"]');

        if (!fileInput || !fileInput.files.length) {
            showNotice("ابتدا فایل موردنظر را انتخاب کنید.");
            return;
        }

        formData.set("file_type", "design");

        try {
            await request(API + projectId + "/attachments/", {
                method: "POST",
                body: formData
            });

            showNotice("فایل طراحی با موفقیت بارگذاری شد.");
            form.reset();

            const fileHost = card.querySelector("[data-project-files]");
            if (fileHost) {
                fileHost.dataset.loaded = "";
                await loadProjectFiles(card, projectResults.find(function (item) {
                    return String(item.project_id) === String(projectId);
                }));
            }
        } catch (error) {
            showNotice(error.message);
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

        button.disabled = true;

        try {
            await request(API + "designer/invitations/" + invitationId + "/" + action + "/", {
                method: "POST"
            });

            showNotice(action === "accept"
                ? "دعوت پذیرفته شد؛ دسترسی‌های همکاری فعال می‌شوند."
                : "دعوت رد شد.");

            await loadProjects(true);
        } catch (error) {
            button.disabled = false;
            showNotice(error.message);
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

        const tab = event.target.closest("[data-project-tab]");
        if (tab) {
            const card = tab.closest("[data-project-card]");
            if (card && !tab.disabled) {
                activateTab(card, tab.getAttribute("data-project-tab"));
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
