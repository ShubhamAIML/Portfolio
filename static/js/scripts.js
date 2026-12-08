// Preloader: dismiss immediately so SSR content appears with zero wait
document.addEventListener('DOMContentLoaded', function () {
    const preloader = document.querySelector('.preloader');
    if (!preloader) return;
    preloader.classList.add('fade-out');
    preloader.style.display = 'none';
});

const themeToggle = document.querySelector('#checkbox');

// Set default theme on page load
const savedTheme = localStorage.getItem('theme') || 'dark';
document.documentElement.setAttribute('data-theme', savedTheme);
document.documentElement.style.backgroundColor = savedTheme === 'dark' ? '#0f0f1a' : '#ffffff';
if (themeToggle) themeToggle.checked = savedTheme === 'dark';

// Toggle handler
if (themeToggle) {
  themeToggle.addEventListener('change', function () {
    const newTheme = this.checked ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', newTheme);
    document.documentElement.style.backgroundColor = newTheme === 'dark' ? '#0f0f1a' : '#ffffff';
    localStorage.setItem('theme', newTheme);
  });
}


// Sidebar Toggle for Mobile
const hamburger = document.querySelector('.hamburger');
const sidebar = document.querySelector('.sidebar');
const sidebarClose = document.querySelector('.sidebar-close');
const overlay = document.querySelector('.overlay');

hamburger.addEventListener('click', function () {
    sidebar.classList.add('active');
    overlay.classList.add('active');
});

sidebarClose.addEventListener('click', function () {
    sidebar.classList.remove('active');
    overlay.classList.remove('active');
});

overlay.addEventListener('click', function () {
    sidebar.classList.remove('active');
    overlay.classList.remove('active');
});

// Function to handle CV download (supports both local /static/ and external Google Drive URLs)
function downloadCV(event) {
    const pdfUrl = (event.currentTarget.getAttribute('href') || '').trim();
    if (!pdfUrl || pdfUrl === '#') {
        event.preventDefault();
        return;
    }
    if (/^https?:\/\//i.test(pdfUrl)) {
        // External URL (e.g. Google Drive direct download / view) — let browser open cleanly
        event.preventDefault();
        window.open(pdfUrl, '_blank', 'noopener,noreferrer');
        return;
    }

    event.preventDefault();
    const a = document.createElement('a');
    a.style.display = 'none';
    a.href = pdfUrl;
    a.download = "Resume.pdf";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
        document.body.removeChild(a);
    }, 100);
}

// Validate Resume PDF Availability (skip cross-origin CORS HEAD requests for external URLs)
document.addEventListener('DOMContentLoaded', function() {
    const downloadCvBtn = document.querySelector('.download-cv-btn');
    const downloadResumeBtn = document.querySelector('.download-resume-btn');
    const resumeUrl = ((downloadCvBtn && downloadCvBtn.getAttribute('href')) ||
                       (downloadResumeBtn && downloadResumeBtn.getAttribute('href')) || '').trim();

    if (!resumeUrl || resumeUrl === '#') {
        if (downloadCvBtn) downloadCvBtn.style.display = 'none';
        if (downloadResumeBtn) downloadResumeBtn.style.display = 'none';
        return;
    }

    if (/^https?:\/\//i.test(resumeUrl)) {
        // External links (Google Drive, etc.) block cross-origin HEAD; keep visible!
        return;
    }

    fetch(resumeUrl, { method: 'HEAD' })
        .then(response => {
            if (!response.ok) {
                if (downloadCvBtn) downloadCvBtn.style.display = 'none';
                if (downloadResumeBtn) downloadResumeBtn.style.display = 'none';
            }
        })
        .catch(() => {
            if (downloadCvBtn) downloadCvBtn.style.display = 'none';
            if (downloadResumeBtn) downloadResumeBtn.style.display = 'none';
        });
});

// Function to toggle mobile number field based on service selection
function toggleMobileNumber(service) {
    const mobileGroup = document.getElementById('mobileNumberGroup');
    const mobileInput = document.getElementById('mobileNumber');
    if (!mobileGroup || !mobileInput) return;
    if (service && service !== 'None' && service !== 'Other') {
        mobileGroup.classList.remove('is-hidden');
        mobileGroup.style.display = 'block';
        mobileInput.setAttribute('required', 'required');
    } else {
        mobileGroup.classList.add('is-hidden');
        mobileGroup.style.display = '';
        mobileInput.removeAttribute('required');
    }
}

// Function to scroll to contact form and pre-select a service
function scrollToContactWithService(serviceName) {
    // Pre-select the service in the dropdown
    const serviceDropdown = document.getElementById('service');
    if (serviceDropdown) {
        // Find the option that matches or contains the service name
        for (let i = 0; i < serviceDropdown.options.length; i++) {
            if (serviceDropdown.options[i].text.includes(serviceName)) {
                serviceDropdown.selectedIndex = i;
                toggleMobileNumber(serviceName); // Show mobile field for service purchase
                break;
            }
        }
    }
    
    // Scroll to contact section with smooth scrolling
    const contactSection = document.getElementById('contact');
    if (contactSection) {
        window.scrollTo({
            top: contactSection.offsetTop - 80,
            behavior: 'smooth'
        });
    }
    
    // Focus on the name field after scrolling
    setTimeout(() => {
        const nameField = document.getElementById('name'); // Assuming 'name' is the ID of the name input field
        if (nameField) nameField.focus();
    }, 800);
}

// Combined 60fps requestAnimationFrame Scroll Handler (Scroll-to-Top + Active Nav Highlight)
const scrollTopBtn = document.querySelector('.scroll-top');
if (scrollTopBtn) {
    scrollTopBtn.addEventListener('click', function () {
        window.scrollTo({
            top: 0,
            behavior: 'smooth'
        });
    });
}

(function () {
    let scrollTicking = false;
    const sections = Array.from(document.querySelectorAll('section[id]'));
    const navLinks = Array.from(document.querySelectorAll('.nav-links a, .sidebar-links a'));

    function updateOnScroll() {
        scrollTicking = false;
        const y = window.scrollY;
        if (scrollTopBtn) {
            scrollTopBtn.classList.toggle('active', y > 300);
        }
        if (sections.length && navLinks.length) {
            let currentSection = '';
            for (let i = 0; i < sections.length; i++) {
                const sec = sections[i];
                const top = sec.offsetTop - 110;
                if (y >= top && y < top + sec.offsetHeight) {
                    currentSection = sec.id;
                    break;
                }
            }
            for (let i = 0; i < navLinks.length; i++) {
                const link = navLinks[i];
                const href = link.getAttribute('href') || '';
                const hashIdx = href.indexOf('#');
                const targetId = hashIdx >= 0 ? href.slice(hashIdx + 1) : '';
                link.classList.toggle('active', Boolean(currentSection && targetId === currentSection));
            }
        }
    }

    window.addEventListener('scroll', function () {
        if (!scrollTicking) {
            scrollTicking = true;
            requestAnimationFrame(updateOnScroll);
        }
    }, { passive: true });
})();

// Prefetch same-origin pages on hover/touchstart for instant navigation (no artificial delay)
function setupPageTransitions() {
    const prefetched = new Set();
    function prefetchUrl(href) {
        if (!href || !href.startsWith('/') || href.startsWith('/#') || href.startsWith('/admin') || prefetched.has(href)) return;
        prefetched.add(href);
        const linkEl = document.createElement('link');
        linkEl.rel = 'prefetch';
        linkEl.as = 'document';
        linkEl.href = href;
        document.head.appendChild(linkEl);
    }

    document.addEventListener('pointerenter', function (e) {
        const anchor = e.target && e.target.closest ? e.target.closest('a[href^="/"]') : null;
        if (anchor && !anchor.hasAttribute('download')) {
            prefetchUrl(anchor.getAttribute('href'));
        }
    }, true);

    document.addEventListener('touchstart', function (e) {
        const anchor = e.target && e.target.closest ? e.target.closest('a[href^="/"]') : null;
        if (anchor && !anchor.hasAttribute('download')) {
            prefetchUrl(anchor.getAttribute('href'));
        }
    }, { passive: true });
}
// Preserve instant browser Back/Forward cache (bfcache) without forcing full page reloads
window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
        document.body.classList.remove('fade-out');
        const tr = document.querySelector('.page-transition');
        if (tr) tr.classList.remove('active');
        const active = document.activeElement;
        if (active && active.matches && active.matches('a, button, [role="button"]')) {
            active.blur();
        }
    }
});

// Clear pointer-triggered focus boxes on links/buttons while preserving keyboard Tab focus
document.addEventListener('click', function (e) {
    if (e.detail === 0) return;
    const target = e.target && e.target.closest ? e.target.closest('a, button, [role="button"]') : null;
    if (target && typeof target.blur === 'function') {
        target.blur();
    }
});
// Make "Explore My Work" button behave like Projects nav link
document.addEventListener('DOMContentLoaded', function() {
    // Set up page transitions
    setupPageTransitions();
    
    const exploreWorkBtn = document.getElementById('explore-work-btn');
    if (exploreWorkBtn) {
        exploreWorkBtn.addEventListener('click', function(e) {
            e.preventDefault();
            const projectsSection = document.getElementById('projects');
            if (projectsSection) {
                window.scrollTo({
                    top: projectsSection.offsetTop - 80,
                    behavior: 'smooth'
                });
            }
        });
    }
});

// Smooth Scrolling for Nav Links
document.addEventListener('DOMContentLoaded', function() {
    document.querySelectorAll('.nav-links a, .sidebar-links a').forEach(anchor => {
        anchor.addEventListener('click', function (e) {
            const href = this.getAttribute('href');
            
            // Handle external links (like /projects)
            if (href.startsWith('/') && !href.startsWith('/#')) {
                return; // Let the browser handle the navigation
            }
            
            e.preventDefault();
            
            // Handle links to index page sections from projects page
            if (href.includes('/#')) {
                const targetId = href.substring(href.indexOf('#') + 1);
                // If we're not on the index page, navigate to index with hash
                if (window.location.pathname !== '/' && window.location.pathname !== '/index.html') {
                    window.location.href = '/#' + targetId;
                    return;
                }
                // Otherwise, scroll to the section on this page
                const targetElement = document.getElementById(targetId);
                if (targetElement) {
                    window.scrollTo({
                        top: targetElement.offsetTop - 80,
                        behavior: 'smooth'
                    });
                }
            } else if (href.includes('#')) {
                const targetId = href.substring(href.indexOf('#') + 1);
                const targetElement = document.getElementById(targetId);
                if (targetElement) {
                    window.scrollTo({
                        top: targetElement.offsetTop - 80,
                        behavior: 'smooth'
                    });
                }
            }
            
            // Update active class for nav links
            document.querySelectorAll('.nav-links a, .sidebar-links a').forEach(link => {
                link.classList.remove('active');
            });
            this.classList.add('active');
            
            // Close sidebar on link click (mobile)
            sidebar.classList.remove('active');
            overlay.classList.remove('active');
        });
    });
});

// Smooth scroll spy now handled by unified RAF listener above

// Particles.js Initialization with Arrows and Dots
document.addEventListener('DOMContentLoaded', function() {
    if (typeof particlesJS !== 'undefined') {
        particlesJS('particles-js', {
            "particles": {
                "number": {
                    "value": 46,
                    "density": {
                        "enable": true,
                        "value_area": 950
                    }
                },
                "color": {
                    "value": "#4a6cf7"
                },
                "shape": {
                    "type": ["circle", "triangle"], // Added triangle for arrow-like shapes
                    "stroke": {
                        "width": 0,
                        "color": "#000000"
                    },
                    "polygon": {
                        "nb_sides": 3 // Triangle for arrows
                    }
                },
                "opacity": {
                    "value": 0.5,
                    "random": false
                },
                "size": {
                    "value": 3,
                    "random": true
                },
                "line_linked": {
                    "enable": true,
                    "distance": 150,
                    "color": "#4a6cf7",
                    "opacity": 0.4,
                    "width": 1
                },
                "move": {
                    "enable": true,
                    "speed": 2,
                    "direction": "none",
                    "random": false,
                    "straight": false,
                    "out_mode": "out",
                    "bounce": false
                }
            },
            "interactivity": {
                "detect_on": "canvas",
                "events": {
                    "onhover": {
                        "enable": true,
                        "mode": "repulse"
                    },
                    "onclick": {
                        "enable": true,
                        "mode": "push"
                    },
                    "resize": true
                }
            },
            "retina_detect": true
        });
    }
    
    // Add event listeners to CV download buttons
    const cvButtons = document.querySelectorAll('.download-cv-btn, .download-resume-btn');
    cvButtons.forEach(button => {
        button.addEventListener('click', downloadCV);
    });
});

// AOS Animation Initialization with instant fast-scroll pre-reveal
document.addEventListener('DOMContentLoaded', function() {
    if (typeof AOS !== 'undefined') {
        AOS.init({
            duration: 380,
            offset: 10,
            throttleDelay: 16,
            debounceDelay: 16,
            once: true,
            mirror: false,
            easing: 'ease-out-cubic'
        });
    }

    // Reveal approaching [data-aos] sections early so fast flings never show blank content
    const aosEls = Array.from(document.querySelectorAll('[data-aos]'));
    if (aosEls.length && 'IntersectionObserver' in window) {
        const preRevealObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting || entry.boundingClientRect.top < window.innerHeight + 220) {
                    entry.target.classList.add('aos-animate');
                    preRevealObserver.unobserve(entry.target);
                }
            });
        }, {
            rootMargin: '260px 0px 260px 0px',
            threshold: 0
        });
        aosEls.forEach(el => preRevealObserver.observe(el));
    } else {
        aosEls.forEach(el => el.classList.add('aos-animate'));
    }
});

// 60fps requestAnimationFrame 3D Tilt Effect for Hero Image
const heroImage = document.querySelector('.hero-image-container');
if (heroImage) {
    let tiltRaf = null;
    let lastTiltX = 0;
    let lastTiltY = 0;
    heroImage.addEventListener('mousemove', function (e) {
        const rect = heroImage.getBoundingClientRect();
        const x = e.clientX - rect.left - rect.width / 2;
        const y = e.clientY - rect.top - rect.height / 2;
        lastTiltX = (y / rect.height) * 16;
        lastTiltY = -(x / rect.width) * 16;
        if (!tiltRaf) {
            tiltRaf = requestAnimationFrame(function () {
                tiltRaf = null;
                heroImage.style.transform = `perspective(1000px) rotateX(${lastTiltX}deg) rotateY(${lastTiltY}deg)`;
            });
        }
    }, { passive: true });

    heroImage.addEventListener('mouseleave', function () {
        if (tiltRaf) {
            cancelAnimationFrame(tiltRaf);
            tiltRaf = null;
        }
        heroImage.style.transition = 'transform 0.45s cubic-bezier(0.22, 1, 0.36, 1)';
        heroImage.style.transform = 'perspective(1000px) rotateX(0deg) rotateY(0deg)';
        setTimeout(() => {
            heroImage.style.transition = '';
        }, 450);
    });
}

// Toast Notification helper (clean floating notification for contact & status feedback)
function showToast(options) {
    const opts = options || {};
    const type = opts.type === 'error' ? 'error' : (opts.type === 'info' ? 'info' : 'success');
    const title = opts.title || (type === 'error' ? 'Something went wrong' : 'Success');
    const message = opts.message || '';
    const duration = typeof opts.duration === 'number' ? opts.duration : 4500;

    let container = document.getElementById('toastContainer');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toastContainer';
        container.className = 'toast-container';
        container.setAttribute('aria-live', 'polite');
        document.body.appendChild(container);
    }

    const esc = typeof escapeHtml === 'function' ? escapeHtml : (v) => String(v || '');
    const iconClass = type === 'error'
        ? 'fas fa-circle-exclamation'
        : (type === 'info' ? 'fas fa-circle-info' : 'fas fa-circle-check');

    const toast = document.createElement('div');
    toast.className = `toast-item toast-${type}`;
    toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
    toast.innerHTML = `
        <div class="toast-icon"><i class="${iconClass}"></i></div>
        <div class="toast-body">
            <strong class="toast-title">${esc(title)}</strong>
            ${message ? `<p class="toast-text">${esc(message)}</p>` : ''}
        </div>
        <button type="button" class="toast-close" aria-label="Dismiss notification">&times;</button>
    `;

    let closed = false;
    const dismiss = () => {
        if (closed) return;
        closed = true;
        toast.classList.add('toast-leave');
        setTimeout(() => {
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }, 280);
    };

    const closeBtn = toast.querySelector('.toast-close');
    if (closeBtn) closeBtn.addEventListener('click', dismiss);

    container.appendChild(toast);
    requestAnimationFrame(() => toast.classList.add('toast-show'));

    let timerId = setTimeout(dismiss, duration);
    toast.addEventListener('mouseenter', () => {
        clearTimeout(timerId);
    });
    toast.addEventListener('mouseleave', () => {
        timerId = setTimeout(dismiss, 1800);
    });
}

// Contact Form Submission with Toast Notification
const contactForm = document.getElementById('contactForm');
if (contactForm) {
    const submitBtn = document.getElementById('submitButton');
    const originalText = submitBtn.innerHTML;

    contactForm.addEventListener('submit', function (e) {
        e.preventDefault();

        const inputs = Array.from(contactForm.querySelectorAll('input, textarea, select'));
        const allValid = inputs.every(input => validateInput(input));
        if (!allValid) {
            showToast({
                type: 'error',
                title: 'Please Check Your Details',
                message: 'Fill in all required fields with a valid email address and message.',
            });
            return;
        }

        submitBtn.disabled = true;
        submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Sending...';

        const formData = new FormData(contactForm);

        fetch('/contact', {
            method: 'POST',
            body: formData
        })
        .then(async response => {
            const data = await response.json().catch(() => ({}));
            if (!response.ok || data.status !== 'success') {
                throw new Error(data.message || 'Unable to send message right now.');
            }
            return data;
        })
        .then(data => {
            showToast({
                type: 'success',
                title: 'Message Sent',
                message: data.message || 'Thank you for reaching out. I will get back to you soon.',
            });
            contactForm.reset();
            toggleMobileNumber('');
        })
        .catch(error => {
            showToast({
                type: 'error',
                title: 'Message Not Sent',
                message: error.message || 'There was an error submitting your form. Please try again later.',
            });
        })
        .finally(() => {
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalText;
        });
    });
}


// Function to show error message (no longer needed, replaced by catch block)
// Removed this function as it's now handled in the catch block above

// Initialize project data dynamically from Flask /api/projects
document.addEventListener('DOMContentLoaded', function() {
    const mainProjectsGrid = document.getElementById('main-projects-grid');
    if (mainProjectsGrid) {
        const defaultLimit = parseInt(mainProjectsGrid.getAttribute('data-default-limit') || '3', 10) || 3;
        const isHomeSsr = mainProjectsGrid.getAttribute('data-ssr-projects') === 'true';

        function applySsrFeaturedLimit() {
            const cards = Array.from(mainProjectsGrid.querySelectorAll('.project-card'));
            let count = defaultLimit;
            if (window.innerWidth >= 768 && window.innerWidth <= 1024) {
                count = Math.max(4, defaultLimit);
            }
            cards.forEach((card, idx) => {
                card.style.display = idx < count ? '' : 'none';
            });
        }

        function renderFeaturedGrid(featuredProjects) {
            let count = defaultLimit;
            if (window.innerWidth >= 768 && window.innerWidth <= 1024) {
                count = Math.max(4, defaultLimit);
            }
            const projectsToShow = featuredProjects.slice(0, count);
            if (!projectsToShow.length) {
                mainProjectsGrid.innerHTML = '<p style="text-align:center; color: var(--secondary-color); grid-column: 1 / -1;">No featured projects published yet.</p>';
                return;
            }
            mainProjectsGrid.innerHTML = projectsToShow.map(project => createProjectCard(project)).join('');
        }

        if (isHomeSsr) {
            applySsrFeaturedLimit();
            let lastIsTablet = window.innerWidth >= 768 && window.innerWidth <= 1024;
            window.addEventListener('resize', function() {
                const isTablet = window.innerWidth >= 768 && window.innerWidth <= 1024;
                if (isTablet !== lastIsTablet) {
                    lastIsTablet = isTablet;
                    applySsrFeaturedLimit();
                }
            }, { passive: true });
        } else {
            fetch('/api/projects?featured=true')
                .then(response => {
                    if (!response.ok) throw new Error('Failed to load featured projects');
                    return response.json();
                })
                .then(payload => {
                    const featuredProjects = Array.isArray(payload.projects) ? payload.projects : [];
                    renderFeaturedGrid(featuredProjects);

                    let lastIsTablet = window.innerWidth >= 768 && window.innerWidth <= 1024;
                    window.addEventListener('resize', function() {
                        const isTablet = window.innerWidth >= 768 && window.innerWidth <= 1024;
                        if (isTablet !== lastIsTablet) {
                            lastIsTablet = isTablet;
                            renderFeaturedGrid(featuredProjects);
                        }
                    }, { passive: true });
                })
                .catch(err => {
                    console.error('Error loading featured projects:', err);
                    mainProjectsGrid.innerHTML = '<p style="text-align:center; color: var(--secondary-color); grid-column: 1 / -1;">Unable to load projects right now. Please try refreshing the page.</p>';
                });
        }
    }

    const allProjectsGrid = document.getElementById('all-projects-grid');
    if (allProjectsGrid) {
        if (allProjectsGrid.getAttribute('data-ssr-projects') === 'true') {
            setupCategoryFiltering();
        } else {
            fetch('/api/projects')
                .then(response => {
                    if (!response.ok) throw new Error('Failed to load projects');
                    return response.json();
                })
                .then(payload => {
                    const allProjects = Array.isArray(payload.projects) ? payload.projects : [];
                    if (!allProjects.length) {
                        allProjectsGrid.innerHTML = '<p style="text-align:center; color: var(--secondary-color); grid-column: 1 / -1;">No published projects available yet.</p>';
                        return;
                    }
                    allProjectsGrid.innerHTML = allProjects.map(project => createProjectCard(project)).join('');
                    setupCategoryFiltering();
                })
                .catch(err => {
                    console.error('Error loading all projects:', err);
                    allProjectsGrid.innerHTML = '<p style="text-align:center; color: var(--secondary-color); grid-column: 1 / -1;">Unable to load projects right now. Please try again later.</p>';
                });
        }
    }
    
    // Handle ongoing projects display based on screen size
    function adjustOngoingProjects() {
        const ongoingContainer = document.getElementById('ongoingProjectsContainer') || document.querySelector('.ongoing-projects-container');
        if (!ongoingContainer) return;
        const ongoingProjects = ongoingContainer.querySelectorAll('.ongoing-project-card');
        ongoingProjects.forEach(project => {
            project.style.display = 'block';
        });
        if (window.innerWidth >= 1025) {
            ongoingProjects.forEach((project, index) => {
                if (index >= 3) project.style.display = 'none';
            });
        } else if (window.innerWidth >= 768 && window.innerWidth <= 1024) {
            ongoingProjects.forEach((project, index) => {
                if (index >= 4) project.style.display = 'none';
            });
        } else {
            ongoingProjects.forEach((project, index) => {
                if (index >= 3) project.style.display = 'none';
            });
        }
    }
    adjustOngoingProjects();
    window.addEventListener('resize', adjustOngoingProjects, { passive: true });

    // Apply SSR ongoing progress widths cleanly without inline Jinja CSS syntax
    function applyOngoingProgressWidths() {
        document.querySelectorAll('.progress[data-progress]').forEach(bar => {
            const pct = Math.max(0, Math.min(100, parseInt(bar.dataset.progress || '0', 10) || 0));
            bar.style.width = pct + '%';
        });
    }
    applyOngoingProgressWidths();

    // Delegated click handler for Service cards -> scroll to Contact with preselected service
    const servicesContainerEl = document.getElementById('servicesContainer');
    if (servicesContainerEl) {
        servicesContainerEl.addEventListener('click', function (e) {
            const priceCard = e.target.closest('.service-price[data-service-name]');
            if (priceCard && typeof scrollToContactWithService === 'function') {
                scrollToContactWithService(priceCard.dataset.serviceName || '');
            }
        });
    }

    // Non-blocking Public Hydration: if cold cache rendered shimmer shell, fetch parallel /api/portfolio
    if (document.body && document.body.dataset.needsHydration === 'true') {
        const esc = typeof escapeHtml === 'function' ? escapeHtml : (v) => String(v || '');
        fetch('/api/portfolio')
            .then(r => {
                if (!r.ok) throw new Error('Failed to load portfolio metadata');
                return r.json();
            })
            .then(data => {
                const profile = data.profile || {};
                const settings = data.settings || {};
                const skills = Array.isArray(data.skills) ? data.skills : [];
                const education = Array.isArray(data.education) ? data.education : [];
                const experience = Array.isArray(data.experience) ? data.experience : [];
                const ongoing = Array.isArray(data.ongoing_projects) ? data.ongoing_projects : [];
                const services = Array.isArray(data.services) ? data.services : [];

                if (settings.site_title || profile.full_name) {
                    document.title = settings.site_title || `${profile.full_name} - AI/ML Portfolio`;
                }
                const nextName = profile.full_name || '';
                const heroName = document.getElementById('heroFullName');
                if (heroName && heroName.textContent !== nextName) {
                    heroName.textContent = nextName;
                }

                const nextIntro = profile.short_intro || '';
                const heroSubWrap = document.getElementById('heroSubtitleWrap');
                const heroSubEl = document.getElementById('heroSubtitle');
                if (heroSubWrap && (!heroSubEl || heroSubEl.textContent !== nextIntro)) {
                    heroSubWrap.innerHTML = `<p class="hero-subtitle" id="heroSubtitle">${esc(nextIntro)}</p>`;
                }

                const heroImg = document.getElementById('heroProfileImg');
                if (heroImg && profile.profile_image_url && heroImg.getAttribute('src') !== profile.profile_image_url) {
                    heroImg.src = profile.profile_image_url;
                    heroImg.alt = profile.full_name || 'Profile';
                }

                const resumeUrl = (profile.resume_url || '').trim();
                const heroCvBtn = document.getElementById('heroCvBtn');
                const resumeBtn = document.getElementById('resumeDownloadBtn');
                const resumeWrap = document.getElementById('resumeDownloadWrap');
                [heroCvBtn, resumeBtn].forEach(btn => {
                    if (!btn) return;
                    if (resumeUrl) {
                        btn.href = resumeUrl;
                        btn.classList.remove('is-hidden');
                        btn.style.display = '';
                    } else {
                        btn.classList.add('is-hidden');
                    }
                });
                if (resumeWrap) {
                    resumeWrap.classList.toggle('is-hidden', !resumeUrl);
                }

                const aboutHeading = document.getElementById('aboutHeading');
                if (aboutHeading && aboutHeading.textContent !== (profile.about_heading || '')) {
                    aboutHeading.textContent = profile.about_heading || '';
                }
                const aboutParas = document.getElementById('aboutParagraphs');
                if (aboutParas) {
                    const rawAbout = (profile.about_description || '').trim();
                    const paras = rawAbout ? rawAbout.split(/\n\s*\n/).filter(Boolean) : [];
                    aboutParas.innerHTML = paras.map(p => `<p>${esc(p)}</p>`).join('');
                }

                const skillsBox = document.getElementById('skillsTags');
                if (skillsBox) {
                    skillsBox.innerHTML = skills.map(s =>
                        `<span class="skill-tag" title="${esc(s.category)} (${Number(s.proficiency || 0)}%)"><i class="${esc(s.icon || 'fas fa-code')}"></i> ${esc(s.name)}</span>`
                    ).join('');
                }

                const eduBox = document.getElementById('educationList');
                if (eduBox) {
                    eduBox.innerHTML = education.map(edu => `
                        <div class="resume-item">
                            <span class="resume-date">${esc(edu.start_date)}${edu.end_date ? ' - ' + esc(edu.end_date) : ''}</span>
                            <h3>${esc(edu.degree)}</h3>
                            <h4>${esc(edu.institution)}${edu.field_of_study ? ' · ' + esc(edu.field_of_study) : ''}${edu.grade_or_score ? ' (' + esc(edu.grade_or_score) + ')' : ''}</h4>
                            ${edu.description ? `<p>${esc(edu.description)}</p>` : ''}
                        </div>
                    `).join('');
                }

                const expBox = document.getElementById('experienceList');
                if (expBox) {
                    expBox.innerHTML = experience.map(exp => `
                        <div class="resume-item">
                            <span class="resume-date">${esc(exp.start_date)} - ${exp.is_current ? 'Present' : esc(exp.end_date)}</span>
                            <h3>${esc(exp.job_title)}</h3>
                            <h4>${esc(exp.company_name)}${exp.location ? ' · ' + esc(exp.location) : ''}</h4>
                            <p>${esc(exp.description)}</p>
                        </div>
                    `).join('');
                }

                const ongBox = document.getElementById('ongoingProjectsContainer');
                if (ongBox) {
                    ongBox.innerHTML = ongoing.map(op => `
                        <div class="ongoing-project-card">
                            <div class="ongoing-project-header">
                                <div class="ongoing-project-icon"><i class="${esc(op.icon || 'fas fa-rocket')}"></i></div>
                                <div class="ongoing-project-status">
                                    <span class="status-badge">${esc(op.stage_label)}</span>
                                    <div class="progress-bar"><div class="progress" style="width: ${Number(op.progress || 0)}%;"></div></div>
                                    <span class="progress-text">${Number(op.progress || 0)}% Complete</span>
                                </div>
                            </div>
                            <h3 class="ongoing-project-title">${esc(op.title)}</h3>
                            <p class="ongoing-project-description">${esc(op.description)}</p>
                            <div class="ongoing-project-tech">${(op.technologies || []).map(t => `<span class="tech-tag">${esc(t)}</span>`).join('')}</div>
                            ${op.timeline_text ? `<div class="ongoing-project-timeline"><i class="fas fa-calendar-alt"></i><span>${esc(op.timeline_text)}</span></div>` : ''}
                        </div>
                    `).join('');
                    adjustOngoingProjects();
                }

                const srvBox = document.getElementById('servicesContainer');
                if (srvBox) {
                    srvBox.innerHTML = services.map(srv => `
                        <div class="service-card">
                            <div class="service-icon"><i class="${esc(srv.icon || 'fas fa-cogs')}"></i></div>
                            <h3 class="service-title">${esc(srv.title)}</h3>
                            <p class="service-description">${esc(srv.description)}</p>
                            <div class="service-features">
                                ${(srv.features || []).map(f => `<div class="service-feature"><i class="fas fa-check-circle"></i><span>${esc(f)}</span></div>`).join('')}
                            </div>
                            ${srv.starting_price ? `<div class="service-price" data-service-name="${esc(srv.title)}"><span>Starting at ${esc(srv.currency || '$')}${esc(srv.starting_price)}</span></div>` : ''}
                        </div>
                    `).join('');
                }

                const srvSelect = document.getElementById('service');
                if (srvSelect) {
                    srvSelect.innerHTML = `<option value="" disabled selected>Choose a service...</option><option value="None">None</option>` +
                        services.map(srv => `<option value="${esc(srv.title)}">${esc(srv.title)}</option>`).join('') +
                        `<option value="Other">Other (Please specify)</option>`;
                }

                const contactDetails = document.getElementById('contactDetails');
                if (contactDetails) {
                    const cEmail = settings.contact_email || profile.email || '';
                    let html = cEmail ? `<div class="contact-detail"><i class="fas fa-envelope"></i><span>${esc(cEmail)}</span></div>` : '';
                    if (profile.location) html += `<div class="contact-detail"><i class="fas fa-map-marker-alt"></i><span>${esc(profile.location)}</span></div>`;
                    if (profile.phone) html += `<div class="contact-detail"><i class="fas fa-phone"></i><span>${esc(profile.phone)}</span></div>`;
                    contactDetails.innerHTML = html;
                }

                const buildSocialLinks = (prof) => {
                    let sHtml = '';
                    if (prof.github_url) sHtml += `<a href="${esc(prof.github_url)}" target="_blank" rel="noopener noreferrer"><i class="fab fa-github"></i></a>`;
                    if (prof.linkedin_url) sHtml += `<a href="${esc(prof.linkedin_url)}" target="_blank" rel="noopener noreferrer"><i class="fab fa-linkedin"></i></a>`;
                    if (prof.kaggle_url) sHtml += `<a href="${esc(prof.kaggle_url)}" target="_blank" rel="noopener noreferrer"><i class="fab fa-kaggle"></i></a>`;
                    if (prof.twitter_url) sHtml += `<a href="${esc(prof.twitter_url)}" target="_blank" rel="noopener noreferrer"><i class="fa-brands fa-x-twitter"></i></a>`;
                    (prof.other_social_links || []).forEach(ex => {
                        if (ex && ex.url) sHtml += `<a href="${esc(ex.url)}" target="_blank" rel="noopener noreferrer" title="${esc(ex.label || 'Link')}"><i class="${esc(ex.icon || 'fas fa-link')}"></i></a>`;
                    });
                    return sHtml;
                };
                const socialHtml = buildSocialLinks(profile);
                const cSocials = document.getElementById('contactSocialLinks');
                if (cSocials) cSocials.innerHTML = socialHtml;
                const fSocials = document.getElementById('footerSocialLinks');
                if (fSocials) fSocials.innerHTML = socialHtml;

                const fDesc = document.getElementById('footerDescription');
                if (fDesc) {
                    fDesc.textContent = settings.site_description || '';
                    fDesc.classList.toggle('is-hidden', !settings.site_description);
                }
                const fCopy = document.getElementById('footerCopyright');
                if (fCopy) fCopy.textContent = `© ${profile.full_name || settings.site_title || 'ShubCodeX'}. All rights reserved.`;

                if (typeof AOS !== 'undefined') AOS.refresh();
            })
            .catch(err => {
                console.error('Portfolio hydration error:', err);
            });
    }
});

// Function to set up category filtering with enhanced animation
function setupCategoryFiltering() {
    const categoryButtons = document.querySelectorAll('.category-btn');
    const projectCards = document.querySelectorAll('.project-card');
    
    if (categoryButtons.length > 0 && projectCards.length > 0) {
        categoryButtons.forEach(button => {
            button.addEventListener('click', function(e) {
                // Remove active class from all buttons
                categoryButtons.forEach(btn => btn.classList.remove('active'));
                
                // Add active class to clicked button
                this.classList.add('active');
                
                // Create particle effect at click position
                createParticles(e.clientX, e.clientY, this.getAttribute('data-category'));
                
                const category = this.getAttribute('data-category');
                
                // First hide all cards with animation
                projectCards.forEach(card => {
                    card.classList.add('hidden');
                    card.classList.remove('appearing');
                });
                
                // After animation completes, show the matching cards
                setTimeout(() => {
                    projectCards.forEach(card => {
                        const cardCategories = card.getAttribute('data-category').split(' ');
                        
                        if (category === 'all' || cardCategories.includes(category)) {
                            card.style.display = 'flex';
                            card.classList.remove('hidden');
                            
                            // Stagger the appearance of cards
                            setTimeout(() => {
                                card.classList.add('appearing');
                            }, Math.random() * 200); // Random delay for each card
                        } else {
                            setTimeout(() => {
                                card.style.display = 'none';
                            }, 600);
                        }
                    });
                }, 600); // Match the transition duration in CSS
            });
        });
    }
}

// Function to create particle effects
function createParticles(x, y, category) {
    const colors = {
        'all': ['#4a6cf7', '#c53df4'],
        'machine-learning': ['#4a6cf7', '#6d8dff'],
        'deep-learning': ['#8a3bf9', '#c53df4'],
        'nlp': ['#4a6cf7', '#a742f5'],
        'computer-vision': ['#6d8dff', '#e14aff'],
        'web-app': ['#4a6cf7', '#8a3bf9']
    };
    
    // Default colors if category not found
    const particleColors = colors[category] || ['#4a6cf7', '#c53df4'];
    
    // Create 20 particles
    for (let i = 0; i < 20; i++) {
        const particle = document.createElement('div');
        particle.className = 'particle';
        
        // Random size between 5 and 15px
        const size = Math.random() * 10 + 5;
        particle.style.width = `${size}px`;
        particle.style.height = `${size}px`;
        
        // Random position around click point
        const angle = Math.random() * Math.PI * 2;
        const distance = Math.random() * 100;
        const posX = x + Math.cos(angle) * distance;
        const posY = y + Math.sin(angle) * distance;
        
        particle.style.left = `${posX}px`;
        particle.style.top = `${posY}px`;
        
        // Random color from the category colors
        const colorIndex = Math.floor(Math.random() * particleColors.length);
        particle.style.backgroundColor = particleColors[colorIndex];
        
        // Random animation duration
        const duration = Math.random() * 0.5 + 0.5; // 0.5 to 1 second
        particle.style.animation = `particle-animation ${duration}s ease-out forwards`;
        
        // Add to DOM
        document.body.appendChild(particle);
        
        // Remove after animation completes
        setTimeout(() => {
            document.body.removeChild(particle);
        }, duration * 1000);
    }
}

// Native loading="lazy" handles project thumbnails smoothly without scroll-event reflows.

// Initialize tooltips if any
document.addEventListener('DOMContentLoaded', function() {
    const tooltips = document.querySelectorAll('[data-tooltip]');
    
    tooltips.forEach(tooltip => {
        tooltip.addEventListener('mouseenter', function() {
            const tooltipText = this.getAttribute('data-tooltip');
            const tooltipEl = document.createElement('div');
            tooltipEl.className = 'tooltip';
            tooltipEl.textContent = tooltipText;
            document.body.appendChild(tooltipEl);
            
            const rect = this.getBoundingClientRect();
            tooltipEl.style.top = rect.top - tooltipEl.offsetHeight - 10 + 'px';
            tooltipEl.style.left = rect.left + (rect.width / 2) - (tooltipEl.offsetWidth / 2) + 'px';
            tooltipEl.style.opacity = '1';
        });
        
        tooltip.addEventListener('mouseleave', function() {
            const tooltipEl = document.querySelector('.tooltip');
            if (tooltipEl) {
                tooltipEl.remove();
            }
        });
    });
});

// Handle form validation
document.addEventListener('DOMContentLoaded', function() {
    const forms = document.querySelectorAll('form');
    
    forms.forEach(form => {
        const inputs = form.querySelectorAll('input, textarea, select');
        
        inputs.forEach(input => {
            input.addEventListener('blur', function() {
                validateInput(this);
            });
            
            input.addEventListener('input', function() {
                if (this.classList.contains('is-invalid')) {
                    validateInput(this);
                }
            });
        });
        
        form.addEventListener('submit', function(e) {
            let isValid = true;
            
            inputs.forEach(input => {
                if (!validateInput(input)) {
                    isValid = false;
                }
            });
            
            if (!isValid) {
                e.preventDefault();
            }
        });
    });
});

// Function to validate form inputs
function validateInput(input) {
    if (input.hasAttribute('required') && !input.value.trim()) {
        input.classList.add('is-invalid');
        return false;
    } else if (input.type === 'email' && input.value.trim() && !isValidEmail(input.value)) {
        input.classList.add('is-invalid');
        return false;
    } else if (input.type === 'tel' && input.value.trim() && !isValidPhone(input.value)) {
        input.classList.add('is-invalid');
        return false;
    } else {
        input.classList.remove('is-invalid');
        return true;
    }
}

// Email validation function
function isValidEmail(email) {
    const re = /^(([^<>()\[\]\\.,;:\s@"]+(\.[^<>()\[\]\\.,;:\s@"]+)*)|(".+"))@((\[[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\])|(([a-zA-Z\-0-9]+\.)+[a-zA-Z]{2,}))$/;
    return re.test(String(email).toLowerCase());
}

// Phone validation function
function isValidPhone(phone) {
    const re = /^\+?\d{10,15}$/;
    return re.test(String(phone));
}

// Secret admin shortcut: 10 consecutive clicks on the profile image opens /admin
document.addEventListener('DOMContentLoaded', function() {
    const profileImgWrap = document.querySelector('.hero-image-container');
    if (!profileImgWrap) return;

    let consecutiveClicks = 0;
    let resetTimer = null;

    profileImgWrap.addEventListener('click', function(e) {
        e.stopPropagation();
        consecutiveClicks += 1;
        clearTimeout(resetTimer);

        if (consecutiveClicks >= 10) {
            consecutiveClicks = 0;
            window.location.href = '/admin';
            return;
        }

        resetTimer = setTimeout(function() {
            consecutiveClicks = 0;
        }, 2500);
    });

    document.addEventListener('click', function(e) {
        if (!profileImgWrap.contains(e.target)) {
            consecutiveClicks = 0;
            clearTimeout(resetTimer);
        }
    });
});

// Click anywhere on a project card (outside action links) -> open its full Project Detail page
document.addEventListener('click', function (e) {
    const card = e.target.closest('.project-card[data-detail-url]');
    if (!card) return;
    if (e.target.closest('a, button')) return;
    const selectedText = window.getSelection ? window.getSelection().toString() : '';
    if (selectedText) return;
    const targetUrl = card.getAttribute('data-detail-url');
    if (targetUrl) {
        window.location.href = targetUrl;
    }
});

// Project Detail Page: Share link & Fullscreen Screenshot Lightbox
document.addEventListener('DOMContentLoaded', function () {
    const copyBtn = document.getElementById('copyProjectLinkBtn');
    if (copyBtn) {
        copyBtn.addEventListener('click', async function () {
            try {
                await navigator.clipboard.writeText(window.location.href);
                if (typeof showToast === 'function') {
                    showToast({
                        type: 'success',
                        title: 'Project Link Copied!',
                        message: 'You can now paste and share this project showcase URL.',
                    });
                }
            } catch (_) {
                if (typeof showToast === 'function') {
                    showToast({
                        type: 'info',
                        title: 'Copy Link',
                        message: window.location.href,
                    });
                }
            }
        });
    }

    const lightbox = document.getElementById('pdLightbox');
    const triggers = Array.from(document.querySelectorAll('.pd-lightbox-trigger'));
    if (!lightbox || !triggers.length) return;

    const lbImg = document.getElementById('pdLightboxImg');
    const lbCaption = document.getElementById('pdLightboxCaption');
    const closeBtn = document.getElementById('pdLightboxClose');
    const prevBtn = document.getElementById('pdLightboxPrev');
    const nextBtn = document.getElementById('pdLightboxNext');
    let currentIdx = 0;

    function showSlide(index) {
        currentIdx = (index + triggers.length) % triggers.length;
        const item = triggers[currentIdx];
        const src = item.getAttribute('data-lightbox-src') || '';
        const cap = item.getAttribute('data-lightbox-caption') || '';
        if (lbImg) lbImg.src = src;
        if (lbCaption) lbCaption.textContent = cap;
        const showNav = triggers.length > 1;
        if (prevBtn) prevBtn.style.display = showNav ? 'flex' : 'none';
        if (nextBtn) nextBtn.style.display = showNav ? 'flex' : 'none';
    }

    function openLightbox(index) {
        showSlide(index);
        lightbox.classList.add('open');
        document.body.style.overflow = 'hidden';
    }

    function closeLightbox() {
        lightbox.classList.remove('open');
        document.body.style.overflow = '';
    }

    triggers.forEach((btn, idx) => {
        btn.addEventListener('click', function () {
            openLightbox(idx);
        });
    });

    if (closeBtn) closeBtn.addEventListener('click', closeLightbox);
    if (prevBtn) prevBtn.addEventListener('click', () => showSlide(currentIdx - 1));
    if (nextBtn) nextBtn.addEventListener('click', () => showSlide(currentIdx + 1));

    lightbox.addEventListener('click', function (e) {
        if (e.target === lightbox) closeLightbox();
    });

    document.addEventListener('keydown', function (e) {
        if (!lightbox.classList.contains('open')) return;
        if (e.key === 'Escape') closeLightbox();
        else if (e.key === 'ArrowLeft') showSlide(currentIdx - 1);
        else if (e.key === 'ArrowRight') showSlide(currentIdx + 1);
    });
});

// Hero Screenshots Auto-Carousel (auto-slides, pauses on hover/touch, click opens Lightbox)
document.addEventListener('DOMContentLoaded', function () {
    const carousel = document.getElementById('pdMediaCarousel');
    if (!carousel) return;

    const slideCount = parseInt(carousel.getAttribute('data-slide-count') || '1', 10) || 1;
    const track = document.getElementById('pdCarouselTrack');
    const prevBtn = document.getElementById('pdCarouselPrev');
    const nextBtn = document.getElementById('pdCarouselNext');
    const counterEl = document.getElementById('pdCarouselCounter');
    const dots = Array.from(carousel.querySelectorAll('.pd-carousel-dot'));

    if (!track || slideCount <= 1) return;

    let idx = 0;
    let timer = null;
    let isPaused = false;
    let touchStartX = 0;

    function goTo(nextIdx) {
        idx = (nextIdx + slideCount) % slideCount;
        track.style.transform = `translateX(-${idx * 100}%)`;
        if (counterEl) counterEl.textContent = `${idx + 1} / ${slideCount}`;
        dots.forEach((d, i) => d.classList.toggle('active', i === idx));
    }

    function startAuto() {
        clearInterval(timer);
        if (isPaused) return;
        timer = setInterval(() => goTo(idx + 1), 3500);
    }

    function stopAuto() {
        clearInterval(timer);
    }

    if (prevBtn) prevBtn.addEventListener('click', (e) => { e.stopPropagation(); goTo(idx - 1); startAuto(); });
    if (nextBtn) nextBtn.addEventListener('click', (e) => { e.stopPropagation(); goTo(idx + 1); startAuto(); });

    dots.forEach((dot) => {
        dot.addEventListener('click', function () {
            const target = parseInt(this.getAttribute('data-slide-idx') || '0', 10) || 0;
            goTo(target);
            startAuto();
        });
    });

    carousel.addEventListener('mouseenter', () => { isPaused = true; stopAuto(); });
    carousel.addEventListener('mouseleave', () => { isPaused = false; startAuto(); });
    carousel.addEventListener('focusin', () => { isPaused = true; stopAuto(); });
    carousel.addEventListener('focusout', () => { isPaused = false; startAuto(); });

    carousel.addEventListener('touchstart', (e) => {
        isPaused = true;
        stopAuto();
        if (e.touches && e.touches[0]) touchStartX = e.touches[0].clientX;
    }, { passive: true });
    carousel.addEventListener('touchend', (e) => {
        if (e.changedTouches && e.changedTouches[0]) {
            const dx = e.changedTouches[0].clientX - touchStartX;
            if (Math.abs(dx) > 40) goTo(dx < 0 ? idx + 1 : idx - 1);
        }
        isPaused = false;
        startAuto();
    }, { passive: true });

    startAuto();
});

// Minimal Custom YouTube Player (Play/Pause + Progress Bar + YouTube-style Quality/Speed Settings + Fullscreen)
document.addEventListener('DOMContentLoaded', function () {
    const playerContainers = Array.from(document.querySelectorAll('.pd-yt-player[data-yt-player]'));
    if (!playerContainers.length) return;

    const QUALITY_LABELS = {
        default: 'Auto',
        highres: '4K+',
        hd2160: '2160p 4K',
        hd1440: '1440p HD',
        hd1080: '1080p HD',
        hd720: '720p HD',
        large: '480p',
        medium: '360p',
        small: '240p',
        tiny: '144p'
    };

    const controllers = [];

    function switchMediaTab(tabName, shouldScroll) {
        const showcase = document.getElementById('pd-media-showcase');
        if (!showcase) return;

        // Pause every player and close settings menus before switching
        controllers.forEach(c => {
            if (c && c.pause) c.pause();
        });
        showcase.querySelectorAll('.pd-yt-settings-menu.open').forEach(m => m.classList.remove('open'));

        const tabs = Array.from(showcase.querySelectorAll('.pd-video-tab'));
        const panels = Array.from(showcase.querySelectorAll('.pd-media-panel'));

        tabs.forEach(btn => {
            const isActive = btn.getAttribute('data-media-tab') === tabName;
            btn.classList.toggle('active', isActive);
            btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
        });
        panels.forEach(panel => {
            const isActive = panel.getAttribute('data-media-panel') === tabName;
            panel.classList.toggle('active', isActive);
        });

        if (shouldScroll) {
            showcase.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }

    document.querySelectorAll('.pd-video-tab[data-media-tab]').forEach(btn => {
        btn.addEventListener('click', function () {
            switchMediaTab(this.getAttribute('data-media-tab'), false);
        });
    });

    document.querySelectorAll('[data-open-media-tab]').forEach(link => {
        link.addEventListener('click', function (e) {
            const target = this.getAttribute('data-open-media-tab');
            const showcase = document.getElementById('pd-media-showcase');
            if (target && showcase) {
                e.preventDefault();
                switchMediaTab(target, true);
            }
        });
    });

    function createMinimalController(root) {
        const videoId = root.getAttribute('data-video-id');
        const targetEl = root.querySelector('.pd-yt-target');
        const shield = root.querySelector('.pd-yt-shield');
        const centerBtn = root.querySelector('.pd-yt-center-badge');
        const playBtn = root.querySelector('.pd-yt-play-btn');
        const progressEl = root.querySelector('.pd-yt-progress');
        const fillEl = root.querySelector('.pd-yt-progress-fill');
        const thumbEl = root.querySelector('.pd-yt-progress-thumb');
        const settingsBtn = root.querySelector('.pd-yt-settings-btn');
        const settingsMenu = root.querySelector('.pd-yt-settings-menu');
        const fsBtn = root.querySelector('.pd-yt-fs-btn');
        const muteBtn = root.querySelector('.pd-yt-mute-opt');
        const captionsBtn = root.querySelector('.pd-yt-captions-opt');
        const captionsLabelEl = root.querySelector('.pd-yt-captions-label');
        const qualityListEl = root.querySelector('.pd-yt-quality-list');
        const qualityLabelEl = root.querySelector('.pd-yt-quality-label');
        const speedLabelEl = root.querySelector('.pd-yt-speed-label');
        const speedBtns = Array.from(root.querySelectorAll('.pd-yt-speed-opt'));
        const menuViews = Array.from(root.querySelectorAll('.pd-yt-menu-view'));

        if (!videoId || !targetEl || typeof YT === 'undefined' || !YT.Player) return;

        const isLandscapeVideo = root.classList.contains('pd-yt-landscape');
        const isMobileDevice = () =>
            window.matchMedia('(max-width: 900px)').matches || window.matchMedia('(pointer: coarse)').matches;

        let ytPlayer = null;
        let isPlaying = false;
        let progressTimer = null;
        let idleHideTimer = null;
        let isPointerInside = false;
        let isSeeking = false;
        let selectedQuality = 'hd1080';
        let selectedRate = 1;
        let captionsEnabled = false;

        function applyInstantQuality(targetQuality) {
            selectedQuality = targetQuality || 'default';
            if (!ytPlayer) return;

            const currentTime = (typeof ytPlayer.getCurrentTime === 'function' ? ytPlayer.getCurrentTime() : 0) || 0;
            const playerState = typeof ytPlayer.getPlayerState === 'function' ? ytPlayer.getPlayerState() : -1;
            const wasPlaying = isPlaying || playerState === YT.PlayerState.PLAYING || playerState === YT.PlayerState.BUFFERING;

            try {
                if (typeof ytPlayer.setPlaybackQualityRange === 'function') {
                    if (selectedQuality === 'default') {
                        ytPlayer.setPlaybackQualityRange('tiny', 'highres');
                    } else {
                        ytPlayer.setPlaybackQualityRange(selectedQuality, selectedQuality);
                    }
                }
            } catch (_) {}

            try {
                if (typeof ytPlayer.setPlaybackQuality === 'function') {
                    ytPlayer.setPlaybackQuality(selectedQuality);
                }
            } catch (_) {}

            const loadCfg = {
                videoId: videoId,
                startSeconds: currentTime,
                suggestedQuality: selectedQuality === 'default' ? 'auto' : selectedQuality
            };

            try {
                if (wasPlaying && typeof ytPlayer.loadVideoById === 'function') {
                    ytPlayer.loadVideoById(loadCfg);
                } else if (!wasPlaying && currentTime > 0 && typeof ytPlayer.cueVideoById === 'function') {
                    ytPlayer.cueVideoById(loadCfg);
                }
            } catch (_) {}
        }

        function isSettingsOpen() {
            return Boolean(settingsMenu && settingsMenu.classList.contains('open'));
        }

        function setControlsHidden(hidden) {
            root.classList.toggle('is-controls-hidden', Boolean(hidden));
        }

        function clearIdleHide() {
            if (idleHideTimer) {
                clearTimeout(idleHideTimer);
                idleHideTimer = null;
            }
        }

        function scheduleIdleHide(delayMs) {
            clearIdleHide();
            if (!isPlaying || isSettingsOpen() || isSeeking) return;
            idleHideTimer = setTimeout(() => {
                if (isPlaying && !isSettingsOpen() && !isSeeking) {
                    setControlsHidden(true);
                }
            }, delayMs || 1800);
        }

        function lockOrientation(mode) {
            try {
                if (screen.orientation && typeof screen.orientation.lock === 'function') {
                    Promise.resolve(screen.orientation.lock(mode)).catch(() => {});
                }
            } catch (_) { /* unsupported on some browsers */ }
        }

        function unlockOrientation() {
            try {
                if (screen.orientation && typeof screen.orientation.unlock === 'function') {
                    screen.orientation.unlock();
                }
            } catch (_) {}
        }

        let desiredOrientation = null;
        let wasActiveFs = false;

        function isAnyFullscreen() {
            return (
                document.fullscreenElement === root ||
                document.webkitFullscreenElement === root ||
                root.classList.contains('is-pseudo-fullscreen')
            );
        }

        function syncFsIcon() {
            const activeFs = isAnyFullscreen();
            root.classList.toggle('is-fullscreen', activeFs);
            if (fsBtn) {
                fsBtn.innerHTML = activeFs ? '<i class="fas fa-compress"></i>' : '<i class="fas fa-expand"></i>';
            }
            if (activeFs && !wasActiveFs && desiredOrientation && isMobileDevice()) {
                lockOrientation(desiredOrientation);
            } else if (!activeFs && wasActiveFs) {
                desiredOrientation = null;
                if (!document.fullscreenElement && !document.webkitFullscreenElement) {
                    unlockOrientation();
                }
            }
            wasActiveFs = activeFs;
        }

        function enterFullscreenMode(preferredOrientation) {
            desiredOrientation = preferredOrientation || null;
            if (!isAnyFullscreen()) {
                const req = root.requestFullscreen || root.webkitRequestFullscreen;
                if (typeof req === 'function') {
                    try {
                        const maybePromise = req.call(root);
                        if (maybePromise && typeof maybePromise.then === 'function') {
                            maybePromise
                                .then(() => {
                                    if (desiredOrientation && isMobileDevice()) {
                                        lockOrientation(desiredOrientation);
                                    }
                                })
                                .catch(() => {
                                    root.classList.add('is-pseudo-fullscreen');
                                    syncFsIcon();
                                    if (desiredOrientation && isMobileDevice()) {
                                        lockOrientation(desiredOrientation);
                                    }
                                });
                        } else if (desiredOrientation && isMobileDevice()) {
                            lockOrientation(desiredOrientation);
                        }
                    } catch (_) {
                        root.classList.add('is-pseudo-fullscreen');
                        syncFsIcon();
                        if (desiredOrientation && isMobileDevice()) {
                            lockOrientation(desiredOrientation);
                        }
                    }
                } else {
                    root.classList.add('is-pseudo-fullscreen');
                    syncFsIcon();
                    if (desiredOrientation && isMobileDevice()) {
                        lockOrientation(desiredOrientation);
                    }
                }
            } else if (desiredOrientation && isMobileDevice()) {
                lockOrientation(desiredOrientation);
            }
        }

        function exitFullscreenMode() {
            desiredOrientation = null;
            root.classList.remove('is-pseudo-fullscreen');
            if (document.fullscreenElement === root && document.exitFullscreen) {
                document.exitFullscreen().catch(() => {});
            } else if (document.webkitFullscreenElement === root && document.webkitExitFullscreen) {
                document.webkitExitFullscreen();
            }
            unlockOrientation();
            syncFsIcon();
        }

        function applyCaptionState() {
            if (captionsLabelEl) captionsLabelEl.textContent = captionsEnabled ? 'On' : 'Off';
            if (captionsBtn) captionsBtn.setAttribute('aria-pressed', captionsEnabled ? 'true' : 'false');
            if (!ytPlayer) return;
            try {
                if (captionsEnabled) {
                    if (typeof ytPlayer.loadModule === 'function') ytPlayer.loadModule('captions');
                    if (typeof ytPlayer.setOption === 'function') {
                        const tracks = ytPlayer.getOption('captions', 'tracklist');
                        if (Array.isArray(tracks) && tracks.length) {
                            ytPlayer.setOption('captions', 'track', tracks[0]);
                        }
                    }
                } else {
                    if (typeof ytPlayer.unloadModule === 'function') {
                        ytPlayer.unloadModule('captions');
                        ytPlayer.unloadModule('cc');
                    }
                }
            } catch (_) { /* ignore cross-origin module timing */ }
        }

        function switchView(viewName) {
            menuViews.forEach(v => v.classList.toggle('active', v.getAttribute('data-view') === viewName));
        }

        function setPlayingUI(playing) {
            isPlaying = playing;
            root.classList.toggle('is-playing', playing);
            const iconHtml = playing ? '<i class="fas fa-pause"></i>' : '<i class="fas fa-play"></i>';
            if (playBtn) playBtn.innerHTML = iconHtml;
            if (centerBtn) centerBtn.innerHTML = iconHtml;
            if (playing) {
                if (!isPointerInside && !isSettingsOpen() && !isSeeking) {
                    clearIdleHide();
                    setControlsHidden(true);
                } else {
                    scheduleIdleHide(1800);
                }
            } else {
                clearIdleHide();
                setControlsHidden(false);
            }
        }

        function updateProgressUI(pct) {
            const clamped = Math.max(0, Math.min(100, pct));
            if (fillEl) fillEl.style.width = `${clamped}%`;
            if (thumbEl) thumbEl.style.left = `${clamped}%`;
            if (progressEl) progressEl.setAttribute('aria-valuenow', String(Math.round(clamped)));
        }

        function updateQualityLabel(actualLevel) {
            if (!qualityLabelEl) return;
            if (selectedQuality === 'default') {
                const actualText = actualLevel && QUALITY_LABELS[actualLevel] ? ` (${QUALITY_LABELS[actualLevel]})` : '';
                qualityLabelEl.textContent = `Auto${actualText}`;
            } else {
                qualityLabelEl.textContent = QUALITY_LABELS[selectedQuality] || selectedQuality;
            }
        }

        function syncQualityOptionsFromPlayer() {
            if (!qualityListEl || !ytPlayer || typeof ytPlayer.getAvailableQualityLevels !== 'function') return;
            const levels = ytPlayer.getAvailableQualityLevels();
            if (!Array.isArray(levels) || !levels.length) return;
            const allowed = levels.filter(lvl => lvl !== 'auto');
            if (!allowed.length) return;

            qualityListEl.innerHTML =
                `<button type="button" class="pd-yt-option ${selectedQuality === 'default' ? 'active' : ''}" data-quality="default"><span>Auto</span><i class="fas fa-check"></i></button>` +
                allowed.map(lvl => {
                    const label = QUALITY_LABELS[lvl] || lvl;
                    const activeCls = selectedQuality === lvl ? 'active' : '';
                    return `<button type="button" class="pd-yt-option ${activeCls}" data-quality="${lvl}"><span>${label}</span><i class="fas fa-check"></i></button>`;
                }).join('');
        }

        function startProgressLoop() {
            clearInterval(progressTimer);
            progressTimer = setInterval(function () {
                if (!ytPlayer || isSeeking || typeof ytPlayer.getDuration !== 'function') return;
                const dur = ytPlayer.getDuration() || 0;
                const cur = ytPlayer.getCurrentTime() || 0;
                if (dur > 0) updateProgressUI((cur / dur) * 100);
            }, 200);
        }

        ytPlayer = new YT.Player(targetEl.id, {
            videoId: videoId,
            playerVars: {
                controls: 0,
                cc_load_policy: 0,
                rel: 0,
                modestbranding: 1,
                iv_load_policy: 3,
                fs: 0,
                disablekb: 1,
                playsinline: 1,
                origin: window.location.origin
            },
            events: {
                onReady: function () {
                    applyCaptionState();
                    try {
                        if (typeof ytPlayer.setPlaybackQualityRange === 'function') {
                            ytPlayer.setPlaybackQualityRange('hd1080', 'highres');
                        }
                        if (typeof ytPlayer.setPlaybackQuality === 'function') {
                            ytPlayer.setPlaybackQuality('hd1080');
                        }
                        if (typeof ytPlayer.cueVideoById === 'function') {
                            ytPlayer.cueVideoById({ videoId: videoId, startSeconds: 0, suggestedQuality: 'hd1080' });
                        }
                    } catch (_) {}
                    updateQualityLabel('hd1080');
                },
                onApiChange: function () {
                    if (!captionsEnabled) applyCaptionState();
                },
                onStateChange: function (event) {
                    if (event.data === YT.PlayerState.PLAYING) {
                        controllers.forEach(c => {
                            if (c !== ctrl && c.pause) c.pause();
                        });
                        setPlayingUI(true);
                        startProgressLoop();
                        syncQualityOptionsFromPlayer();
                        if (!captionsEnabled) applyCaptionState();
                        if (selectedRate !== 1 && typeof ytPlayer.setPlaybackRate === 'function') {
                            ytPlayer.setPlaybackRate(selectedRate);
                        }
                        if (selectedQuality !== 'default' && typeof ytPlayer.setPlaybackQuality === 'function') {
                            ytPlayer.setPlaybackQuality(selectedQuality);
                        }
                        if (typeof ytPlayer.getPlaybackQuality === 'function') {
                            updateQualityLabel(ytPlayer.getPlaybackQuality());
                        }
                    } else if (event.data === YT.PlayerState.PAUSED) {
                        setPlayingUI(false);
                        clearInterval(progressTimer);
                    } else if (event.data === YT.PlayerState.ENDED) {
                        setPlayingUI(false);
                        updateProgressUI(100);
                        clearInterval(progressTimer);
                    }
                },
                onPlaybackQualityChange: function (event) {
                    updateQualityLabel(event && event.data);
                }
            }
        });

        function togglePlayPause() {
            if (!ytPlayer || typeof ytPlayer.playVideo !== 'function') return;
            if (isPlaying) ytPlayer.pauseVideo();
            else ytPlayer.playVideo();
        }

        root.addEventListener('mouseenter', function () {
            isPointerInside = true;
            clearIdleHide();
            setControlsHidden(false);
            if (isPlaying) scheduleIdleHide(1800);
        });

        root.addEventListener('mousemove', function () {
            isPointerInside = true;
            setControlsHidden(false);
            if (isPlaying) scheduleIdleHide(1800);
        });

        root.addEventListener('mouseleave', function () {
            isPointerInside = false;
            clearIdleHide();
            if (isPlaying && !isSettingsOpen() && !isSeeking) {
                setControlsHidden(true);
            }
        });

        root.addEventListener('touchstart', function () {
            setControlsHidden(false);
            if (isPlaying) scheduleIdleHide(2200);
        }, { passive: true });

        function seekAtClientX(clientX) {
            if (!progressEl || !ytPlayer || typeof ytPlayer.getDuration !== 'function') return;
            const rect = progressEl.getBoundingClientRect();
            const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / (rect.width || 1)));
            updateProgressUI(ratio * 100);
            const dur = ytPlayer.getDuration() || 0;
            if (dur > 0) ytPlayer.seekTo(dur * ratio, true);
        }

        if (shield) {
            shield.addEventListener('click', function () {
                setControlsHidden(false);
                if (isPlaying) scheduleIdleHide(2000);
            });
        }
        if (centerBtn) {
            centerBtn.addEventListener('click', function (e) {
                e.stopPropagation();
                togglePlayPause();
            });
        }
        if (playBtn) playBtn.addEventListener('click', togglePlayPause);

        if (progressEl) {
            progressEl.addEventListener('pointerdown', function (e) {
                isSeeking = true;
                seekAtClientX(e.clientX);
                function onMove(ev) { seekAtClientX(ev.clientX); }
                function onUp() {
                    isSeeking = false;
                    window.removeEventListener('pointermove', onMove);
                    window.removeEventListener('pointerup', onUp);
                    if (isPlaying && !isPointerInside && !isSettingsOpen()) {
                        setControlsHidden(true);
                    }
                }
                window.addEventListener('pointermove', onMove);
                window.addEventListener('pointerup', onUp);
            });
        }

        if (settingsBtn && settingsMenu) {
            settingsBtn.addEventListener('click', function (e) {
                e.stopPropagation();
                const open = !settingsMenu.classList.contains('open');
                document.querySelectorAll('.pd-yt-settings-menu.open').forEach(m => m.classList.remove('open'));
                if (open) {
                    switchView('main');
                    syncQualityOptionsFromPlayer();
                }
                settingsMenu.classList.toggle('open', open);
                settingsBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
                if (open) {
                    clearIdleHide();
                    setControlsHidden(false);
                } else if (isPlaying) {
                    if (!isPointerInside) setControlsHidden(true);
                    else scheduleIdleHide(1800);
                }
            });

            settingsMenu.addEventListener('click', function (e) {
                const navBtn = e.target.closest('[data-goto]');
                if (navBtn) {
                    switchView(navBtn.getAttribute('data-goto'));
                    return;
                }
                const qBtn = e.target.closest('[data-quality]');
                if (qBtn) {
                    const nextQuality = qBtn.getAttribute('data-quality') || 'default';
                    applyInstantQuality(nextQuality);
                    if (qualityListEl) {
                        qualityListEl.querySelectorAll('[data-quality]').forEach(b => {
                            b.classList.toggle('active', b === qBtn);
                        });
                    }
                    updateQualityLabel(
                        nextQuality === 'default' && ytPlayer && typeof ytPlayer.getPlaybackQuality === 'function'
                            ? ytPlayer.getPlaybackQuality()
                            : nextQuality
                    );
                    switchView('main');
                }
            });

            document.addEventListener('click', function (e) {
                if (!root.contains(e.target)) {
                    settingsMenu.classList.remove('open');
                    settingsBtn.setAttribute('aria-expanded', 'false');
                    if (isPlaying && !isPointerInside && !isSeeking) {
                        setControlsHidden(true);
                    }
                }
            });
        }

        speedBtns.forEach(btn => {
            btn.addEventListener('click', function () {
                const rate = parseFloat(this.getAttribute('data-rate') || '1') || 1;
                selectedRate = rate;
                if (ytPlayer && typeof ytPlayer.setPlaybackRate === 'function') {
                    ytPlayer.setPlaybackRate(rate);
                }
                speedBtns.forEach(b => b.classList.toggle('active', b === this));
                if (speedLabelEl) speedLabelEl.textContent = rate === 1 ? 'Normal' : `${rate}x`;
                switchView('main');
            });
        });

        if (muteBtn) {
            muteBtn.addEventListener('click', function () {
                if (!ytPlayer || typeof ytPlayer.isMuted !== 'function') return;
                if (ytPlayer.isMuted()) {
                    ytPlayer.unMute();
                    this.innerHTML = '<i class="fas fa-volume-high"></i> <span>Mute Audio</span>';
                } else {
                    ytPlayer.mute();
                    this.innerHTML = '<i class="fas fa-volume-xmark"></i> <span>Unmute Audio</span>';
                }
            });
        }

        if (captionsBtn) {
            captionsBtn.addEventListener('click', function () {
                captionsEnabled = !captionsEnabled;
                applyCaptionState();
            });
        }

        if (fsBtn) {
            fsBtn.addEventListener('click', function () {
                if (isAnyFullscreen()) {
                    exitFullscreenMode();
                } else {
                    enterFullscreenMode(isLandscapeVideo ? 'landscape' : 'portrait');
                }
            });

            document.addEventListener('fullscreenchange', syncFsIcon);
            document.addEventListener('webkitfullscreenchange', syncFsIcon);
        }

        const ctrl = {
            pause: function () {
                if (ytPlayer && typeof ytPlayer.pauseVideo === 'function' && isPlaying) {
                    ytPlayer.pauseVideo();
                }
            }
        };
        controllers.push(ctrl);
    }

    function initAll() {
        playerContainers.forEach(createMinimalController);
    }

    if (typeof YT !== 'undefined' && YT.Player) {
        initAll();
    } else {
        const prevReady = window.onYouTubeIframeAPIReady;
        window.onYouTubeIframeAPIReady = function () {
            if (typeof prevReady === 'function') prevReady();
            initAll();
        };
        if (!document.querySelector('script[src*="youtube.com/iframe_api"]')) {
            const tag = document.createElement('script');
            tag.src = 'https://www.youtube.com/iframe_api';
            document.head.appendChild(tag);
        }
    }
});
