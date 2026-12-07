(function () {
    "use strict";

    const API = "/api/member-pages/";
    const roots = document.querySelectorAll("[data-member-page-manager]");

    if (!roots.length) return;

    const labels = {
        website: "وب‌سایت",
        instagram: "اینستاگرام",
        linkedin: "لینکدین",
        telegram: "تلگرام",
        youtube: "یوتیوب",
        whatsapp: "واتساپ",
        other: "سایر"
    };

    const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;",
        '"': "&quot;", "'": "&#39;"
    })[char]);

    const size = bytes => {
        if (!bytes) return "نامشخص";
        if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " KB";
        return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    };

    async function request(url, options = {}) {
        const headers = new Headers(options.headers || {});
        headers.set("X-CSRFToken", getCookie("csrftoken"));

        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers
        });

        let data = {};
        try { data = await response.json(); } catch (_) {}

        if (!response.ok) {
            const detail = data.detail ||
                (data.errors && data.errors.join("، ")) ||
                data.message ||
                "خطا در ارتباط با سرور";
            throw new Error(detail);
        }
        return data;
    }

    function getCookie(name) {
        const item = document.cookie.split(";")
            .map(value => value.trim())
            .find(value => value.startsWith(name + "="));
        return item ? decodeURIComponent(item.slice(name.length + 1)) : "";
    }

    function notify(root, message, type = "success") {
        const box = root.querySelector("[data-mp-message]");
        if (!box) return;
        box.textContent = message;
        box.className = "mp-message is-" + type;
        box.hidden = false;
        box.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    function setBusy(root, busy) {
        root.classList.toggle("is-loading", busy);
        root.querySelectorAll("button").forEach(button => {
            button.disabled = busy || button.dataset.locked === "true";
        });
    }

    function renderShell(root) {
        if (root._memberPageModal) {
            root._memberPageModal.remove();
            root._memberPageModal = null;
        }
        root.innerHTML = `
            <div class="mp-manager">
                <div class="mp-message" data-mp-message hidden></div>
                <div class="mp-loading">در حال دریافت اطلاعات صفحه اختصاصی...</div>
            </div>`;
    }

    function render(root, state) {
        const { page, files, links } = state;
        const exists = Boolean(page);
        const published = page?.status === "published";
        const disabled = page?.status === "disabled";
        const locked = published;

        const fileCard = (kind, title, file, accept) => `
            <article class="mp-file-card">
                <div class="mp-file-icon">${kind === "resume" ? "PDF" : kind === "logo" ? "◎" : "▧"}</div>
                <div class="mp-file-info">
                    <strong>${title}</strong>
                    <span>${file ? esc(file.name) + " · " + size(file.size_bytes) : "هنوز فایلی انتخاب نشده است"}</span>
                </div>
                ${file ? `<button type="button" class="mp-button mp-button-light" data-preview-file="${kind}" data-content-type="${esc(file.content_type || (kind === "resume" ? "application/pdf" : "image/jpeg"))}">مشاهده</button><button type="button" class="mp-button mp-button-light" data-delete-file="${kind}" ${locked ? "disabled" : ""}>حذف</button>` : ""}
                <label class="mp-button mp-button-light mp-upload-label ${locked ? "is-disabled" : ""}">
                    انتخاب فایل
                    <input type="file" data-upload-file="${kind}" accept="${accept}" ${locked ? "disabled" : ""} hidden>
                </label>
            </article>`;

        root.innerHTML = `
        <div class="mp-manager">
            <div class="mp-message" data-mp-message hidden></div>

            <header class="mp-header">
                <div>
                    <span class="mp-eyebrow">FEENET · PROFESSIONAL IDENTITY</span>
                    <h2>مدیریت صفحه اختصاصی</h2>
                    <p>صفحه حرفه‌ای خود را بسازید، تکمیل کنید و با دیگران به اشتراک بگذارید.</p>
                </div>
                <span class="mp-status ${published ? "is-published" : disabled ? "is-disabled" : "is-draft"}">
                    ${published ? "منتشرشده" : disabled ? "غیرفعال" : exists ? "پیش‌نویس" : "ایجاد نشده"}
                </span>
            </header>

            <section class="mp-public-card">
                <div class="mp-public-symbol">↗</div>
                <div class="mp-public-copy">
                    <strong>نشانی عمومی صفحه شما</strong>
                    <span>${published && page?.public_url ? esc(location.origin + page.public_url) : exists ? "نشانی عمومی پس از انتشار صفحه در دسترس خواهد بود." : "پس از ایجاد و انتشار صفحه، نشانی شما نمایش داده می‌شود."}</span>
                </div>
                ${published && page?.public_url ? `<button type="button" class="mp-button mp-button-light" data-copy-url>کپی نشانی</button>` : ""}
                ${published && page?.public_url ? `<a class="mp-button mp-button-primary" href="${esc(page.public_url)}" target="_blank" rel="noopener">مشاهده صفحه ↗</a>` : ""}
            </section>

            ${published ? `
                <div class="mp-notice">
                    صفحه شما منتشر شده است. برای ویرایش اطلاعات یا فایل‌ها ابتدا آن را موقتاً غیرفعال کنید.
                </div>` : ""}

            <form class="mp-form" data-page-form>
                <section class="mp-panel">
                    <div class="mp-section-heading">
                        <div><span>01</span><div><h3>هویت حرفه‌ای</h3><p>اطلاعات اصلی صفحه عمومی شما</p></div></div>
                    </div>

                    <div class="mp-fields">
                        <label class="mp-field">
                            <span>نشانی صفحه (انگلیسی) *</span>
                            <div class="mp-slug-input"><span>${esc(location.host)}/</span>
                                <input name="slug" maxlength="80" required pattern="[a-zA-Z0-9][a-zA-Z0-9-]*"
                                    placeholder="your-name" value="${esc(page?.slug || "")}" ${locked ? "disabled" : ""}>
                            </div>
                            <small>فقط حروف انگلیسی، عدد و خط تیره؛ بدون فاصله</small>
                        </label>

                        <label class="mp-field">
                            <span>نام نمایشی *</span>
                            <input name="display_name" maxlength="160" value="${esc(page?.display_name || "")}"
                                placeholder="نام یا نام مجموعه" ${locked ? "disabled" : ""}>
                        </label>

                        <label class="mp-field mp-field-wide">
                            <span>عنوان حرفه‌ای</span>
                            <input name="headline" maxlength="200" value="${esc(page?.headline || "")}"
                                placeholder="مثلاً: طراح معماری و متخصص طراحی داخلی" ${locked ? "disabled" : ""}>
                        </label>

                        <label class="mp-field mp-field-wide">
                            <span>معرفی و درباره من</span>
                            <textarea name="intro" rows="6" placeholder="درباره تخصص، تجربه و خدمات خود بنویسید..."
                                ${locked ? "disabled" : ""}>${esc(page?.intro || "")}</textarea>
                        </label>
                    </div>
                </section>

                <section class="mp-panel">
                    <div class="mp-section-heading">
                        <div><span>02</span><div><h3>تنظیمات موتور جست‌وجو</h3><p>اطلاعات نمایشی در نتایج جست‌وجو</p></div></div>
                    </div>
                    <div class="mp-fields">
                        <label class="mp-field mp-field-wide">
                            <span>عنوان SEO</span>
                            <input name="seo_title" maxlength="160" value="${esc(page?.seo_title || "")}"
                                placeholder="عنوان صفحه در موتورهای جست‌وجو" ${locked ? "disabled" : ""}>
                        </label>
                        <label class="mp-field mp-field-wide">
                            <span>توضیحات SEO</span>
                            <textarea name="seo_description" rows="3" maxlength="320"
                                placeholder="توضیح کوتاه درباره صفحه شما"
                                ${locked ? "disabled" : ""}>${esc(page?.seo_description || "")}</textarea>
                        </label>
                    </div>
                </section>

                <section class="mp-panel">
                    <div class="mp-section-heading">
                        <div><span>03</span><div><h3>HTML و CSS سفارشی</h3><p>امکان شخصی‌سازی محتوای صفحه با کدنویسی</p></div></div>
                    </div>
                    <div class="mp-fields">
                        <label class="mp-field mp-field-wide">
                            <span><input type="checkbox" name="html_enabled"
                                ${page?.html_enabled ? "checked" : ""} ${locked ? "disabled" : ""}>
                                فعال‌سازی HTML سفارشی</span>
                            <textarea name="html_content" rows="10" spellcheck="false"
                                placeholder="<section><h2>عنوان بخش</h2><p>متن دلخواه شما</p></section>"
                                ${locked ? "disabled" : ""}>${esc(page?.html_content || "")}</textarea>
                            <small>تگ‌ها و ویژگی‌های ناامن هنگام ذخیره‌سازی حذف می‌شوند.</small>
                        </label>
                        <label class="mp-field mp-field-wide">
                            <span><input type="checkbox" name="css_enabled"
                                ${page?.css_enabled ? "checked" : ""} ${locked ? "disabled" : ""}>
                                فعال‌سازی CSS سفارشی</span>
                            <textarea name="css_content" rows="8" spellcheck="false"
                                placeholder="color: #333;\nfont-size: 18px;\ntext-align: center;"
                                ${locked ? "disabled" : ""}>${esc(page?.css_content || "")}</textarea>
                            <small>فقط ویژگی‌های CSS مجاز؛ بدون selector، آدرس URL یا قوانین سراسری.</small>
                        </label>
                    </div>
                </section>

                <div class="mp-form-actions">
                    <button class="mp-button mp-button-primary" type="submit" ${locked ? "disabled" : ""}>
                        ذخیره پیش‌نویس
                    </button>
                    ${exists && !published ? `<button class="mp-button mp-button-light" type="button" data-preview>پیش‌نمایش</button>` : ""}
                </div>
            </form>

            <section class="mp-panel">
                <div class="mp-section-heading">
                    <div><span>04</span><div><h3>تصویر و فایل‌های حرفه‌ای</h3><p>لوگو، رزومه و نمونه‌کارها</p></div></div>
                </div>
                ${!exists ? `<p class="mp-muted">برای بارگذاری فایل ابتدا اطلاعات اصلی صفحه را ذخیره کنید.</p>` : `
                    <div class="mp-file-list">
                        ${fileCard("logo", "لوگو یا تصویر پروفایل", files.logo, ".jpg,.jpeg,.png,.webp")}
                        ${fileCard("resume", "رزومه حرفه‌ای", files.resume, ".pdf")}
                    </div>
                    <div class="mp-assets-heading">
                        <div><strong>فایل‌های نمونه‌کار و ضمیمه</strong><span>${files.assets.length} از ${files.max_asset_count || 10} فایل</span></div>
                        <label class="mp-button mp-button-light ${locked || files.assets.length >= (files.max_asset_count || 10) ? "is-disabled" : ""}">
                            افزودن فایل
                            <input type="file" data-upload-file="asset" accept=".jpg,.jpeg,.png,.webp,.gif,.pdf"
                                ${locked || files.assets.length >= (files.max_asset_count || 10) ? "disabled" : ""} hidden>
                        </label>
                    </div>
                    <div class="mp-asset-list">
                        ${files.assets.length ? files.assets.map(file => `
                            <div class="mp-asset-item">
                                <span>▧</span>
                                <div>
                                    <strong>${esc(file.name)}</strong>
                                    <small>${size(file.size_bytes)}</small>
                                    ${file.public_url
                                        ? `<small class="mp-asset-url">${esc(location.origin + file.public_url)}</small>`
                                        : `<small class="mp-asset-url-unavailable">نشانی عمومی پس از انتشار صفحه در دسترس خواهد بود.</small>`}
                                </div>
                                <div class="mp-asset-actions">
                                    <button type="button" data-preview-asset="${file.id}" data-content-type="${esc(file.content_type || "")}">مشاهده</button>
                                    ${file.public_url ? `<button type="button" data-copy-asset-url="${esc(file.id)}">کپی URL</button>` : ""}
                                    <button type="button" data-delete-asset="${file.id}" ${locked ? "disabled" : ""}>حذف</button>
                                </div>
                            </div>`).join("") : `<p class="mp-muted">هنوز فایلی اضافه نشده است.</p>`}
                    </div>
                `}
            </section>

            <section class="mp-panel">
                <div class="mp-section-heading">
                    <div><span>05</span><div><h3>راه‌های ارتباطی</h3><p>لینک وب‌سایت و شبکه‌های اجتماعی</p></div></div>
                </div>
                ${!exists ? `<p class="mp-muted">ابتدا صفحه را ذخیره کنید.</p>` : `
                    <div class="mp-link-list">
                        ${links.length ? links.map(link => `
                            <details class="mp-link-item">
                                <summary><span class="mp-link-type">${esc(labels[link.link_type] || "لینک")}</span>
                                    <strong>${esc(link.title)}</strong>
                                    <span class="mp-link-state">${link.is_enabled ? "فعال" : "غیرفعال"}</span>
                                </summary>
                                <form data-link-form="${link.id}" class="mp-link-edit">
                                    <label>عنوان<input name="title" maxlength="100" value="${esc(link.title)}" required ${locked ? "disabled" : ""}></label>
                                    <label>نشانی URL<input name="url" type="url" value="${esc(link.url)}" required ${locked ? "disabled" : ""}></label>
                                    <label>نوع لینک<select name="link_type" ${locked ? "disabled" : ""}>
                                        ${Object.entries(labels).map(([key, value]) => `<option value="${key}" ${link.link_type === key ? "selected" : ""}>${value}</option>`).join("")}
                                    </select></label>
                                    <label class="mp-check"><input type="checkbox" name="is_enabled" ${link.is_enabled ? "checked" : ""} ${locked ? "disabled" : ""}> نمایش در صفحه عمومی</label>
                                    <div class="mp-inline-actions">
                                        <button class="mp-button mp-button-primary" type="submit" ${locked ? "disabled" : ""}>ذخیره تغییرات</button>
                                        <button class="mp-button mp-button-danger" type="button" data-delete-link="${link.id}" ${locked ? "disabled" : ""}>حذف لینک</button>
                                    </div>
                                </form>
                            </details>`).join("") : `<p class="mp-muted">هنوز لینک ارتباطی ثبت نشده است.</p>`}
                    </div>
                    <form class="mp-add-link" data-add-link>
                        <h4>افزودن لینک جدید</h4>
                        <div class="mp-fields">
                            <label class="mp-field"><span>عنوان لینک</span><input name="title" required maxlength="100" placeholder="مثلاً وب‌سایت رسمی" ${locked ? "disabled" : ""}></label>
                            <label class="mp-field"><span>نوع لینک</span><select name="link_type" ${locked ? "disabled" : ""}>
                                ${Object.entries(labels).map(([key, value]) => `<option value="${key}">${value}</option>`).join("")}
                            </select></label>
                            <label class="mp-field mp-field-wide"><span>نشانی URL</span><input name="url" type="url" required placeholder="https://example.com" ${locked ? "disabled" : ""}></label>
                        </div>
                        <button class="mp-button mp-button-primary" type="submit" ${locked ? "disabled" : ""}>افزودن لینک</button>
                    </form>
                `}
            </section>

            <section class="mp-panel mp-preview-panel" data-preview-panel hidden>
                <div class="mp-section-heading"><div><span>05</span><div><h3>پیش‌نمایش صفحه</h3><p>نمایش تقریبی محتوای عمومی</p></div></div></div>
                <div class="mp-preview">
                    <div class="mp-preview-avatar">${esc((page?.display_name || "F").slice(0, 1))}</div>
                    <h2 data-preview-name>${esc(page?.display_name || "نام شما")}</h2>
                    <strong data-preview-headline>${esc(page?.headline || "")}</strong>
                    <p data-preview-intro>${esc(page?.intro || "")}</p>
                    <div class="mp-preview-links">${links.filter(item => item.is_enabled).map(item => `<span>${esc(item.title)}</span>`).join("")}</div>
                </div>
            </section>

            <section class="mp-publish-panel">
                <div>
                    <span class="mp-eyebrow">PUBLISH YOUR PROFILE</span>
                    <h3>${published ? "صفحه شما منتشر شده است" : "آماده معرفی حرفه‌ای خود هستید؟"}</h3>
                    <p>${published ? "برای ویرایش اطلاعات، صفحه را موقتاً غیرفعال کنید." : "پس از تکمیل اطلاعات و ذخیره آن‌ها، صفحه را منتشر کنید."}</p>
                </div>
                ${published
                    ? `<button type="button" class="mp-button mp-button-danger" data-disable-page>غیرفعال‌سازی موقت</button>`
                    : `<button type="button" class="mp-button mp-button-primary" data-publish-page ${!exists ? "disabled" : ""}>انتشار صفحه</button>`}
            </section>

            <div class="mp-file-modal" data-file-modal hidden role="dialog" aria-modal="true" aria-label="پیش‌نمایش فایل">
                <div class="mp-file-modal-backdrop" data-file-modal-close></div>
                <div class="mp-file-modal-content">
                    <button type="button" class="mp-file-modal-close" data-file-modal-close aria-label="بستن">×</button>
                    <img data-file-modal-image alt="پیش‌نمایش فایل" hidden>
                </div>
            </div>
        </div>`;

        const modal = root.querySelector("[data-file-modal]");
        if (modal) {
            modal.addEventListener("click", event => {
                if (!event.target.closest("[data-file-modal-close]")) return;
                modal.hidden = true;
                const image = modal.querySelector("[data-file-modal-image]");
                image.removeAttribute("src");
                image.hidden = true;
            });
            document.body.appendChild(modal);
            root._memberPageModal = modal;
        }

        state.root = root;
        root._memberPageState = state;
    }

    async function load(root) {
        renderShell(root);
        try {
            const result = await request(API);
            const page = result.page || null;
            let files = { logo: null, resume: null, assets: [], max_asset_count: 10 };
            let links = page?.links || [];

            if (page) {
                try { files = await request(API + "files/"); } catch (_) {}
                try {
                    const resultLinks = await request(API + "links/");
                    links = resultLinks.links || links;
                } catch (_) {}
            }

            render(root, { page, files, links });
        } catch (error) {
            root.innerHTML = `<div class="mp-manager"><div class="mp-message is-error">${esc(error.message)}</div><button class="mp-button mp-button-primary" data-reload>تلاش دوباره</button></div>`;
        }
    }

    async function savePage(root, form) {
        const state = root._memberPageState;
        const values = Object.fromEntries(new FormData(form).entries());
        const payload = {
            ...values,
            slug: values.slug.trim(),
            display_name: values.display_name.trim(),
            html_enabled: form.elements.html_enabled.checked,
            css_enabled: form.elements.css_enabled.checked,
            use_default_template: true
        };

        await request(API, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        notify(root, "اطلاعات صفحه با موفقیت ذخیره شد.");
        await load(root);
    }

    roots.forEach(root => {
        load(root);

        root.addEventListener("submit", async event => {
            const form = event.target;
            if (!form.matches("[data-page-form], [data-add-link], [data-link-form]")) return;
            event.preventDefault();
            setBusy(root, true);

            try {
                if (form.matches("[data-page-form]")) {
                    await savePage(root, form);
                } else {
                    const values = Object.fromEntries(new FormData(form).entries());
                    if (form.matches("[data-link-form]")) {
                        values.is_enabled = new FormData(form).has("is_enabled");
                        await request(API + "links/" + form.dataset.linkForm + "/", {
                            method: "PUT",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify(values)
                        });
                    } else {
                        await request(API + "links/", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify(values)
                        });
                    }
                    await load(root);
                    notify(root, "اطلاعات لینک ذخیره شد.");
                }
            } catch (error) {
                notify(root, error.message, "error");
            } finally {
                setBusy(root, false);
            }
        });

        root.addEventListener("change", async event => {
            const input = event.target;
            if (!input.matches("[data-upload-file]") || !input.files.length) return;

            const data = new FormData();
            data.append("kind", input.dataset.uploadFile);
            data.append("file", input.files[0]);

            setBusy(root, true);
            try {
                await request(API + "files/", { method: "POST", body: data });
                await load(root);
                notify(root, "فایل با موفقیت بارگذاری شد.");
            } catch (error) {
                notify(root, error.message, "error");
            } finally {
                setBusy(root, false);
            }
        });

        root.addEventListener("click", async event => {
            const modal = root._memberPageModal;
            const button = event.target.closest("button");
            if (!button) return;

            try {
                if (button.matches("[data-preview-file], [data-preview-asset]")) {
                    const kind = button.dataset.previewFile;
                    const assetId = button.dataset.previewAsset;
                    const previewUrl = assetId
                        ? API + "files/preview/assets/" + encodeURIComponent(assetId) + "/"
                        : API + "files/preview/" + encodeURIComponent(kind) + "/";
                    const contentType = button.dataset.contentType || "";

                    if (contentType === "application/pdf") {
                        window.open(previewUrl, "_blank", "noopener,noreferrer");
                    } else if (contentType.startsWith("image/")) {
                        const image = modal.querySelector("[data-file-modal-image]");
                        image.src = previewUrl;
                        image.hidden = false;
                        modal.hidden = false;
                    } else {
                        notify(root, "نوع این فایل برای پیش‌نمایش پشتیبانی نمی‌شود.", "error");
                    }
                    return;
                }

                if (button.matches("[data-reload]")) return load(root);

                if (button.matches("[data-copy-url]")) {
                    const publicUrl = root._memberPageState?.page?.public_url;
                    if (!publicUrl) {
                        notify(root, "نشانی عمومی صفحه در دسترس نیست.", "error");
                        return;
                    }
                    await navigator.clipboard.writeText(location.origin + publicUrl);
                    notify(root, "نشانی صفحه کپی شد.");
                    return;
                }

                if (button.matches("[data-copy-asset-url]")) {
                    const asset = root._memberPageState?.files?.assets?.find(
                        file => String(file.id) === String(button.dataset.copyAssetUrl)
                    );
                    if (!asset?.public_url) {
                        notify(root, "نشانی عمومی این فایل در دسترس نیست.", "error");
                        return;
                    }
                    await navigator.clipboard.writeText(location.origin + asset.public_url);
                    notify(root, "نشانی عمومی فایل کپی شد.");
                    return;
                }

                if (button.matches("[data-preview]")) {
                    const panel = root.querySelector("[data-preview-panel]");
                    panel.hidden = !panel.hidden;
                    if (!panel.hidden) panel.scrollIntoView({ behavior: "smooth", block: "start" });
                    return;
                }

                const deleteFile = button.dataset.deleteFile;
                const deleteAsset = button.dataset.deleteAsset;
                const deleteLink = button.dataset.deleteLink;

                if (deleteFile || deleteAsset || deleteLink) {
                    if (!confirm("از حذف این مورد مطمئن هستید؟")) return;
                    setBusy(root, true);

                    if (deleteLink) {
                        await request(API + "links/" + deleteLink + "/", { method: "DELETE" });
                    } else if (deleteAsset) {
                        await request(API + "files/assets/" + deleteAsset + "/", { method: "DELETE" });
                    } else {
                        await request(API + "files/" + deleteFile + "/", { method: "DELETE" });
                    }

                    await load(root);
                    notify(root, "مورد انتخاب‌شده حذف شد.");
                    return;
                }

                if (button.matches("[data-publish-page], [data-disable-page]")) {
                    const action = button.matches("[data-publish-page]") ? "publish" : "disable";
                    const message = action === "publish"
                        ? "صفحه منتشر شود؟ پس از انتشار، ویرایش اطلاعات و فایل‌ها قفل خواهد شد."
                        : "صفحه موقتاً غیرفعال شود؟";

                    if (!confirm(message)) return;
                    setBusy(root, true);
                    await request(API + action + "/", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
                    await load(root);
                    notify(root, action === "publish" ? "صفحه منتشر شد." : "صفحه غیرفعال شد.");
                }
            } catch (error) {
                notify(root, error.message, "error");
            } finally {
                setBusy(root, false);
            }
        });
    });
})();
