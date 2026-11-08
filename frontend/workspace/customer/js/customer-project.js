let pendingProjectFiles = [];


// =====================================
// DOM READY
// =====================================

document.addEventListener(
    "DOMContentLoaded",
    () => {

        const buttons = [
            document.getElementById(
                "create-project-button"
            ),
            document.getElementById(
                "dashboard-create-project-button"
            )
        ].filter(Boolean);


        buttons.forEach(
            button => {

                button.addEventListener(
                    "click",
                    openCreateProjectModal
                );

            }
        );


        const saveButton =
            document.getElementById(
                "save-project-button"
            );


        if (saveButton) {

            saveButton.addEventListener(
                "click",
                createProject
            );

        }


        const addFileButton =
            document.getElementById(
                "project-add-file-button"
            );


        const fileInput =
            document.getElementById(
                "project-initial-file-input"
            );


        if (
            addFileButton &&
            fileInput
        ) {

            addFileButton.addEventListener(
                "click",
                () => {

                    fileInput.click();

                }
            );


            fileInput.addEventListener(
                "change",
                handleProjectFileSelection
            );

        }

    }
);


// =====================================
// OPEN CREATE PROJECT MODAL
// =====================================

function openCreateProjectModal() {

    const modal =
        document.getElementById(
            "create-project-modal"
        );


    if (!modal) {

        console.warn(
            "FEEMAAS: create-project-modal not found."
        );

        return;

    }


    modal.classList.remove(
        "hidden"
    );


    const titleInput =
        document.getElementById(
            "project-title"
        );


    if (titleInput) {

        titleInput.focus();

    }

}


// =====================================
// CLOSE CREATE PROJECT MODAL
// =====================================

function closeCreateProjectModal() {

    const modal =
        document.getElementById(
            "create-project-modal"
        );


    if (!modal) {
        return;
    }


    modal.classList.add(
        "hidden"
    );


    // مهم:
    // فایل‌های انتخاب‌شده برای پروژه قبلی
    // نباید وارد پروژه بعدی شوند.

    pendingProjectFiles = [];

    renderPendingProjectFiles();

}


// =====================================
// FILE SELECTION
// =====================================

function handleProjectFileSelection(
    event
) {

    const files =
        Array.from(
            event.target.files || []
        );


    files.forEach(
        file => {

            pendingProjectFiles.push(
                file
            );

        }
    );


    renderPendingProjectFiles();


    // اجازه انتخاب دوباره همان فایل
    event.target.value = "";

}


// =====================================
// FILE ICON
// =====================================

function getInitialFileVisual(
    file
) {

    const type =
        file.type || "";


    if (
        type.startsWith(
            "image/"
        )
    ) {

        const imageUrl =
            URL.createObjectURL(
                file
            );


        return `
            <img
                class="initial-file-thumbnail"
                src="${imageUrl}"
                alt=""
            >
        `;

    }


    const extension =
        file.name
            .split(".")
            .pop()
            .toLowerCase();


    const icons = {

        pdf: "PDF",

        doc: "DOC",
        docx: "DOC",

        xls: "XLS",
        xlsx: "XLS",

        dwg: "CAD",
        dxf: "CAD",

        zip: "ZIP",
        rar: "ZIP",

        txt: "TXT"

    };


    return `
        <div
            class="
                initial-file-type-icon
                initial-file-type-${extension}
            "
        >
            ${
                icons[extension] ||
                "FILE"
            }
        </div>
    `;

}


// =====================================
// RENDER SELECTED FILES
// =====================================

function renderPendingProjectFiles() {

    const container =
        document.getElementById(
            "project-initial-file-list"
        );


    if (!container) {
        return;
    }


    container.innerHTML = "";


    pendingProjectFiles.forEach(
        (
            file,
            index
        ) => {

            const card =
                document.createElement(
                    "div"
                );


            card.className =
                "initial-file-card";


            card.dataset.fileIndex =
                index;


            card.innerHTML = `

                <div
                    class="initial-file-visual"
                >
                    ${getInitialFileVisual(file)}
                </div>


                <div
                    class="initial-file-info"
                >

                    <div
                        class="initial-file-name"
                        title="${escapeHtml(
                            file.name
                        )}"
                    >
                        ${escapeHtml(
                            file.name
                        )}
                    </div>


                    <div
                        class="initial-file-size"
                    >
                        ${formatFileSize(
                            file.size
                        )}
                    </div>


                    <div
                        class="initial-file-progress"
                    >
                        <span></span>
                    </div>


                    <div
                        class="initial-file-status"
                    >
                        آماده ارسال
                    </div>

                </div>


                <button
                    type="button"
                    class="initial-file-remove"
                    aria-label="حذف فایل"
                    title="حذف فایل"
                >
                    ×
                </button>

            `;


            const removeButton =
                card.querySelector(
                    ".initial-file-remove"
                );


            if (removeButton) {

                removeButton.addEventListener(
                    "click",
                    () => {

                        pendingProjectFiles.splice(
                            index,
                            1
                        );


                        renderPendingProjectFiles();

                    }
                );

            }


            container.appendChild(
                card
            );

        }
    );

}


// =====================================
// =====================================
// PROJECT FEEDBACK HELPERS
// =====================================

function showProjectFeedback(options = {}) {
    const modal = document.getElementById("project-feedback-modal");
    if (!modal) return;

    const {
        state = "validation",
        title = "",
        message = "",
        details = "",
        progress = false,
        progressLabel = "",
        percent = 0,
        actionLabel = "بازگشت به فرم"
    } = options;

    const icon = document.getElementById("project-feedback-icon");
    const titleElement = document.getElementById("project-feedback-title");
    const messageElement = document.getElementById("project-feedback-message");
    const progressElement = document.getElementById("project-feedback-progress");
    const progressBar = document.getElementById("project-feedback-progress-bar");
    const progressLabelElement = document.getElementById("project-feedback-progress-label");
    const progressPercentElement = document.getElementById("project-feedback-progress-percent");
    const detailsElement = document.getElementById("project-feedback-details");
    const actionButton = document.getElementById("project-feedback-action");

    modal.dataset.state = state;

    if (icon) {
        const symbols = {
            validation: "!",
            creating: "",
            uploading: "",
            success: "✓",
            partial: "!",
            error: "×"
        };
        icon.textContent = symbols[state] ?? "!";
    }

    if (titleElement) titleElement.textContent = title;
    if (messageElement) messageElement.textContent = message;

    if (progressElement) {
        progressElement.classList.toggle("hidden", !progress);
    }

    if (progressBar) {
        progressBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    }

    if (progressLabelElement) {
        progressLabelElement.textContent = progressLabel;
    }

    if (progressPercentElement) {
        progressPercentElement.textContent = progress ? `${Math.round(percent)}٪` : "";
    }

    if (detailsElement) {
        detailsElement.textContent = details;
        detailsElement.classList.toggle("hidden", !details);
    }

    if (actionButton) {
        actionButton.textContent = actionLabel;
        actionButton.classList.toggle(
            "hidden",
            state === "creating" || state === "uploading"
        );
    }

    modal.classList.remove("hidden");
}

function hideProjectFeedback() {
    const modal = document.getElementById("project-feedback-modal");
    if (modal) modal.classList.add("hidden");
}

document.addEventListener("click", event => {
    const action = event.target.closest("#project-feedback-action");
    if (!action) return;

    const modal = document.getElementById("project-feedback-modal");
    const state = modal ? modal.dataset.state : "";

    hideProjectFeedback();

    if (state === "validation" || state === "error") {
        const titleInput = document.getElementById("project-title");
        if (titleInput) titleInput.focus();
    }
});


// =====================================
// UPLOAD INITIAL PROJECT FILES
// =====================================

async function uploadInitialProjectFiles(projectId, onOverallProgress) {
    if (pendingProjectFiles.length === 0) {
        return { uploaded: 0, failed: 0 };
    }

    let uploaded = 0;
    let failed = 0;

    const files = [...pendingProjectFiles];
    const totalBytes = files.reduce((sum, file) => sum + file.size, 0);
    let completedBytes = 0;

    for (let index = 0; index < files.length; index++) {
        const file = files[index];

        const card = document.querySelector(
            `.initial-file-card[data-file-index="${index}"]`
        );

        if (!card) {
            failed++;
            continue;
        }

        const bar = card.querySelector(".initial-file-progress span");
        const status = card.querySelector(".initial-file-status");
        const removeButton = card.querySelector(".initial-file-remove");

        if (removeButton) removeButton.disabled = true;
        if (status) status.textContent = "در حال آپلود...";

        try {
            await uploadProjectFileCenterFile(
                projectId,
                file,
                (percent, transfer) => {
                    if (bar) bar.style.width = `${percent}%`;
                    if (status) status.textContent = `${percent}٪`;

                    if (typeof onOverallProgress === "function" && totalBytes > 0) {
                        const fileRatio = transfer && transfer.total > 0
                            ? Math.min(1, transfer.loaded / transfer.total)
                            : percent / 100;

                        const loadedBytes = Math.min(
                            totalBytes,
                            completedBytes + (file.size * fileRatio)
                        );

                        onOverallProgress({
                            loaded: loadedBytes,
                            total: totalBytes,
                            percent: (loadedBytes / totalBytes) * 100,
                            fileIndex: index,
                            fileCount: files.length
                        });
                    }
                }
            );

            uploaded++;
            completedBytes += file.size;

            card.classList.add("initial-file-uploaded");

            if (bar) bar.style.width = "100%";
            if (status) status.textContent = "✓ آپلود شد";

            const successMark = document.createElement("div");
            successMark.className = "initial-file-success";
            successMark.textContent = "✓";
            card.appendChild(successMark);

            if (typeof onOverallProgress === "function" && totalBytes > 0) {
                const loadedBytes = Math.min(totalBytes, completedBytes);
                onOverallProgress({
                    loaded: loadedBytes,
                    total: totalBytes,
                    percent: (loadedBytes / totalBytes) * 100,
                    fileIndex: index,
                    fileCount: files.length
                });
            }
        }
        catch (error) {
            failed++;

            console.error(
                "FEEMAAS Initial File Upload Error:",
                file.name,
                error
            );

            card.classList.add("initial-file-upload-failed");
            if (status) status.textContent = "آپلود ناموفق";
            if (removeButton) removeButton.disabled = false;
        }
    }

    return { uploaded, failed };
}


// =====================================
// CREATE PROJECT
// =====================================

async function createProject() {
    const titleInput = document.getElementById("project-title");
    const descriptionInput = document.getElementById("project-description");
    const budgetInput = document.getElementById("project-budget");
    const daysInput = document.getElementById("project-days");

    const title = titleInput ? titleInput.value.trim() : "";
    const description = descriptionInput ? descriptionInput.value.trim() : "";
    const estimatedBudget = budgetInput ? budgetInput.value : "";
    const requiredDeliveryDays = daysInput ? daysInput.value : "";

    if (!title) {
        showProjectFeedback({
            state: "validation",
            title: "عنوان پروژه وارد نشده است",
            message: "برای ثبت پروژه، ابتدا یک عنوان مناسب وارد کنید."
        });
        return;
    }

    const payload = {
        title,
        description,
        estimated_budget: estimatedBudget || null,
        required_delivery_days: requiredDeliveryDays || null
    };

    const saveButton = document.getElementById("save-project-button");

    if (saveButton) {
        saveButton.disabled = true;
        saveButton.textContent = "در حال ثبت...";
    }

    showProjectFeedback({
        state: "creating",
        title: "در حال ایجاد پروژه",
        message: "درخواست شما در حال ثبت است. لطفاً این پنجره را نبندید."
    });

    let project;

    try {
        project = await apiPost("/projects/", payload);
        console.log("FEEMAAS: Project created:", project);
    }
    catch (error) {
        console.error("FEEMAAS Create Project Error:", error);

        showProjectFeedback({
            state: "error",
            title: "ثبت پروژه انجام نشد",
            message: error.message || "هنگام ثبت پروژه خطایی رخ داد.",
            actionLabel: "بازگشت به فرم"
        });

        if (saveButton) {
            saveButton.disabled = false;
            saveButton.textContent = "ثبت پروژه";
        }
        return;
    }

    let uploadResult = { uploaded: 0, failed: 0 };
    const fileCount = pendingProjectFiles.length;

    try {
        if (fileCount > 0) {
            showProjectFeedback({
                state: "uploading",
                title: "در حال ارسال فایل‌ها",
                message: `در حال آپلود ${fileCount} فایل پیوست پروژه هستیم.`,
                progress: true,
                progressLabel: `۰ از ${fileCount} فایل`
            });

            if (saveButton) saveButton.textContent = "در حال آپلود فایل‌ها...";

            uploadResult = await uploadInitialProjectFiles(
                project.id,
                progress => {
                    showProjectFeedback({
                        state: "uploading",
                        title: "در حال ارسال فایل‌ها",
                        message: `در حال آپلود فایل‌های اولیه پروژه هستیم.`,
                        progress: true,
                        progressLabel: `${progress.fileIndex + 1} از ${progress.fileCount} فایل`,
                        percent: progress.percent
                    });
                }
            );

            console.log("FEEMAAS Initial Files:", uploadResult);
        }
    }
    catch (error) {
        console.error("FEEMAAS Initial Files Process Error:", error);
        uploadResult.failed = Math.max(
            uploadResult.failed,
            fileCount - uploadResult.uploaded
        );
    }

    if (typeof loadCustomerProjects === "function") {
        try {
            await loadCustomerProjects();
        }
        catch (error) {
            console.error("FEEMAAS Projects Refresh Error:", error);
        }
    }

    if (typeof loadCustomerDashboard === "function") {
        try {
            await loadCustomerDashboard();
        }
        catch (error) {
            console.error("FEEMAAS Dashboard Refresh Error:", error);
        }
    }

    if (titleInput) titleInput.value = "";
    if (descriptionInput) descriptionInput.value = "";
    if (budgetInput) budgetInput.value = "";
    if (daysInput) daysInput.value = "";

    pendingProjectFiles = [];
    renderPendingProjectFiles();
    closeCreateProjectModal();

    if (saveButton) {
        saveButton.disabled = false;
        saveButton.textContent = "ثبت پروژه";
    }

    if (uploadResult.failed > 0) {
        showProjectFeedback({
            state: "partial",
            title: "پروژه ثبت شد؛ آپلود ناقص بود",
            message: "پروژه با موفقیت ایجاد شد، اما همه فایل‌های انتخاب‌شده آپلود نشدند.",
            details: `${uploadResult.uploaded} فایل با موفقیت آپلود شد.\n${uploadResult.failed} فایل ناموفق بود.`,
            actionLabel: "متوجه شدم"
        });
    }
    else {
        showProjectFeedback({
            state: "success",
            title: "پروژه با موفقیت ثبت شد",
            message: "پروژه شما ایجاد شد و آماده پیگیری است.",
            details: fileCount > 0
                ? `${uploadResult.uploaded} فایل نیز با موفقیت آپلود شد.`
                : "می‌توانید وضعیت پروژه را از پنل خود پیگیری کنید.",
            actionLabel: "متوجه شدم"
        });
    }
}


// =====================================

// MODAL EVENTS
// =====================================

document.addEventListener(
    "click",
    event => {

        const closeButton =
            event.target.closest(
                "#close-create-project-modal"
            );


        if (closeButton) {

            closeCreateProjectModal();

            return;

        }


        const modal =
            document.getElementById(
                "create-project-modal"
            );


        if (
            modal &&
            event.target === modal
        ) {

            closeCreateProjectModal();

        }

    }
);


// =====================================
// HELPERS
// =====================================

function formatFileSize(
    bytes
) {

    if (!bytes) {
        return "0 KB";
    }


    const units = [
        "B",
        "KB",
        "MB",
        "GB"
    ];


    const index =
        Math.floor(
            Math.log(bytes) /
            Math.log(1024)
        );


    const value =
        bytes /
        Math.pow(
            1024,
            index
        );


    return (
        value.toFixed(
            index === 0
                ? 0
                : 1
        ) +
        " " +
        units[index]
    );

}


function escapeHtml(
    value
) {

    return String(value)
        .replace(
            /&/g,
            "&amp;"
        )
        .replace(
            /</g,
            "&lt;"
        )
        .replace(
            />/g,
            "&gt;"
        )
        .replace(
            /"/g,
            "&quot;"
        )
        .replace(
            /'/g,
            "&#039;"
        );

}


// =====================================
// GLOBAL ACCESS
// =====================================

window.openCreateProjectModal =
    openCreateProjectModal;

window.closeCreateProjectModal =
    closeCreateProjectModal;

window.createProject =
    createProject;


console.log(
    "CUSTOMER PROJECT JS LOADED"
);