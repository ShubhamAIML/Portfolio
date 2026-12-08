// Dynamic project card renderer for ShubCodeX Portfolio CMS.
// Project records are fetched dynamically from GET /api/projects (never hardcoded here).

function escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

const EMPTY_PROJECT_SVG = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='600' height='380' viewBox='0 0 600 380'%3E%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='0' x2='1' y2='1'%3E%3Cstop offset='0%25' stop-color='%23161c2e'/%3E%3Cstop offset='100%25' stop-color='%23263154'/%3E%3C/linearGradient%3E%3C/defs%3E%3Crect width='600' height='380' fill='url(%23g)'/%3E%3Crect x='236' y='130' width='128' height='96' rx='12' fill='none' stroke='%236d8dff' stroke-width='4' opacity='0.6'/%3E%3Ccircle cx='274' cy='164' r='11' fill='%236d8dff' opacity='0.7'/%3E%3Cpath d='M248 214l36-34 26 24 22-22 24 32z' fill='%236d8dff' opacity='0.55'/%3E%3C/svg%3E";

function normalizeClientImagePath(url) {
    const cleaned = String(url || '').trim();
    if (!cleaned) return EMPTY_PROJECT_SVG;
    if (cleaned.startsWith('../static/')) return '/' + cleaned.slice(3);
    if (cleaned.startsWith('static/')) return '/' + cleaned;
    if (cleaned.includes('drive.google.com') || cleaned.includes('docs.google.com')) {
        const pathMatch = cleaned.match(/\/file\/d\/([a-zA-Z0-9_-]{10,})/);
        const qsMatch = cleaned.match(/[?&]id=([a-zA-Z0-9_-]{10,})/);
        const fileId = (pathMatch && pathMatch[1]) || (qsMatch && qsMatch[1]);
        if (fileId) return `https://drive.google.com/thumbnail?id=${fileId}&sz=w1200`;
    }
    return cleaned;
}

function createProjectCard(project) {
    const categoriesList = Array.isArray(project.categories) && project.categories.length
        ? project.categories
        : [project.category || 'machine-learning'];
    const categoriesAttr = escapeHtml(categoriesList.join(' '));

    const tagsSource = Array.isArray(project.tags) && project.tags.length
        ? project.tags
        : (Array.isArray(project.technologies)
            ? project.technologies.map(t => ({ icon: 'fas fa-code', name: t }))
            : []);

    const tagsHTML = tagsSource.map(tag =>
        `<span class="project-tag"><i class="${escapeHtml(tag.icon || 'fas fa-code')}"></i> ${escapeHtml(tag.name)}</span>`
    ).join('');

    const liveUrl = project.live_url || project.liveUrl || '';
    const githubUrl = project.github_url || project.githubUrl || '';
    const videoUrl = project.video_url || project.videoUrl || '';
    const shortsUrl = project.shorts_url || project.shortsUrl || '';
    const slugOrId = project.slug || project.id || '';
    const detailUrl = slugOrId ? `/projects/${encodeURIComponent(slugOrId)}` : '/projects';
    const imageUrl = normalizeClientImagePath(project.thumbnail_url || project.image);
    const title = escapeHtml(project.title);
    const imageAlt = escapeHtml(project.image_alt || project.title);
    const description = escapeHtml(project.short_description || project.description);

    const videoChipHTML = (videoUrl || shortsUrl)
        ? `<span class="project-video-chip"><i class="fas fa-circle-play"></i> ${shortsUrl && !videoUrl ? 'Shorts' : 'Video Demo'}</span>`
        : '';

    const liveButtonHTML = liveUrl
        ? `<a href="${escapeHtml(liveUrl)}" target="_blank" rel="noopener noreferrer" class="live-link"><span class="live-dot"></span> Live</a>`
        : '';

    const githubButtonHTML = githubUrl
        ? `<a href="${escapeHtml(githubUrl)}" target="_blank" rel="noopener noreferrer" class="github-link"><i class="fab fa-github"></i> GitHub</a>`
        : '';

    const detailsButtonHTML = `<a href="${escapeHtml(detailUrl)}" class="details-link">Details <i class="fas fa-arrow-right"></i></a>`;

    return `
    <div class="project-card" data-category="${categoriesAttr}" data-detail-url="${escapeHtml(detailUrl)}" data-aos="fade-up" data-aos-duration="1000">
        <a href="${escapeHtml(detailUrl)}" class="project-image" aria-label="View ${title} details">
            <img src="${escapeHtml(imageUrl)}" alt="${imageAlt}" class="project-img" loading="lazy">
            ${videoChipHTML}
        </a>
        <div class="project-info">
            <h3><a href="${escapeHtml(detailUrl)}" class="project-title-link">${title}</a></h3>
            <p>${description}</p>
            <div class="project-tags">
                ${tagsHTML}
            </div>
            <div class="project-links">
                ${liveButtonHTML}
                ${githubButtonHTML}
                ${detailsButtonHTML}
            </div>
        </div>
    </div>
    `;
}
