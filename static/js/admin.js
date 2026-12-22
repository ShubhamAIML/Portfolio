/* ShubCodeX Admin CMS Client Utilities */
(function () {
    "use strict";

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    // Convert Google Drive shareable URLs to direct image preview URLs
    window.normalizeDriveImageUrl = function (url) {
        const cleaned = String(url || "").trim();
        if (!cleaned) return "";
        if (cleaned.includes("drive.google.com") || cleaned.includes("docs.google.com")) {
            const pathMatch = cleaned.match(/\/file\/d\/([a-zA-Z0-9_-]{10,})/);
            const qsMatch = cleaned.match(/[?&]id=([a-zA-Z0-9_-]{10,})/);
            const fileId = (pathMatch && pathMatch[1]) || (qsMatch && qsMatch[1]);
            if (fileId) {
                return `https://drive.google.com/thumbnail?id=${fileId}&sz=w1200`;
            }
        }
        return cleaned;
    };

    // Theme management (Dark / Light)
    function applyAdminTheme(theme) {
        const next = theme === "light" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", next);
        localStorage.setItem("admin_theme", next);
        const btn = document.getElementById("adminThemeToggle");
        if (btn) {
            btn.innerHTML = next === "light"
                ? '<i class="fas fa-moon"></i><span class="topbar-btn-label">Dark</span>'
                : '<i class="fas fa-sun"></i><span class="topbar-btn-label">Light</span>';
            btn.setAttribute("title", next === "light" ? "Switch to Dark Mode" : "Switch to Light Mode");
        }
    }

    window.showToast = function (message, type = "success") {
        const container = document.getElementById("toastContainer");
        if (!container) return;
        const toast = document.createElement("div");
        toast.className = `toast toast-${type}`;
        const icon = type === "error" ? "fa-circle-exclamation" : "fa-circle-check";
        toast.innerHTML = `<i class="fas ${icon}"></i><span></span>`;
        toast.querySelector("span").textContent = message;
        container.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = "0";
            setTimeout(() => toast.remove(), 250);
        }, 3800);
    };

    window.EMPTY_IMAGE_PLACEHOLDER = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='260' viewBox='0 0 400 260'%3E%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='0' x2='1' y2='1'%3E%3Cstop offset='0%25' stop-color='%23161c2e'/%3E%3Cstop offset='100%25' stop-color='%23263154'/%3E%3C/linearGradient%3E%3C/defs%3E%3Crect width='400' height='260' fill='url(%23g)'/%3E%3Ccircle cx='200' cy='106' r='24' fill='none' stroke='%236d8dff' stroke-width='3.5' opacity='0.7'/%3E%3Cpath d='M162 172l30-32 24 24 18-18 28 26z' fill='%236d8dff' opacity='0.55'/%3E%3C/svg%3E";

    window.escapeHtml = function (val) {
        return String(val ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    };

    // Global top progress bar + button processing state helpers
    let _progressTimer = null;
    let _activeRequests = 0;

    window.adminProgress = {
        start: function () {
            _activeRequests += 1;
            const bar = document.getElementById("adminTopProgress");
            if (!bar) return;
            clearTimeout(_progressTimer);
            bar.classList.add("active");
            if (parseFloat(bar.style.width || "0") < 25) {
                bar.style.width = "32%";
            }
            _progressTimer = setTimeout(() => {
                if (_activeRequests > 0) bar.style.width = "78%";
            }, 180);
        },
        done: function (force = false) {
            _activeRequests = force ? 0 : Math.max(0, _activeRequests - 1);
            if (_activeRequests > 0) return;
            const bar = document.getElementById("adminTopProgress");
            if (!bar) return;
            clearTimeout(_progressTimer);
            bar.style.width = "100%";
            setTimeout(() => {
                if (_activeRequests === 0) {
                    bar.classList.remove("active");
                    bar.style.width = "0%";
                }
            }, 220);
        }
    };

    window.setButtonLoading = function (btn, isLoading, loadingText) {
        if (!btn) return;
        if (isLoading) {
            if (!btn.dataset.origHtml) {
                btn.dataset.origHtml = btn.innerHTML;
            }
            btn.disabled = true;
            btn.classList.add("is-loading");
            const label = loadingText !== undefined ? loadingText : "Processing...";
            btn.innerHTML = `<i class="fas fa-spinner fa-spin"></i>${label ? " " + window.escapeHtml(label) : ""}`;
        } else {
            btn.disabled = false;
            btn.classList.remove("is-loading");
            if (btn.dataset.origHtml) {
                btn.innerHTML = btn.dataset.origHtml;
                delete btn.dataset.origHtml;
            }
        }
    };

    window.withButtonLoading = async function (btn, labelOrFn, maybeFn) {
        const hasLabel = typeof labelOrFn === "string";
        const label = hasLabel ? labelOrFn : "Processing...";
        const fn = hasLabel ? maybeFn : labelOrFn;
        window.setButtonLoading(btn, true, label);
        try {
            return await fn();
        } finally {
            window.setButtonLoading(btn, false);
        }
    };

    window.showDynamicWarning = function (message) {
        const box = document.getElementById("dynamicWarningBanner");
        const txt = document.getElementById("dynamicWarningText");
        if (!box || !txt) return;
        if (message) {
            txt.textContent = message;
            box.style.display = "flex";
        } else {
            box.style.display = "none";
        }
    };

    window.adminFetch = async function (url, options = {}) {
        const btn = options.button || null;
        const loadingText = options.loadingText;
        const fetchOpts = Object.assign({}, options);
        delete fetchOpts.button;
        delete fetchOpts.loadingText;

        const headers = Object.assign(
            {
                "X-CSRF-Token": getCsrfToken(),
            },
            fetchOpts.headers || {}
        );
        if (!(fetchOpts.body instanceof FormData) && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }

        window.adminProgress.start();
        if (btn) window.setButtonLoading(btn, true, loadingText);
        try {
            const resp = await fetch(url, Object.assign({}, fetchOpts, { headers }));
            let data = {};
            try {
                data = await resp.json();
            } catch (_) {
                data = { status: "error", message: `Server returned status ${resp.status}` };
            }
            if (!resp.ok) {
                if (resp.status === 401) {
                    window.location.href = "/admin";
                }
                throw new Error(data.message || `Request failed (${resp.status})`);
            }
            return data;
        } finally {
            if (btn) window.setButtonLoading(btn, false);
            window.adminProgress.done();
        }
    };

    document.addEventListener("DOMContentLoaded", function () {
        // Initialize Light/Dark theme
        const savedTheme = localStorage.getItem("admin_theme") || localStorage.getItem("theme") || "dark";
        applyAdminTheme(savedTheme);

        const themeBtn = document.getElementById("adminThemeToggle");
        if (themeBtn) {
            themeBtn.addEventListener("click", function () {
                const current = document.documentElement.getAttribute("data-theme") || "dark";
                applyAdminTheme(current === "dark" ? "light" : "dark");
            });
        }

        // Copy helper buttons
        document.querySelectorAll("[data-copy-text]").forEach((btn) => {
            btn.addEventListener("click", async function () {
                const txt = this.getAttribute("data-copy-text");
                if (!txt) return;
                try {
                    await navigator.clipboard.writeText(txt);
                    showToast("Copied to clipboard!");
                } catch (_) {
                    showToast("Copy failed, please copy manually.", "error");
                }
            });
        });

        // Mobile sidebar drawer
        const menuBtn = document.getElementById("mobileMenuBtn");
        const sidebar = document.getElementById("adminSidebar");
        const overlay = document.getElementById("sidebarOverlay");

        if (menuBtn && sidebar && overlay) {
            menuBtn.addEventListener("click", () => {
                sidebar.classList.toggle("open");
                overlay.classList.toggle("open");
            });
            overlay.addEventListener("click", () => {
                sidebar.classList.remove("open");
                overlay.classList.remove("open");
            });
        }

        // Password visibility toggles (login & settings)
        document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
            btn.addEventListener("click", function () {
                const targetId = this.getAttribute("data-toggle-password");
                const input = document.getElementById(targetId);
                if (!input) return;
                const isPwd = input.type === "password";
                input.type = isPwd ? "text" : "password";
                this.innerHTML = isPwd
                    ? '<i class="fas fa-eye-slash"></i>'
                    : '<i class="fas fa-eye"></i>';
                this.setAttribute("aria-label", isPwd ? "Hide password" : "Show password");
            });
        });

        // Smooth scroll & pulse highlight for internal anchor links on admin pages
        document.addEventListener("click", function (e) {
            const hashLink = e.target.closest('a[href^="#"]');
            if (!hashLink) return;
            const hash = hashLink.getAttribute("href");
            if (!hash || hash.length < 2) return;
            const target = document.getElementById(hash.slice(1));
            if (!target) return;
            e.preventDefault();
            target.scrollIntoView({ behavior: "smooth", block: "start" });
            target.classList.remove("form-highlight-pulse");
            void target.offsetWidth;
            target.classList.add("form-highlight-pulse");
        });

        // Navigation feedback (sidebar + internal admin links)
        document.addEventListener("click", function (e) {
            const link = e.target.closest('a.nav-item[href], a.btn[href^="/admin"]');
            if (!link || link.target === "_blank" || e.ctrlKey || e.metaKey || e.shiftKey) return;
            const href = link.getAttribute("href");
            if (!href || href.startsWith("#")) return;
            window.adminProgress.start();
            if (link.classList.contains("nav-item")) {
                link.classList.add("is-navigating");
                const icon = link.querySelector("i");
                if (icon) {
                    icon.dataset.origClass = icon.className;
                    icon.className = "fas fa-spinner fa-spin";
                }
            } else if (link.classList.contains("btn")) {
                window.setButtonLoading(link, true, "Opening...");
            }
        });

        // Show processing feedback for regular GET/POST forms (like filters & logout)
        document.querySelectorAll("form").forEach((frm) => {
            if (frm.id === "adminLoginForm") return;
            const method = (frm.getAttribute("method") || "").toUpperCase();
            if (method === "GET" || frm.getAttribute("action")) {
                frm.addEventListener("submit", function () {
                    window.adminProgress.start();
                    const submitter = frm.querySelector('button[type="submit"]');
                    if (submitter && !submitter.classList.contains("is-loading")) {
                        window.setButtonLoading(submitter, true, submitter.classList.contains("btn-sm") ? "" : "Loading...");
                    }
                });
            }
        });

        // Restore clean UI if user hits browser back/forward cache
        window.addEventListener("pageshow", function () {
            window.adminProgress.done(true);
            document.querySelectorAll(".nav-item.is-navigating").forEach((el) => {
                el.classList.remove("is-navigating");
                const icon = el.querySelector("i[data-orig-class]");
                if (icon) {
                    icon.className = icon.dataset.origClass;
                    delete icon.dataset.origClass;
                }
            });
            document.querySelectorAll(".btn.is-loading").forEach((btn) => {
                window.setButtonLoading(btn, false);
            });
        });

        // Login form loading state
        const loginForm = document.getElementById("adminLoginForm");
        if (loginForm) {
            loginForm.addEventListener("submit", function () {
                const btn = document.getElementById("loginSubmitBtn");
                if (btn) {
                    btn.disabled = true;
                    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Signing in...';
                }
            });
        }
    });
})();


(function () {
    "use strict";

    // Match backend icon mapping so live preview matches public website exactly
    window.guessTechIcon = function (name) {
        const key = String(name || "").trim().toLowerCase();
        const map = {
            "python": "fab fa-python",
            "flask": "fas fa-flask",
            "django": "fas fa-leaf",
            "fastapi": "fas fa-bolt",
            "machine learning": "fas fa-brain",
            "scikit-learn": "fas fa-cogs",
            "tensorflow": "fas fa-brain",
            "tf & tflite": "fas fa-brain",
            "pytorch": "fas fa-fire",
            "nlp": "fas fa-language",
            "deep learning": "fas fa-network-wired",
            "computer vision": "fas fa-eye",
            "opencv": "fas fa-eye",
            "wordpress": "fab fa-wordpress",
            "php": "fab fa-php",
            "javascript": "fab fa-js",
            "html": "fab fa-html5",
            "css": "fab fa-css3-alt",
            "git": "fab fa-git-alt",
            "docker": "fab fa-docker",
            "sql": "fas fa-database",
            "postgresql": "fas fa-database",
            "mongodb": "fas fa-database",
            "rag": "fas fa-database",
            "healthcare": "fas fa-stethoscope",
            "heart disease": "fas fa-heartbeat",
            "breast cancer prediction": "fas fa-heartbeat",
            "security": "fas fa-shield-alt",
            "education": "fas fa-book",
            "e-learning": "fas fa-graduation-cap",
            "recommendation": "fas fa-thumbs-up",
            "time series": "fas fa-chart-line",
            "data analysis": "fas fa-chart-bar",
            "onnx": "fab fa-connectdevelop",
            "edge impulse": "fas fa-microchip",
            "ai": "fas fa-robot"
        };
        return map[key] || "fas fa-code";
    };

    // Promise-based Confirmation Modal (replaces native browser confirm())
    window.showConfirmModal = function (options) {
        const opts = Object.assign({
            title: "Confirm Action",
            message: "Are you sure you want to proceed?",
            confirmText: "Confirm",
            cancelText: "Cancel",
            variant: "danger" // "danger" | "primary"
        }, options || {});

        const backdrop = document.getElementById("confirmModalBackdrop");
        if (!backdrop) {
            return Promise.resolve(window.confirm(opts.message));
        }

        const titleEl = document.getElementById("confirmModalTitle");
        const msgEl = document.getElementById("confirmModalMessage");
        const okBtn = document.getElementById("confirmModalOk");
        const cancelBtn = document.getElementById("confirmModalCancel");
        const iconWrap = document.getElementById("confirmModalIcon");

        titleEl.textContent = opts.title;
        msgEl.textContent = opts.message;
        okBtn.textContent = opts.confirmText;
        cancelBtn.textContent = opts.cancelText;

        if (opts.variant === "primary") {
            okBtn.className = "btn btn-primary";
            iconWrap.className = "confirm-modal-icon info";
            iconWrap.innerHTML = '<i class="fas fa-circle-question"></i>';
        } else {
            okBtn.className = "btn btn-danger";
            iconWrap.className = "confirm-modal-icon";
            iconWrap.innerHTML = '<i class="fas fa-triangle-exclamation"></i>';
        }

        backdrop.classList.add("open");
        okBtn.focus();

        return new Promise((resolve) => {
            function cleanup(result) {
                backdrop.classList.remove("open");
                okBtn.removeEventListener("click", onOk);
                cancelBtn.removeEventListener("click", onCancel);
                backdrop.removeEventListener("click", onBackdrop);
                document.removeEventListener("keydown", onKey);
                resolve(result);
            }
            function onOk() { cleanup(true); }
            function onCancel() { cleanup(false); }
            function onBackdrop(e) { if (e.target === backdrop) cleanup(false); }
            function onKey(e) { if (e.key === "Escape") cleanup(false); }

            okBtn.addEventListener("click", onOk);
            cancelBtn.addEventListener("click", onCancel);
            backdrop.addEventListener("click", onBackdrop);
            document.addEventListener("keydown", onKey);
        });
    };
    window.confirmAction = window.showConfirmModal;

    let cachedMediaLibraryState = null;

    // Reusable Drag-and-Drop + Media Library Picker Upload Modal
    window.openUploadModal = function (options) {
        const opts = Object.assign({
            title: "Upload File",
            subtitle: "Drag & drop or choose a file to upload",
            accept: "image/*",
            multiple: false,
            endpoint: "/admin/api/images/upload",
            fieldName: "image",
            maxBytes: 5 * 1024 * 1024,
            extraFields: null,
            enableMediaLibrary: true,
            initialTab: "upload",
            mediaKind: "",
            initialFiles: null,
            openConverter: false,
            onUploaded: null
        }, options || {});

        const backdrop = document.getElementById("uploadModalBackdrop");
        const dialogEl = document.getElementById("uploadModalDialog") || (backdrop && backdrop.querySelector(".upload-modal"));
        const titleEl = document.getElementById("uploadModalTitle");
        const subtitleEl = document.getElementById("uploadModalSubtitle");
        const tabsWrap = document.getElementById("uploadModalTabs");
        const tabBtns = tabsWrap ? Array.from(tabsWrap.querySelectorAll("[data-upload-tab]")) : [];
        const uploadPane = document.getElementById("uploadTabPane");
        const libraryPane = document.getElementById("libraryTabPane");
        const dropzone = document.getElementById("uploadDropzone");
        const dropTitleEl = document.getElementById("uploadDropTitle");
        const selectBtn = document.getElementById("uploadSelectBtn");
        const fileInput = document.getElementById("uploadModalInput");
        const errorEl = document.getElementById("uploadModalError");
        const previewList = document.getElementById("uploadFilePreviewList");
        const libSearchInput = document.getElementById("uploadLibSearch");
        const libRefreshBtn = document.getElementById("uploadLibRefresh");
        const libCountEl = document.getElementById("uploadLibCount");
        const libGridEl = document.getElementById("uploadLibGrid");
        const libPagerEl = document.getElementById("uploadLibPager");
        const libPageInfoEl = document.getElementById("uploadLibPageInfo");
        const libPrevBtn = document.getElementById("uploadLibPrev");
        const libNextBtn = document.getElementById("uploadLibNext");
        const libLoadMoreBtn = document.getElementById("uploadLibLoadMore");
        const selectView = document.getElementById("uploadSelectView");
        const convertView = document.getElementById("uploadConvertView");
        const convertBar = document.getElementById("uploadConvertBar");
        const convertBarText = document.getElementById("uploadConvertBarText");
        const openConverterBtn = document.getElementById("uploadOpenConverterBtn");
        const convBackBtn = document.getElementById("uploadConvBackBtn");
        const convThumbsEl = document.getElementById("uploadConvThumbs");
        const optSummary = document.getElementById("uploadOptSummary");
        const optFormat = document.getElementById("uploadWebpFormat");
        const optQuality = document.getElementById("uploadWebpQuality");
        const optQualityVal = document.getElementById("uploadWebpQualityVal");
        const optMaxWidth = document.getElementById("uploadWebpMaxWidth");
        const convRunBtn = document.getElementById("uploadConvRunBtn");
        const convRunAllBtn = document.getElementById("uploadConvRunAllBtn");
        const convResetBtn = document.getElementById("uploadConvResetBtn");
        const zoomPanel = document.getElementById("uploadZoomPanel");
        const zoomModeBtns = zoomPanel ? Array.from(zoomPanel.querySelectorAll("[data-zoom-src]")) : [];
        const zoomDimsEl = document.getElementById("uploadZoomDims");
        const zoomOutBtn = document.getElementById("uploadZoomOut");
        const zoomScaleEl = document.getElementById("uploadZoomScale");
        const zoomInBtn = document.getElementById("uploadZoomIn");
        const zoomResetBtn = document.getElementById("uploadZoomReset");
        const downloadWebpBtn = document.getElementById("uploadDownloadWebpBtn");
        const zoomViewport = document.getElementById("uploadZoomViewport");
        const zoomImg = document.getElementById("uploadZoomImg");
        const submitBtn = document.getElementById("uploadModalSubmit");
        const cancelBtn = document.getElementById("uploadModalCancel");
        const closeBtn = document.getElementById("uploadModalClose");

        if (!backdrop || !dropzone || !fileInput || !submitBtn) return;

        const LIB_PAGE_SIZE = 18;
        let selectedFiles = [];
        let previewObjectUrls = [];
        let isUploading = false;
        let isLoadingLib = false;
        let selectedUrls = [];
        let libraryAssets = [];
        let libNextCursors = { image: "", raw: "" };
        let libHasMore = false;
        let libPage = 1;

        // Image Converter & Zoom Inspector state (on-demand only)
        let inConvertView = false;
        let originalMeta = [];
        let convertedItems = [];
        let inspectedIdx = 0;
        let zoomSourceMode = "original";
        let zoomScale = 1;
        let panX = 0;
        let panY = 0;
        let isPanning = false;
        let panStartX = 0;
        let panStartY = 0;
        let isPinching = false;
        let pinchStartDist = 0;
        let pinchStartScale = 1;
        let pinchStartMidX = 0;
        let pinchStartMidY = 0;
        let pinchStartPanX = 0;
        let pinchStartPanY = 0;
        let touchPanning = false;
        let touchMoved = false;
        let lastTapTime = 0;

        const resolvedKind = (opts.mediaKind || "").toLowerCase()
            || ((opts.accept || "").includes("pdf") && !(opts.accept || "").includes("image") ? "pdf"
                : ((opts.accept || "").includes("image") ? "image" : "all"));

        const useLibrary = Boolean(opts.enableMediaLibrary && tabsWrap && libraryPane && libGridEl);
        let activeTab = (useLibrary && opts.initialTab === "library") ? "library" : "upload";

        titleEl.textContent = opts.title;
        subtitleEl.textContent = opts.subtitle;
        dropTitleEl.textContent = opts.multiple ? "Drag & drop file(s) here" : "Drag & drop file here";
        selectBtn.innerHTML = opts.multiple
            ? '<i class="fas fa-folder-open"></i> Select Files'
            : '<i class="fas fa-folder-open"></i> Select File';
        fileInput.accept = opts.accept || "";
        fileInput.multiple = Boolean(opts.multiple);
        fileInput.value = "";
        errorEl.style.display = "none";
        errorEl.textContent = "";
        if (libSearchInput) libSearchInput.value = "";
        if (tabsWrap) tabsWrap.style.display = useLibrary ? "inline-flex" : "none";
        if (optFormat) optFormat.value = "image/webp";
        if (optQuality) { optQuality.value = "82"; optQuality.disabled = false; }
        if (optQualityVal) optQualityVal.textContent = "82%";
        if (optMaxWidth) optMaxWidth.value = "1280";
        if (selectView) selectView.style.display = "block";
        if (convertView) convertView.style.display = "none";
        if (convertBar) convertBar.style.display = "none";

        function isRasterImageFile(file) {
            if (!file) return false;
            const nameLower = (file.name || "").toLowerCase();
            if (nameLower.endsWith(".svg") || file.type === "image/svg+xml") return false;
            return (file.type || "").startsWith("image/") || /\.(png|jpe?g|webp|gif|bmp)$/i.test(nameLower);
        }

        function revokePreviews() {
            previewObjectUrls.forEach(u => URL.revokeObjectURL(u));
            previewObjectUrls = [];
        }

        function clearOriginalMeta() {
            originalMeta.forEach(item => {
                if (item && item.url) URL.revokeObjectURL(item.url);
            });
            originalMeta = [];
        }

        function clearConvertedItems() {
            convertedItems.forEach(item => {
                if (item && item.url) URL.revokeObjectURL(item.url);
            });
            convertedItems = [];
        }

        function readOriginalMeta(file) {
            return new Promise((resolve) => {
                const url = URL.createObjectURL(file);
                const img = new Image();
                img.onload = () => resolve({ url, width: img.naturalWidth || img.width || 0, height: img.naturalHeight || img.height || 0 });
                img.onerror = () => resolve({ url, width: 0, height: 0 });
                img.src = url;
            });
        }

        const FORMAT_META = {
            "image/webp": { ext: "webp", label: "WEBP" },
            "image/jpeg": { ext: "jpg", label: "JPG" },
            "image/png": { ext: "png", label: "PNG" }
        };

        function convertSingleImage(file, origUrl, mimeType, quality, maxWidth) {
            const fmtInfo = FORMAT_META[mimeType] || FORMAT_META["image/webp"];
            return new Promise((resolve) => {
                const img = new Image();
                img.onload = function () {
                    const origW = img.naturalWidth || img.width || 1;
                    const origH = img.naturalHeight || img.height || 1;
                    let targetW = origW;
                    let targetH = origH;
                    if (maxWidth > 0 && origW > maxWidth) {
                        targetW = maxWidth;
                        targetH = Math.max(1, Math.round((origH * maxWidth) / origW));
                    }
                    const canvas = document.createElement("canvas");
                    canvas.width = targetW;
                    canvas.height = targetH;
                    const ctx = canvas.getContext("2d");
                    if (!ctx) {
                        resolve(null);
                        return;
                    }
                    if (mimeType === "image/jpeg") {
                        ctx.fillStyle = "#ffffff";
                        ctx.fillRect(0, 0, targetW, targetH);
                    }
                    ctx.drawImage(img, 0, 0, targetW, targetH);
                    canvas.toBlob(function (blob) {
                        if (!blob) {
                            resolve(null);
                            return;
                        }
                        const baseName = (file.name || "image").replace(/\.[^.]+$/, "");
                        const outFile = new File([blob], `${baseName}.${fmtInfo.ext}`, { type: mimeType });
                        const outUrl = URL.createObjectURL(outFile);
                        resolve({
                            file: outFile,
                            url: outUrl,
                            mime: mimeType,
                            extLabel: fmtInfo.label,
                            width: targetW,
                            height: targetH
                        });
                    }, mimeType, quality);
                };
                img.onerror = function () {
                    resolve(null);
                };
                img.src = origUrl;
            });
        }

        function applyZoomTransform() {
            if (!zoomImg) return;
            zoomImg.style.transform = `translate(${panX}px, ${panY}px) scale(${zoomScale})`;
            if (zoomScaleEl) zoomScaleEl.textContent = `${Math.round(zoomScale * 100)}%`;
        }

        function resetZoomState() {
            zoomScale = 1;
            panX = 0;
            panY = 0;
            applyZoomTransform();
        }

        function syncQualityControlForFormat() {
            if (!optQuality || !optQualityVal || !optFormat) return;
            const isPng = optFormat.value === "image/png";
            optQuality.disabled = isPng;
            optQualityVal.textContent = isPng ? "Lossless" : `${optQuality.value}%`;
        }

        function renderConvertThumbs() {
            if (!convThumbsEl) return;
            const rasterIndices = selectedFiles
                .map((f, i) => (isRasterImageFile(f) ? i : -1))
                .filter(i => i >= 0);

            if (rasterIndices.length <= 1) {
                convThumbsEl.style.display = "none";
                convThumbsEl.innerHTML = "";
                if (convRunAllBtn) convRunAllBtn.style.display = "none";
                return;
            }
            convThumbsEl.style.display = "flex";
            if (convRunAllBtn) {
                convRunAllBtn.style.display = "inline-flex";
                convRunAllBtn.innerHTML = `<i class="fas fa-layer-group"></i> Convert All (${rasterIndices.length})`;
            }
            convThumbsEl.innerHTML = rasterIndices.map((idx, pos) => {
                const file = selectedFiles[idx];
                const meta = originalMeta[idx];
                const conv = convertedItems[idx];
                const thumbSrc = (conv && conv.url) || (meta && meta.url) || "";
                const subText = (conv && conv.file)
                    ? `${conv.extLabel} · ${formatBytes(conv.file.size)}`
                    : `Orig · ${formatBytes(file.size)}`;
                return `
                    <button type="button" class="upload-conv-thumb-btn ${idx === inspectedIdx ? "active" : ""}" data-conv-select="${idx}">
                        ${thumbSrc ? `<img src="${thumbSrc}" alt="">` : ""}
                        <div class="upload-conv-thumb-meta">
                            <strong>#${pos + 1} ${window.escapeHtml(file.name)}</strong>
                            <small>${subText}</small>
                        </div>
                    </button>
                `;
            }).join("");
        }

        function renderConvertInspector() {
            if (!convertView || !inConvertView) return;
            const rasterIndices = selectedFiles
                .map((f, i) => (isRasterImageFile(f) ? i : -1))
                .filter(i => i >= 0);

            if (!rasterIndices.length) {
                inConvertView = false;
                if (selectView) selectView.style.display = "block";
                convertView.style.display = "none";
                if (dialogEl) dialogEl.classList.remove("is-optimize-mode");
                return;
            }
            if (!rasterIndices.includes(inspectedIdx)) {
                inspectedIdx = rasterIndices[0];
            }

            const file = selectedFiles[inspectedIdx];
            const meta = originalMeta[inspectedIdx];
            const conv = convertedItems[inspectedIdx];
            const hasConverted = Boolean(conv && conv.file && conv.url);

            if (zoomSourceMode === "converted" && !hasConverted) {
                zoomSourceMode = "original";
            }
            const showConverted = zoomSourceMode === "converted" && hasConverted;
            const previewUrl = showConverted ? conv.url : (meta && meta.url) || "";
            if (zoomImg && previewUrl && zoomImg.getAttribute("src") !== previewUrl) {
                zoomImg.src = previewUrl;
            }

            zoomModeBtns.forEach(btn => {
                const mode = btn.getAttribute("data-zoom-src");
                if (mode === "converted") btn.disabled = !hasConverted;
                btn.classList.toggle("active", (showConverted && mode === "converted") || (!showConverted && mode === "original"));
            });

            if (convResetBtn) convResetBtn.style.display = hasConverted ? "inline-flex" : "none";
            if (downloadWebpBtn) downloadWebpBtn.style.display = hasConverted ? "inline-flex" : "none";

            const origDims = (meta && meta.width) ? `${meta.width}x${meta.height}px` : "";
            if (optSummary) {
                if (hasConverted && conv.file) {
                    const pct = file.size > 0 ? Math.round(((file.size - conv.file.size) / file.size) * 100) : 0;
                    const badgeCls = pct < 0 ? "upload-size-badge is-warn" : "upload-size-badge";
                    const sign = pct >= 0 ? `-${pct}%` : `+${Math.abs(pct)}%`;
                    optSummary.innerHTML = `<span>${formatBytes(file.size)} → <strong>${formatBytes(conv.file.size)} (${conv.extLabel})</strong></span> <span class="${badgeCls}">${sign}</span>`;
                } else {
                    optSummary.textContent = `Original: ${formatBytes(file.size)}${origDims ? " · " + origDims : ""} — Click Convert Image`;
                }
            }

            if (zoomDimsEl) {
                if (showConverted && conv.width) {
                    zoomDimsEl.textContent = `${conv.width}x${conv.height}px · ${formatBytes(conv.file.size)}`;
                } else {
                    zoomDimsEl.textContent = `${origDims ? origDims + " · " : ""}${formatBytes(file.size)}`;
                }
            }

            renderConvertThumbs();
            applyZoomTransform();
        }

        async function openConverterSubView(targetIdx) {
            const rasterIndices = selectedFiles
                .map((f, i) => (isRasterImageFile(f) ? i : -1))
                .filter(i => i >= 0);
            if (!rasterIndices.length) return;

            for (const i of rasterIndices) {
                if (!originalMeta[i]) {
                    originalMeta[i] = await readOriginalMeta(selectedFiles[i]);
                }
            }
            inspectedIdx = rasterIndices.includes(targetIdx) ? targetIdx : rasterIndices[0];
            zoomSourceMode = (convertedItems[inspectedIdx] && convertedItems[inspectedIdx].url) ? "converted" : "original";
            inConvertView = true;
            resetZoomState();
            syncQualityControlForFormat();
            if (selectView) selectView.style.display = "none";
            if (convertView) convertView.style.display = "flex";
            if (dialogEl) dialogEl.classList.add("is-optimize-mode");
            renderConvertInspector();
        }

        function closeConverterSubView() {
            inConvertView = false;
            if (convertView) convertView.style.display = "none";
            if (selectView) selectView.style.display = "block";
            if (dialogEl) dialogEl.classList.remove("is-optimize-mode");
            renderPreviews();
        }

        async function convertIndices(indices) {
            const mimeType = (optFormat && optFormat.value) || "image/webp";
            const quality = Math.max(0.15, Math.min(1, (parseInt(optQuality ? optQuality.value : "82", 10) || 82) / 100));
            const maxWidth = parseInt(optMaxWidth ? optMaxWidth.value : "1280", 10) || 0;

            if (convRunBtn) convRunBtn.disabled = true;
            if (convRunAllBtn) convRunAllBtn.disabled = true;
            try {
                for (const idx of indices) {
                    const file = selectedFiles[idx];
                    if (!file || !isRasterImageFile(file)) continue;
                    if (!originalMeta[idx]) {
                        originalMeta[idx] = await readOriginalMeta(file);
                    }
                    const nextConv = await convertSingleImage(file, originalMeta[idx].url, mimeType, quality, maxWidth);
                    if (convertedItems[idx] && convertedItems[idx].url) {
                        URL.revokeObjectURL(convertedItems[idx].url);
                    }
                    convertedItems[idx] = nextConv;
                }
                zoomSourceMode = "converted";
                renderConvertInspector();
                renderPreviews();
            } finally {
                if (convRunBtn) convRunBtn.disabled = false;
                if (convRunAllBtn) convRunAllBtn.disabled = false;
            }
        }

        function formatBytes(bytes) {
            const val = Number(bytes || 0);
            if (val < 1024) return `${val} B`;
            if (val < 1024 * 1024) return `${(val / 1024).toFixed(1)} KB`;
            return `${(val / (1024 * 1024)).toFixed(2)} MB`;
        }

        function validateFile(file) {
            if (!file) return "Invalid file.";
            if (file.size === 0) return `"${file.name}" is empty.`;
            if (opts.maxBytes && file.size > opts.maxBytes) {
                const maxMb = Math.round(opts.maxBytes / (1024 * 1024));
                return `"${file.name}" exceeds ${maxMb} MB limit.`;
            }
            const nameLower = (file.name || "").toLowerCase();
            if ((opts.accept || "").includes(".doc") || (opts.accept || "").includes(".txt")) {
                const validExts = [".pdf", ".doc", ".docx", ".txt", ".csv", ".zip", ".md", ".json", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"];
                if (!validExts.some(ext => nameLower.endsWith(ext))) {
                    return `"${file.name}" has an unsupported extension.`;
                }
            } else if ((opts.accept || "").includes("pdf")) {
                if (!nameLower.endsWith(".pdf")) {
                    return `"${file.name}" must be a .pdf file.`;
                }
            } else if ((opts.accept || "").includes("image")) {
                const validExts = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"];
                if (!validExts.some(ext => nameLower.endsWith(ext))) {
                    return `"${file.name}" is not a supported image (PNG, JPG, WebP, GIF, SVG).`;
                }
            }
            return "";
        }

        function updateSubmitState() {
            if (activeTab === "library") {
                const count = selectedUrls.length;
                submitBtn.disabled = count === 0;
                submitBtn.innerHTML = opts.multiple && count > 0
                    ? `<i class="fas fa-check"></i> Use Selected (${count})`
                    : '<i class="fas fa-check"></i> Use Selected';
                if (libCountEl) {
                    libCountEl.style.display = count > 0 ? "inline-flex" : "none";
                    libCountEl.textContent = `${count} selected`;
                }
            } else {
                submitBtn.disabled = !selectedFiles.length;
                submitBtn.innerHTML = '<i class="fas fa-upload"></i> Upload';
            }
        }

        function matchesKind(asset) {
            if (!asset) return false;
            const kind = (asset.kind || "").toLowerCase();
            const fmt = (asset.format || "").toLowerCase();
            const urlLower = (asset.url || "").toLowerCase();
            if (resolvedKind === "image") return kind === "image";
            if (resolvedKind === "pdf") {
                return fmt === "pdf" || urlLower.endsWith(".pdf") || kind === "document";
            }
            if (resolvedKind === "document") return kind === "document";
            return true;
        }

        function getFilteredLibraryAssets() {
            const q = (libSearchInput ? libSearchInput.value : "").trim().toLowerCase();
            return libraryAssets.filter(asset => {
                if (!matchesKind(asset)) return false;
                if (!q) return true;
                const hay = `${asset.filename || ""} ${asset.folder || ""} ${asset.public_id || ""} ${asset.format || ""}`.toLowerCase();
                return hay.includes(q);
            });
        }

        function renderLibraryGrid() {
            if (!libGridEl) return;
            if (isLoadingLib) {
                libGridEl.innerHTML = `<div class="upload-lib-empty"><i class="fas fa-spinner fa-spin"></i><div>Loading Media Library...</div></div>`;
                if (libPagerEl) libPagerEl.style.display = "none";
                return;
            }
            const filtered = getFilteredLibraryAssets();

            if (!filtered.length) {
                const emptyHint = resolvedKind === "pdf"
                    ? "No matching PDF or document found in Media Library."
                    : "No matching image found in Media Library.";
                libGridEl.innerHTML = `<div class="upload-lib-empty"><i class="fas fa-photo-film"></i><div>${emptyHint} Switch to <strong>Upload New</strong> to upload one.</div></div>`;
                if (libPagerEl) {
                    if (libHasMore) {
                        libPagerEl.style.display = "flex";
                        if (libPageInfoEl) libPageInfoEl.textContent = "0 matches in loaded items";
                        if (libPrevBtn) libPrevBtn.disabled = true;
                        if (libNextBtn) libNextBtn.disabled = true;
                        if (libLoadMoreBtn) libLoadMoreBtn.style.display = "inline-flex";
                    } else {
                        libPagerEl.style.display = "none";
                    }
                }
                return;
            }

            const totalPages = Math.max(1, Math.ceil(filtered.length / LIB_PAGE_SIZE));
            if (libPage > totalPages) libPage = totalPages;
            if (libPage < 1) libPage = 1;
            const startIdx = (libPage - 1) * LIB_PAGE_SIZE;
            const pageItems = filtered.slice(startIdx, startIdx + LIB_PAGE_SIZE);

            libGridEl.innerHTML = pageItems.map(asset => {
                const isSelected = selectedUrls.includes(asset.url);
                const isDoc = asset.kind === "document" || (asset.format || "").toLowerCase() === "pdf";
                const fmtUpper = window.escapeHtml((asset.format || asset.resource_type || "FILE").toUpperCase());
                const dims = (!isDoc && asset.width && asset.height) ? ` · ${asset.width}x${asset.height}` : "";
                const mediaHtml = isDoc
                    ? `<div class="upload-lib-doc"><i class="fas fa-file-pdf"></i><span>${fmtUpper}</span></div>`
                    : `<img src="${window.escapeHtml(asset.url)}" alt="${window.escapeHtml(asset.filename || "Media asset")}" loading="lazy">`;
                return `
                    <button type="button" class="upload-lib-card ${isSelected ? "selected" : ""}" data-lib-url="${window.escapeHtml(asset.url)}" title="${window.escapeHtml(asset.public_id || asset.filename || "")}">
                        <div class="upload-lib-thumb">
                            ${mediaHtml}
                            <span class="upload-lib-check"><i class="fas fa-check"></i></span>
                        </div>
                        <div class="upload-lib-meta">
                            <div class="upload-lib-name">${window.escapeHtml(asset.filename || "file")}</div>
                            <div class="upload-lib-sub">${formatBytes(asset.bytes)}${dims}</div>
                        </div>
                    </button>
                `;
            }).join("");

            if (libPagerEl) {
                const showPager = totalPages > 1 || libHasMore;
                libPagerEl.style.display = showPager ? "flex" : "none";
                if (libPageInfoEl) {
                    const showingEnd = Math.min(startIdx + pageItems.length, filtered.length);
                    libPageInfoEl.textContent = `Showing ${startIdx + 1}-${showingEnd} of ${filtered.length}${libHasMore ? "+" : ""} (Page ${libPage}/${totalPages})`;
                }
                if (libPrevBtn) libPrevBtn.disabled = libPage <= 1;
                if (libNextBtn) libNextBtn.disabled = libPage >= totalPages && !libHasMore;
                if (libLoadMoreBtn) libLoadMoreBtn.style.display = libHasMore ? "inline-flex" : "none";
            }
        }

        function mergeAssets(existing, incoming) {
            const seen = new Set(existing.map(a => `${a.resource_type || ""}:${a.public_id || a.url || ""}`));
            const merged = existing.slice();
            (incoming || []).forEach(item => {
                const key = `${item.resource_type || ""}:${item.public_id || item.url || ""}`;
                if (!seen.has(key)) {
                    seen.add(key);
                    merged.push(item);
                }
            });
            return merged;
        }

        async function loadLibraryAssets(force, appendMore) {
            if (!useLibrary || !libGridEl) return;
            if (!force && !appendMore && cachedMediaLibraryState) {
                libraryAssets = cachedMediaLibraryState.assets;
                libNextCursors = Object.assign({ image: "", raw: "" }, cachedMediaLibraryState.nextCursors);
                libHasMore = Boolean(cachedMediaLibraryState.hasMore);
                renderLibraryGrid();
                return;
            }
            if (!appendMore) {
                isLoadingLib = true;
                libPage = 1;
                renderLibraryGrid();
            }
            errorEl.style.display = "none";
            try {
                const params = new URLSearchParams({ resource_type: "all", max_results: "100" });
                if (appendMore) {
                    if (libNextCursors.image) params.set("image_cursor", libNextCursors.image);
                    if (libNextCursors.raw) params.set("raw_cursor", libNextCursors.raw);
                }
                const res = await window.adminFetch(`/admin/api/cloudinary/assets?${params.toString()}`, {
                    button: appendMore ? libLoadMoreBtn : (force ? libRefreshBtn : null),
                    loadingText: appendMore ? "Loading..." : "Syncing..."
                });
                const incoming = Array.isArray(res.assets) ? res.assets : [];
                libraryAssets = appendMore ? mergeAssets(libraryAssets, incoming) : incoming;
                libNextCursors = Object.assign({ image: "", raw: "" }, res.next_cursors || {});
                libHasMore = Boolean(res.has_more);
                cachedMediaLibraryState = {
                    assets: libraryAssets,
                    nextCursors: libNextCursors,
                    hasMore: libHasMore
                };
                isLoadingLib = false;
                renderLibraryGrid();
            } catch (err) {
                isLoadingLib = false;
                if (!appendMore) libraryAssets = [];
                renderLibraryGrid();
                errorEl.textContent = err.message || "Unable to load Media Library.";
                errorEl.style.display = "block";
            }
        }

        function setTab(nextTab) {
            if (isUploading) return;
            activeTab = (useLibrary && nextTab === "library") ? "library" : "upload";
            errorEl.style.display = "none";
            errorEl.textContent = "";
            if (dialogEl) {
                dialogEl.classList.toggle("is-library-mode", activeTab === "library");
                dialogEl.classList.toggle("is-optimize-mode", activeTab === "upload" && inConvertView);
            }
            tabBtns.forEach(btn => {
                const isActive = btn.getAttribute("data-upload-tab") === activeTab;
                btn.classList.toggle("active", isActive);
                btn.setAttribute("aria-selected", isActive ? "true" : "false");
            });
            if (uploadPane) uploadPane.style.display = activeTab === "upload" ? "block" : "none";
            if (libraryPane) libraryPane.style.display = activeTab === "library" ? "block" : "none";
            updateSubmitState();
            if (activeTab === "library") {
                loadLibraryAssets(false);
            }
        }

        function renderPreviews() {
            revokePreviews();
            const rasterCount = selectedFiles.filter(isRasterImageFile).length;
            if (!selectedFiles.length) {
                previewList.style.display = "none";
                previewList.innerHTML = "";
                if (convertBar) convertBar.style.display = "none";
                if (inConvertView) closeConverterSubView();
                clearOriginalMeta();
                clearConvertedItems();
                updateSubmitState();
                return;
            }
            previewList.style.display = "flex";
            updateSubmitState();
            previewList.innerHTML = selectedFiles.map((file, idx) => {
                const isImg = (file.type || "").startsWith("image/") || /\.(png|jpe?g|webp|gif|svg|bmp)$/i.test(file.name);
                const isRaster = isRasterImageFile(file);
                const conv = convertedItems[idx];
                let thumbHtml = '<div class="upload-preview-thumb"><i class="fas fa-file-pdf"></i></div>';
                if (isImg) {
                    const objUrl = (conv && conv.url) || URL.createObjectURL(file);
                    if (!(conv && conv.url)) previewObjectUrls.push(objUrl);
                    thumbHtml = `<img class="upload-preview-thumb" src="${objUrl}" alt="Selected preview">`;
                }
                let sizeHtml = formatBytes(file.size);
                if (isRaster && conv && conv.file) {
                    const pct = file.size > 0 ? Math.round(((file.size - conv.file.size) / file.size) * 100) : 0;
                    const badgeCls = pct < 0 ? "upload-size-badge is-warn" : "upload-size-badge";
                    const pctLabel = pct >= 0 ? `-${pct}%` : `+${Math.abs(pct)}%`;
                    sizeHtml = `${formatBytes(file.size)} → <strong>${formatBytes(conv.file.size)} ${conv.extLabel}</strong> <span class="${badgeCls}">${pctLabel}</span>`;
                }
                const inspectBtnHtml = isRaster
                    ? `<button type="button" class="btn btn-ghost btn-sm" data-inspect-idx="${idx}" title="Convert / Zoom inspect"><i class="fas fa-compress"></i></button>`
                    : "";
                return `
                    <div class="upload-preview-row">
                        ${thumbHtml}
                        <div class="upload-preview-meta">
                            <div class="upload-preview-name">${window.escapeHtml((conv && conv.file ? conv.file.name : file.name))}</div>
                            <div class="upload-preview-size">${sizeHtml}</div>
                        </div>
                        <div class="upload-preview-actions">
                            ${inspectBtnHtml}
                            <button type="button" class="upload-preview-remove" data-remove-idx="${idx}" title="Remove">&times;</button>
                        </div>
                    </div>
                `;
            }).join("");

            if (convertBar) {
                if (rasterCount > 0) {
                    convertBar.style.display = "flex";
                    const convertedCount = convertedItems.filter(Boolean).length;
                    if (convertBarText) {
                        convertBarText.textContent = convertedCount > 0
                            ? `${convertedCount} of ${rasterCount} image(s) converted`
                            : `${rasterCount} image${rasterCount > 1 ? "s" : ""} ready — convert to WebP/JPG/PNG or compress?`;
                    }
                    if (openConverterBtn) {
                        openConverterBtn.innerHTML = convertedCount > 0
                            ? '<i class="fas fa-sliders"></i> Edit Conversion / Zoom'
                            : '<i class="fas fa-compress"></i> Convert / Compress';
                    }
                } else {
                    convertBar.style.display = "none";
                }
            }
        }

        function acceptFiles(fileList) {
            const incoming = Array.from(fileList || []);
            if (!incoming.length) return;
            errorEl.style.display = "none";
            errorEl.textContent = "";

            const candidates = opts.multiple ? incoming : [incoming[0]];
            const accepted = [];
            const errors = [];
            candidates.forEach(f => {
                const err = validateFile(f);
                if (err) errors.push(err);
                else accepted.push(f);
            });

            if (errors.length) {
                errorEl.textContent = errors.join(" ");
                errorEl.style.display = "block";
            }
            if (accepted.length) {
                if (!opts.multiple) {
                    clearOriginalMeta();
                    clearConvertedItems();
                }
                selectedFiles = opts.multiple ? selectedFiles.concat(accepted) : [accepted[0]];
                renderPreviews();
            }
        }

        function cleanup() {
            if (isUploading) return;
            backdrop.classList.remove("open");
            if (dialogEl) {
                dialogEl.classList.remove("is-library-mode");
                dialogEl.classList.remove("is-optimize-mode");
            }
            revokePreviews();
            clearOriginalMeta();
            clearConvertedItems();
            selectedFiles = [];
            selectedUrls = [];
            inConvertView = false;
            inspectedIdx = 0;
            resetZoomState();
            previewList.innerHTML = "";
            previewList.style.display = "none";
            if (selectView) selectView.style.display = "block";
            if (convertView) convertView.style.display = "none";
            if (convertBar) convertBar.style.display = "none";
            if (convThumbsEl) convThumbsEl.innerHTML = "";
            if (libGridEl) libGridEl.innerHTML = "";
            if (libPagerEl) libPagerEl.style.display = "none";
            if (libCountEl) libCountEl.style.display = "none";
            dropzone.classList.remove("drag-over");

            tabBtns.forEach(btn => btn.removeEventListener("click", onTabClick));
            if (libSearchInput) libSearchInput.removeEventListener("input", onLibSearch);
            if (libRefreshBtn) libRefreshBtn.removeEventListener("click", onLibRefresh);
            if (libPrevBtn) libPrevBtn.removeEventListener("click", onLibPrev);
            if (libNextBtn) libNextBtn.removeEventListener("click", onLibNext);
            if (libLoadMoreBtn) libLoadMoreBtn.removeEventListener("click", onLibLoadMore);
            if (libGridEl) {
                libGridEl.removeEventListener("click", onLibCardClick);
                libGridEl.removeEventListener("dblclick", onLibCardDblClick);
            }
            if (openConverterBtn) openConverterBtn.removeEventListener("click", onOpenConverter);
            if (convBackBtn) convBackBtn.removeEventListener("click", closeConverterSubView);
            if (convThumbsEl) convThumbsEl.removeEventListener("click", onConvThumbClick);
            if (optFormat) optFormat.removeEventListener("change", onFormatChange);
            if (optQuality) optQuality.removeEventListener("input", onQualitySlide);
            if (convRunBtn) convRunBtn.removeEventListener("click", onConvRunSingle);
            if (convRunAllBtn) convRunAllBtn.removeEventListener("click", onConvRunAll);
            if (convResetBtn) convResetBtn.removeEventListener("click", onConvResetCurrent);
            zoomModeBtns.forEach(btn => btn.removeEventListener("click", onZoomModeClick));
            if (zoomInBtn) zoomInBtn.removeEventListener("click", onZoomIn);
            if (zoomOutBtn) zoomOutBtn.removeEventListener("click", onZoomOut);
            if (zoomResetBtn) zoomResetBtn.removeEventListener("click", onZoomReset);
            if (downloadWebpBtn) downloadWebpBtn.removeEventListener("click", onDownloadWebp);
            if (zoomViewport) {
                zoomViewport.removeEventListener("wheel", onZoomWheel);
                zoomViewport.removeEventListener("pointerdown", onPanStart);
                zoomViewport.removeEventListener("pointermove", onPanMove);
                zoomViewport.removeEventListener("pointerup", onPanEnd);
                zoomViewport.removeEventListener("pointercancel", onPanEnd);
                zoomViewport.removeEventListener("touchstart", onTouchStart);
                zoomViewport.removeEventListener("touchmove", onTouchMove);
                zoomViewport.removeEventListener("touchend", onTouchEnd);
                zoomViewport.removeEventListener("touchcancel", onTouchEnd);
            }
            selectBtn.removeEventListener("click", onSelectClick);
            dropzone.removeEventListener("click", onDropzoneClick);
            dropzone.removeEventListener("keydown", onDropzoneKey);
            dropzone.removeEventListener("dragover", onDragOver);
            dropzone.removeEventListener("dragleave", onDragLeave);
            dropzone.removeEventListener("drop", onDrop);
            fileInput.removeEventListener("change", onInputChange);
            previewList.removeEventListener("click", onRemoveClick);
            submitBtn.removeEventListener("click", onSubmit);
            cancelBtn.removeEventListener("click", cleanup);
            closeBtn.removeEventListener("click", cleanup);
            backdrop.removeEventListener("click", onBackdrop);
            document.removeEventListener("keydown", onEscape);
        }

        function onTabClick(e) {
            const btn = e.currentTarget;
            if (!btn) return;
            setTab(btn.getAttribute("data-upload-tab") || "upload");
        }
        function onLibSearch() {
            libPage = 1;
            renderLibraryGrid();
        }
        function onLibRefresh() {
            loadLibraryAssets(true, false);
        }
        function onLibPrev() {
            if (libPage > 1) {
                libPage -= 1;
                renderLibraryGrid();
            }
        }
        async function onLibNext() {
            const totalPages = Math.max(1, Math.ceil(getFilteredLibraryAssets().length / LIB_PAGE_SIZE));
            if (libPage < totalPages) {
                libPage += 1;
                renderLibraryGrid();
            } else if (libHasMore) {
                await loadLibraryAssets(false, true);
                libPage += 1;
                renderLibraryGrid();
            }
        }
        function onLibLoadMore() {
            if (libHasMore) loadLibraryAssets(false, true);
        }
        function onLibCardClick(e) {
            const card = e.target.closest("[data-lib-url]");
            if (!card) return;
            const url = card.getAttribute("data-lib-url") || "";
            if (!url) return;
            if (opts.multiple) {
                if (selectedUrls.includes(url)) {
                    selectedUrls = selectedUrls.filter(u => u !== url);
                } else {
                    selectedUrls.push(url);
                }
            } else {
                selectedUrls = [url];
            }
            renderLibraryGrid();
            updateSubmitState();
        }
        function onLibCardDblClick(e) {
            if (opts.multiple) return;
            const card = e.target.closest("[data-lib-url]");
            if (!card) return;
            const url = card.getAttribute("data-lib-url") || "";
            if (!url) return;
            selectedUrls = [url];
            onSubmit();
        }
        function onSelectClick(e) {
            e.stopPropagation();
            fileInput.click();
        }
        function onDropzoneClick(e) {
            if (e.target === selectBtn || selectBtn.contains(e.target)) return;
            fileInput.click();
        }
        function onDropzoneKey(e) {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInput.click();
            }
        }
        function onDragOver(e) {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.add("drag-over");
        }
        function onDragLeave(e) {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.remove("drag-over");
        }
        function onDrop(e) {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.remove("drag-over");
            if (e.dataTransfer && e.dataTransfer.files) {
                acceptFiles(e.dataTransfer.files);
            }
        }
        function onInputChange() {
            acceptFiles(fileInput.files);
            fileInput.value = "";
        }
        function onRemoveClick(e) {
            const inspectBtn = e.target.closest("[data-inspect-idx]");
            if (inspectBtn) {
                const idx = parseInt(inspectBtn.getAttribute("data-inspect-idx"), 10);
                if (!Number.isNaN(idx)) {
                    openConverterSubView(idx);
                }
                return;
            }
            const btn = e.target.closest("[data-remove-idx]");
            if (!btn || isUploading) return;
            const idx = parseInt(btn.getAttribute("data-remove-idx"), 10);
            if (!Number.isNaN(idx)) {
                if (originalMeta[idx] && originalMeta[idx].url) URL.revokeObjectURL(originalMeta[idx].url);
                if (convertedItems[idx] && convertedItems[idx].url) URL.revokeObjectURL(convertedItems[idx].url);
                selectedFiles.splice(idx, 1);
                originalMeta.splice(idx, 1);
                convertedItems.splice(idx, 1);
                renderPreviews();
            }
        }
        function onOpenConverter() {
            openConverterSubView(0);
        }
        function onConvThumbClick(e) {
            const btn = e.target.closest("[data-conv-select]");
            if (!btn) return;
            const idx = parseInt(btn.getAttribute("data-conv-select"), 10);
            if (!Number.isNaN(idx)) {
                inspectedIdx = idx;
                zoomSourceMode = (convertedItems[idx] && convertedItems[idx].url) ? "converted" : "original";
                resetZoomState();
                renderConvertInspector();
            }
        }
        function onFormatChange() {
            syncQualityControlForFormat();
        }
        function onQualitySlide() {
            syncQualityControlForFormat();
        }
        function onConvRunSingle() {
            convertIndices([inspectedIdx]);
        }
        function onConvRunAll() {
            const rasterIndices = selectedFiles
                .map((f, i) => (isRasterImageFile(f) ? i : -1))
                .filter(i => i >= 0);
            convertIndices(rasterIndices);
        }
        function onConvResetCurrent() {
            if (convertedItems[inspectedIdx] && convertedItems[inspectedIdx].url) {
                URL.revokeObjectURL(convertedItems[inspectedIdx].url);
            }
            convertedItems[inspectedIdx] = null;
            zoomSourceMode = "original";
            renderConvertInspector();
            renderPreviews();
        }
        function onZoomModeClick(e) {
            const src = e.currentTarget && e.currentTarget.getAttribute("data-zoom-src");
            if (!src) return;
            zoomSourceMode = src;
            renderConvertInspector();
        }
        function onZoomIn() {
            const step = zoomScale >= 4 ? 1 : 0.5;
            zoomScale = Math.min(8, +(zoomScale + step).toFixed(2));
            applyZoomTransform();
        }
        function onZoomOut() {
            const step = zoomScale > 4 ? 1 : 0.5;
            zoomScale = Math.max(1, +(zoomScale - step).toFixed(2));
            if (zoomScale === 1) { panX = 0; panY = 0; }
            applyZoomTransform();
        }
        function onZoomReset() {
            resetZoomState();
        }
        function onZoomWheel(e) {
            e.preventDefault();
            const step = zoomScale >= 4 ? 0.5 : 0.25;
            const delta = e.deltaY < 0 ? step : -step;
            zoomScale = Math.max(1, Math.min(8, +(zoomScale + delta).toFixed(2)));
            if (zoomScale === 1) { panX = 0; panY = 0; }
            applyZoomTransform();
        }
        function onPanStart(e) {
            if (e.pointerType === "touch" || zoomScale <= 1) return;
            isPanning = true;
            panStartX = e.clientX - panX;
            panStartY = e.clientY - panY;
            if (zoomViewport) {
                zoomViewport.classList.add("is-dragging");
                try { zoomViewport.setPointerCapture(e.pointerId); } catch (_) {}
            }
        }
        function onPanMove(e) {
            if (!isPanning || e.pointerType === "touch") return;
            panX = e.clientX - panStartX;
            panY = e.clientY - panStartY;
            applyZoomTransform();
        }
        function onPanEnd() {
            isPanning = false;
            if (zoomViewport && !isPinching && !touchPanning) {
                zoomViewport.classList.remove("is-dragging");
            }
        }
        function getTouchDist(t1, t2) {
            return Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
        }
        function getTouchMid(t1, t2) {
            return { x: (t1.clientX + t2.clientX) / 2, y: (t1.clientY + t2.clientY) / 2 };
        }
        function onTouchStart(e) {
            if (!e.touches) return;
            if (e.touches.length === 2) {
                e.preventDefault();
                isPinching = true;
                touchPanning = false;
                touchMoved = true;
                pinchStartDist = Math.max(1, getTouchDist(e.touches[0], e.touches[1]));
                pinchStartScale = zoomScale;
                const mid = getTouchMid(e.touches[0], e.touches[1]);
                pinchStartMidX = mid.x;
                pinchStartMidY = mid.y;
                pinchStartPanX = panX;
                pinchStartPanY = panY;
                if (zoomViewport) zoomViewport.classList.add("is-dragging");
            } else if (e.touches.length === 1) {
                isPinching = false;
                touchMoved = false;
                touchPanning = zoomScale > 1;
                panStartX = e.touches[0].clientX - panX;
                panStartY = e.touches[0].clientY - panY;
                if (touchPanning && zoomViewport) zoomViewport.classList.add("is-dragging");
            }
        }
        function onTouchMove(e) {
            if (!e.touches) return;
            if (e.touches.length === 2 && isPinching) {
                e.preventDefault();
                const dist = getTouchDist(e.touches[0], e.touches[1]);
                const mid = getTouchMid(e.touches[0], e.touches[1]);
                const nextScale = Math.max(1, Math.min(8, +(pinchStartScale * (dist / pinchStartDist)).toFixed(2)));
                zoomScale = nextScale;
                if (zoomScale <= 1) {
                    panX = 0;
                    panY = 0;
                } else {
                    panX = pinchStartPanX + (mid.x - pinchStartMidX);
                    panY = pinchStartPanY + (mid.y - pinchStartMidY);
                }
                applyZoomTransform();
            } else if (e.touches.length === 1 && zoomScale > 1) {
                e.preventDefault();
                touchMoved = true;
                touchPanning = true;
                panX = e.touches[0].clientX - panStartX;
                panY = e.touches[0].clientY - panStartY;
                applyZoomTransform();
            }
        }
        function onTouchEnd(e) {
            const remaining = e.touches ? e.touches.length : 0;
            if (remaining === 1) {
                isPinching = false;
                touchPanning = zoomScale > 1;
                panStartX = e.touches[0].clientX - panX;
                panStartY = e.touches[0].clientY - panY;
                return;
            }
            if (remaining === 0) {
                if (!isPinching && !touchMoved && e.changedTouches && e.changedTouches.length === 1) {
                    const now = Date.now();
                    if (now - lastTapTime < 300) {
                        e.preventDefault();
                        if (zoomScale > 1) {
                            resetZoomState();
                        } else {
                            zoomScale = 2.5;
                            panX = 0;
                            panY = 0;
                            applyZoomTransform();
                        }
                        lastTapTime = 0;
                    } else {
                        lastTapTime = now;
                    }
                }
                isPinching = false;
                touchPanning = false;
                if (zoomViewport && !isPanning) zoomViewport.classList.remove("is-dragging");
            }
        }
        function onDownloadWebp() {
            const item = convertedItems[inspectedIdx];
            if (!item || !item.url) return;
            const a = document.createElement("a");
            a.href = item.url;
            a.download = item.file ? item.file.name : "converted.webp";
            document.body.appendChild(a);
            a.click();
            a.remove();
        }
        function onBackdrop(e) {
            if (e.target === backdrop) cleanup();
        }
        function onEscape(e) {
            if (e.key === "Escape") cleanup();
        }

        async function onSubmit() {
            if (activeTab === "library") {
                if (!selectedUrls.length) return;
                const picked = selectedUrls.map(u => {
                    const found = libraryAssets.find(a => a.url === u) || {};
                    return {
                        url: u,
                        filename: found.filename || "",
                        kind: found.kind || "",
                        fromLibrary: true
                    };
                });
                cleanup();
                if (typeof opts.onUploaded === "function") {
                    opts.onUploaded(picked);
                }
                return;
            }

            if (!selectedFiles.length || isUploading) return;
            isUploading = true;
            cancelBtn.disabled = true;
            closeBtn.disabled = true;
            errorEl.style.display = "none";
            const results = [];
            const total = selectedFiles.length;
            try {
                for (let i = 0; i < total; i++) {
                    const origFile = selectedFiles[i];
                    const convItem = convertedItems[i];
                    const fileToUpload = (isRasterImageFile(origFile) && convItem && convItem.file)
                        ? convItem.file
                        : origFile;
                    const fd = new FormData();
                    fd.append(opts.fieldName, fileToUpload);
                    if (opts.extraFields && typeof opts.extraFields === "object") {
                        Object.entries(opts.extraFields).forEach(([k, v]) => {
                            if (v !== undefined && v !== null) fd.append(k, String(v));
                        });
                    }
                    const label = total > 1 ? `Uploading (${i + 1}/${total})...` : "Uploading...";
                    const res = await window.adminFetch(opts.endpoint, {
                        method: "POST",
                        button: submitBtn,
                        loadingText: label,
                        body: fd
                    });
                    results.push(res);
                }
                cachedMediaLibraryState = null;
                isUploading = false;
                cancelBtn.disabled = false;
                closeBtn.disabled = false;
                cleanup();
                if (typeof opts.onUploaded === "function") {
                    opts.onUploaded(results);
                }
            } catch (err) {
                isUploading = false;
                cancelBtn.disabled = false;
                closeBtn.disabled = false;
                errorEl.textContent = err.message || "Upload failed.";
                errorEl.style.display = "block";
            }
        }

        tabBtns.forEach(btn => btn.addEventListener("click", onTabClick));
        if (libSearchInput) libSearchInput.addEventListener("input", onLibSearch);
        if (libRefreshBtn) libRefreshBtn.addEventListener("click", onLibRefresh);
        if (libPrevBtn) libPrevBtn.addEventListener("click", onLibPrev);
        if (libNextBtn) libNextBtn.addEventListener("click", onLibNext);
        if (libLoadMoreBtn) libLoadMoreBtn.addEventListener("click", onLibLoadMore);
        if (libGridEl) {
            libGridEl.addEventListener("click", onLibCardClick);
            libGridEl.addEventListener("dblclick", onLibCardDblClick);
        }
        if (openConverterBtn) openConverterBtn.addEventListener("click", onOpenConverter);
        if (convBackBtn) convBackBtn.addEventListener("click", closeConverterSubView);
        if (convThumbsEl) convThumbsEl.addEventListener("click", onConvThumbClick);
        if (optFormat) optFormat.addEventListener("change", onFormatChange);
        if (optQuality) optQuality.addEventListener("input", onQualitySlide);
        if (convRunBtn) convRunBtn.addEventListener("click", onConvRunSingle);
        if (convRunAllBtn) convRunAllBtn.addEventListener("click", onConvRunAll);
        if (convResetBtn) convResetBtn.addEventListener("click", onConvResetCurrent);
        zoomModeBtns.forEach(btn => btn.addEventListener("click", onZoomModeClick));
        if (zoomInBtn) zoomInBtn.addEventListener("click", onZoomIn);
        if (zoomOutBtn) zoomOutBtn.addEventListener("click", onZoomOut);
        if (zoomResetBtn) zoomResetBtn.addEventListener("click", onZoomReset);
        if (downloadWebpBtn) downloadWebpBtn.addEventListener("click", onDownloadWebp);
        if (zoomViewport) {
            zoomViewport.addEventListener("wheel", onZoomWheel, { passive: false });
            zoomViewport.addEventListener("pointerdown", onPanStart);
            zoomViewport.addEventListener("pointermove", onPanMove);
            zoomViewport.addEventListener("pointerup", onPanEnd);
            zoomViewport.addEventListener("pointercancel", onPanEnd);
            zoomViewport.addEventListener("touchstart", onTouchStart, { passive: false });
            zoomViewport.addEventListener("touchmove", onTouchMove, { passive: false });
            zoomViewport.addEventListener("touchend", onTouchEnd, { passive: false });
            zoomViewport.addEventListener("touchcancel", onTouchEnd);
        }
        selectBtn.addEventListener("click", onSelectClick);
        dropzone.addEventListener("click", onDropzoneClick);
        dropzone.addEventListener("keydown", onDropzoneKey);
        dropzone.addEventListener("dragover", onDragOver);
        dropzone.addEventListener("dragleave", onDragLeave);
        dropzone.addEventListener("drop", onDrop);
        fileInput.addEventListener("change", onInputChange);
        previewList.addEventListener("click", onRemoveClick);
        submitBtn.addEventListener("click", onSubmit);
        cancelBtn.addEventListener("click", cleanup);
        closeBtn.addEventListener("click", cleanup);
        backdrop.addEventListener("click", onBackdrop);
        document.addEventListener("keydown", onEscape);

        renderPreviews();
        if (Array.isArray(opts.initialFiles) && opts.initialFiles.length) {
            acceptFiles(opts.initialFiles);
        }
        setTab(activeTab);
        if (opts.openConverter && activeTab === "upload" && selectedFiles.some(isRasterImageFile)) {
            openConverterSubView(0);
        }
        backdrop.classList.add("open");
    };
})();


(function () {
    "use strict";

    // Reusable 60fps Pointer Drag-and-Drop with FLIP animation & drop placeholder
    window.initSortableBoard = function (opts) {
        const board = opts.board;
        if (!board) return;

        const itemSelector = opts.itemSelector || ".sortable-card";
        const handleSelector = opts.handleSelector || ".drag-handle";
        const placeholderClass = opts.placeholderClass || "project-drop-placeholder";
        const placeholderText = opts.placeholderText || "Drop here";
        const canSwap = opts.canSwap || (() => true);
        const bannerEl = opts.banner || null;
        const onOrderVisualUpdate = opts.onOrderVisualUpdate || (() => {});
        const onDropComplete = opts.onDropComplete || (async () => {});
        const getIds = () => Array.from(board.querySelectorAll(itemSelector)).map(el => el.dataset.id || el.dataset.projectId);

        let savedOrderKey = getIds().join(",");

        function syncBanner() {
            const isDirty = getIds().join(",") !== savedOrderKey;
            if (bannerEl) {
                bannerEl.classList.toggle("visible", isDirty);
            }
            if (typeof opts.onDirtyChange === "function") {
                opts.onDirtyChange(isDirty, getIds());
            }
            return isDirty;
        }

        board.__sortableController = {
            sync: () => {
                onOrderVisualUpdate();
                return syncBanner();
            },
            markSaved: () => {
                savedOrderKey = getIds().join(",");
                syncBanner();
            }
        };

        let activeCard = null;
        let placeholder = null;
        let initialOrderKey = "";
        let startPointerX = 0;
        let startPointerY = 0;
        let currentX = 0;
        let currentY = 0;
        let rafId = null;
        let hasMoved = false;

        function animateFlip(siblings, mutateDom) {
            const firstRects = new Map();
            siblings.forEach(c => firstRects.set(c, c.getBoundingClientRect().top));
            mutateDom();
            siblings.forEach(c => {
                const lastTop = c.getBoundingClientRect().top;
                const deltaY = firstRects.get(c) - lastTop;
                if (Math.abs(deltaY) > 0.5) {
                    c.style.transition = "none";
                    c.style.transform = `translate3d(0, ${deltaY}px, 0)`;
                    requestAnimationFrame(() => {
                        c.style.transition = "transform 0.24s cubic-bezier(0.22, 1, 0.36, 1)";
                        c.style.transform = "translate3d(0, 0, 0)";
                    });
                }
            });
        }

        function startFloating(card) {
            const animAncestor = board.closest(".dash-anim-in");
            if (animAncestor) {
                animAncestor.style.animation = "none";
                animAncestor.style.transform = "none";
            }
            board.querySelectorAll(".dash-row-reveal").forEach(el => {
                el.classList.remove("dash-row-reveal");
                el.style.animation = "none";
            });
            const rect = card.getBoundingClientRect();
            placeholder = document.createElement("div");
            placeholder.className = placeholderClass;
            placeholder.style.height = rect.height + "px";
            placeholder.innerHTML = `<span><i class="fas fa-arrow-down-up-across-line"></i> ${placeholderText}</span>`;
            board.insertBefore(placeholder, card);

            card.classList.add("is-floating");
            card.style.position = "fixed";
            card.style.left = rect.left + "px";
            card.style.top = rect.top + "px";
            card.style.width = rect.width + "px";
            card.style.margin = "0";
            card.style.zIndex = "9999";
            document.body.classList.add("is-dragging-projects");
        }

        function renderFloatingPosition() {
            rafId = null;
            if (!activeCard || !hasMoved) return;
            const dx = Math.max(-12, Math.min(12, (currentX - startPointerX) * 0.14));
            const dy = currentY - startPointerY;
            activeCard.style.transform = `translate3d(${dx}px, ${dy}px, 0) scale(1.016) rotate(0.3deg)`;

            if (currentY < 85) window.scrollBy(0, -10);
            else if (currentY > window.innerHeight - 85) window.scrollBy(0, 10);

            const siblings = Array.from(board.querySelectorAll(itemSelector)).filter(c => c !== activeCard);
            for (const candidate of siblings) {
                if (!canSwap(activeCard, candidate)) continue;
                const rect = candidate.getBoundingClientRect();
                const midY = rect.top + rect.height / 2;
                if (currentY >= rect.top && currentY <= rect.bottom) {
                    const targetRef = currentY < midY ? candidate : candidate.nextElementSibling;
                    if (placeholder.nextElementSibling !== targetRef && placeholder !== targetRef) {
                        animateFlip(siblings, () => {
                            board.insertBefore(placeholder, targetRef);
                        });
                    }
                    break;
                }
            }
        }

        board.addEventListener("pointerdown", function (e) {
            const handle = e.target.closest(handleSelector);
            if (!handle) return;
            const card = handle.closest(itemSelector);
            if (!card) return;

            e.preventDefault();
            activeCard = card;
            hasMoved = false;
            startPointerX = e.clientX;
            startPointerY = e.clientY;
            currentX = e.clientX;
            currentY = e.clientY;
            initialOrderKey = getIds().join(",");
            if (handle.setPointerCapture) {
                try { handle.setPointerCapture(e.pointerId); } catch (_) {}
            }
        });

        document.addEventListener("pointermove", function (e) {
            if (!activeCard) return;
            currentX = e.clientX;
            currentY = e.clientY;
            if (!hasMoved) {
                if (Math.abs(currentY - startPointerY) < 4) return;
                hasMoved = true;
                startFloating(activeCard);
            }
            if (!rafId) {
                rafId = requestAnimationFrame(renderFloatingPosition);
            }
        });

        async function finishDrag() {
            if (!activeCard) return;
            if (rafId) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }
            const card = activeCard;
            activeCard = null;
            document.body.classList.remove("is-dragging-projects");

            if (hasMoved && placeholder && placeholder.parentNode) {
                board.insertBefore(card, placeholder);
                placeholder.remove();
            }
            placeholder = null;

            card.classList.remove("is-floating", "dragging");
            card.style.position = "";
            card.style.left = "";
            card.style.top = "";
            card.style.width = "";
            card.style.margin = "";
            card.style.transform = "";

            const moved = hasMoved && getIds().join(",") !== initialOrderKey;
            if (moved) {
                onOrderVisualUpdate();
                const isDirty = syncBanner();
                if (isDirty) {
                    await onDropComplete(getIds());
                }
            }
        }

        document.addEventListener("pointerup", finishDrag);
        document.addEventListener("pointercancel", finishDrag);
    };
})();


(function () {
    "use strict";

    // Smoothly scroll to edit form (especially helpful on mobile stacked layouts) and highlight it
    window.scrollToFormAndHighlight = function (formEl, focusEl) {
        if (!formEl) return;
        const y = formEl.getBoundingClientRect().top + window.scrollY - 78;
        window.scrollTo({
            top: Math.max(0, y),
            behavior: "smooth"
        });
        formEl.classList.remove("form-highlight-pulse");
        void formEl.offsetWidth;
        formEl.classList.add("form-highlight-pulse");
        setTimeout(() => {
            formEl.classList.remove("form-highlight-pulse");
            if (focusEl && typeof focusEl.focus === "function") {
                try { focusEl.focus({ preventScroll: true }); } catch (_) { focusEl.focus(); }
            }
        }, 420);
    };
})();
