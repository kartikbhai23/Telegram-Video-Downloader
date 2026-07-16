/**
 * Telegram Lecture Viewer — Frontend Application Logic
 * Handles channel sync, lecture display, search/filter, and video playback.
 */

// ============================================================
// State
// ============================================================
let allLectures = [];
let filteredLectures = [];
let currentFilter = 'all';
let syncPollInterval = null;
let currentLecture = null;

// ============================================================
// API Client
// ============================================================
const api = {
    async syncChannel(channelLink, limit = null) {
        const res = await fetch('/api/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ channel_link: channelLink, limit }),
        });
        if (!res.ok) {
            let detail = 'Sync failed';
            try { const err = await res.json(); detail = err.detail || detail; } catch {}
            throw new Error(detail);
        }
        return res.json();
    },

    async getStatus() {
        const res = await fetch('/api/status');
        if (!res.ok) {
            let detail = 'Failed to get status';
            try { const err = await res.json(); detail = err.detail || detail; } catch {}
            throw new Error(detail);
        }
        return res.json();
    },

    async getLectures(channel = null) {
        let url = '/api/lectures';
        if (channel) url += `?channel=${encodeURIComponent(channel)}`;
        const res = await fetch(url);
        if (!res.ok) {
            let detail = 'Failed to load lectures';
            try { const err = await res.json(); detail = err.detail || detail; } catch {}
            throw new Error(detail);
        }
        return res.json();
    },
};

// ============================================================
// Sync Functionality
// ============================================================
async function startSync() {
    const input = document.getElementById('channelInput');
    const btn = document.getElementById('syncBtn');
    const link = input.value.trim();

    if (!link) {
        showToast('Please paste a Telegram channel link', 'error');
        input.focus();
        return;
    }

    // Disable button and show spinner
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> <span>Syncing...</span>';

    // Show progress section
    const progressSection = document.getElementById('progressSection');
    progressSection.classList.add('visible');

    try {
        await api.syncChannel(link);
        showToast('Sync started! Downloading content...', 'info');

        // Save to localStorage
        localStorage.setItem('lastChannel', link);

        // Start polling for progress
        startProgressPolling();
    } catch (err) {
        showToast(err.message, 'error');
        resetSyncButton();
        progressSection.classList.remove('visible');
    }
}

function startProgressPolling() {
    if (syncPollInterval) clearInterval(syncPollInterval);

    syncPollInterval = setInterval(async () => {
        try {
            const status = await api.getStatus();
            updateProgress(status);

            if (!status.is_syncing) {
                clearInterval(syncPollInterval);
                syncPollInterval = null;

                if (status.error) {
                    showToast(`Sync error: ${status.error}`, 'error');
                    resetSyncButton();
                } else {
                    showToast('Sync complete! 🎉', 'success');
                    resetSyncButton();
                    // Load lectures
                    await loadLectures();
                }
            }
        } catch (err) {
            console.error('Progress poll error:', err);
        }
    }, 1000);
}

function updateProgress(status) {
    const bar = document.getElementById('progressBar');
    const text = document.getElementById('progressText');
    const percent = document.getElementById('progressPercent');

    bar.style.width = `${status.percentage}%`;
    percent.textContent = `${status.percentage}%`;

    if (status.current_file) {
        text.textContent = status.current_file;
    } else {
        text.textContent = `Processed ${status.processed_messages}/${status.total_messages} messages`;
    }
}

function resetSyncButton() {
    const btn = document.getElementById('syncBtn');
    btn.disabled = false;
    btn.innerHTML = '<span class="btn-icon">⚡</span> <span>Sync Channel</span>';
}

// ============================================================
// Lecture Loading & Display
// ============================================================
async function loadLectures() {
    try {
        const data = await api.getLectures();
        allLectures = data.lectures || [];

        // Update stats
        updateStats();

        // Show toolbar if we have lectures
        if (allLectures.length > 0) {
            document.getElementById('statsBar').style.display = '';
            document.getElementById('toolbar').style.display = '';
            document.getElementById('emptyState').style.display = 'none';
        } else {
            document.getElementById('statsBar').style.display = 'none';
            document.getElementById('toolbar').style.display = 'none';
            document.getElementById('emptyState').style.display = '';
        }

        // Apply current filter
        filterLectures();
    } catch (err) {
        console.error('Failed to load lectures:', err);
        showToast('Failed to load lectures', 'error');
    }
}

function updateStats() {
    const videos = allLectures.filter(l => l.video_path).length;
    const docs = allLectures.filter(l => l.pdf_path || l.doc_paths?.length > 0).length;

    document.getElementById('statVideos').textContent = videos;
    document.getElementById('statDocs').textContent = docs;
    document.getElementById('statTotal').textContent = allLectures.length;
    document.getElementById('countAll').textContent = allLectures.length;
    document.getElementById('countVideos').textContent = videos;
    document.getElementById('countPdfs').textContent = docs;
}

function setFilter(filter) {
    currentFilter = filter;

    // Update active states
    document.querySelectorAll('.filter-btn').forEach(btn => btn.classList.remove('active'));
    document.getElementById(`filter${capitalize(filter)}`).classList.add('active');

    filterLectures();
}

function filterLectures() {
    const query = document.getElementById('searchInput').value.toLowerCase().trim();

    filteredLectures = allLectures.filter(lecture => {
        // Filter by type
        if (currentFilter === 'video' && !lecture.video_path) return false;
        if (currentFilter === 'pdf' && !lecture.pdf_path && (!lecture.doc_paths || lecture.doc_paths.length === 0)) return false;

        // Filter by search query
        if (query) {
            const title = (lecture.title || '').toLowerCase();
            const desc = (lecture.description || '').toLowerCase();
            return title.includes(query) || desc.includes(query);
        }

        return true;
    });

    renderLectures();
}

function renderLectures() {
    const grid = document.getElementById('lectureGrid');
    const empty = document.getElementById('emptyState');

    if (filteredLectures.length === 0 && allLectures.length > 0) {
        grid.innerHTML = '';
        empty.style.display = '';
        empty.querySelector('h3').textContent = 'No matching lectures';
        empty.querySelector('p').textContent = 'Try adjusting your search or filter.';
        return;
    }

    if (filteredLectures.length === 0) {
        grid.innerHTML = '';
        empty.style.display = '';
        return;
    }

    empty.style.display = 'none';

    grid.innerHTML = filteredLectures.map((lecture, index) => {
        const hasVideo = !!lecture.video_path;
        const hasPdf = !!lecture.pdf_path;
        const hasDocs = lecture.doc_paths && lecture.doc_paths.length > 0;
        const date = lecture.date ? formatDate(lecture.date) : '';
        const thumbUrl = lecture.thumbnail_url || '';

        let thumbnailHTML;
        if (hasVideo) {
            if (thumbUrl) {
                thumbnailHTML = `
                    <div class="card-thumbnail">
                        <img src="${thumbUrl}" alt="${escapeHtml(lecture.title)}" loading="lazy" 
                             onerror="this.parentElement.innerHTML='<div class=\\'card-no-video\\'><span class=\\'doc-icon\\'>🎬</span><span>Video Lecture</span></div>'">
                        <div class="play-overlay">
                            <div class="play-btn-icon">▶</div>
                        </div>
                    </div>`;
            } else {
                thumbnailHTML = `
                    <div class="card-thumbnail">
                        <div class="card-no-video" style="background: linear-gradient(135deg, rgba(124, 58, 237, 0.15) 0%, rgba(59, 130, 246, 0.15) 100%);">
                            <span class="doc-icon">🎬</span>
                            <span>Video Lecture</span>
                        </div>
                        <div class="play-overlay">
                            <div class="play-btn-icon">▶</div>
                        </div>
                    </div>`;
            }
        } else {
            thumbnailHTML = `
                <div class="card-thumbnail">
                    <div class="card-no-video">
                        <span class="doc-icon">${hasPdf || hasDocs ? '📄' : '📝'}</span>
                        <span>${hasPdf || hasDocs ? 'Document' : 'Text Note'}</span>
                    </div>
                </div>`;
        }

        let badges = '';
        if (hasVideo) badges += '<span class="badge badge-video">🎬 Video</span>';
        if (hasPdf) badges += '<span class="badge badge-pdf">📄 PDF</span>';
        if (hasDocs && !hasPdf) badges += '<span class="badge badge-doc">📎 Doc</span>';

        return `
            <div class="lecture-card" onclick="openLecture(${index})" style="animation-delay: ${index * 0.05}s">
                ${thumbnailHTML}
                <div class="card-body">
                    <div class="card-date">${date}</div>
                    <div class="card-title">${escapeHtml(lecture.title)}</div>
                    <div class="card-description">${escapeHtml(lecture.description || '')}</div>
                    <div class="card-badges">${badges}</div>
                </div>
            </div>
        `;
    }).join('');
}

// ============================================================
// Lecture Detail Modal
// ============================================================
function openLecture(index) {
    const lecture = filteredLectures[index];
    if (!lecture) return;

    currentLecture = lecture;
    const modal = document.getElementById('modal');

    // Set title
    document.getElementById('modalTitle').textContent = lecture.title || 'Untitled Lecture';

    // Video player
    const videoContainer = document.getElementById('videoContainer');
    const videoPlayer = document.getElementById('videoPlayer');

    if (lecture.video_url) {
        videoContainer.style.display = '';
        videoPlayer.src = lecture.video_url;
        videoPlayer.load();
    } else {
        videoContainer.style.display = 'none';
        videoPlayer.src = '';
    }

    // Meta info
    const metaEl = document.getElementById('lectureMeta');
    let metaHTML = '';
    if (lecture.date) {
        metaHTML += `<span class="meta-item"><span class="meta-icon">📅</span> ${formatDate(lecture.date)}</span>`;
    }
    if (lecture.views) {
        metaHTML += `<span class="meta-item"><span class="meta-icon">👁️</span> ${lecture.views.toLocaleString()} views</span>`;
    }
    if (lecture.video_path) {
        metaHTML += `<span class="meta-item"><span class="meta-icon">🎬</span> Video</span>`;
    }
    metaEl.innerHTML = metaHTML;

    // Description
    document.getElementById('lectureDescription').textContent = lecture.description || 'No description available.';

    // Attachments
    const attachmentsEl = document.getElementById('attachments');
    let attachmentsHTML = '';

    const allDocs = [];
    if (lecture.pdf_url) {
        allDocs.push({ name: lecture.pdf_path?.split('/').pop() || 'Document.pdf', url: lecture.pdf_url, icon: '📄' });
    }
    if (lecture.doc_paths) {
        lecture.doc_paths.forEach(doc => {
            // Avoid duplicating the PDF
            if (doc.url !== lecture.pdf_url) {
                allDocs.push({ name: doc.name, url: doc.url, icon: '📎' });
            }
        });
    }

    if (allDocs.length > 0) {
        attachmentsHTML += '<div class="attachments-title">📎 Attachments</div>';
        allDocs.forEach(doc => {
            attachmentsHTML += `
                <a href="${doc.url}" target="_blank" class="attachment-link" download>
                    <span class="attachment-icon">${doc.icon}</span>
                    <span class="attachment-name">${escapeHtml(doc.name)}</span>
                    <span class="attachment-action">Download ↓</span>
                </a>`;
        });
    }
    attachmentsEl.innerHTML = attachmentsHTML;

    // Open modal
    modal.classList.add('open');
    document.body.style.overflow = 'hidden';
}

function closeModal() {
    const modal = document.getElementById('modal');
    const videoPlayer = document.getElementById('videoPlayer');

    modal.classList.remove('open');
    document.body.style.overflow = '';

    // Stop video playback
    videoPlayer.pause();
    videoPlayer.src = '';
    currentLecture = null;
}

function closeModalOnOverlay(event) {
    if (event.target === event.currentTarget) {
        closeModal();
    }
}

// Keyboard navigation
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closeModal();
    }
});

// ============================================================
// Toast Notifications
// ============================================================
function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');

    const icons = {
        success: '✅',
        error: '❌',
        info: 'ℹ️',
    };

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `
        <span class="toast-icon">${icons[type] || icons.info}</span>
        <span>${escapeHtml(message)}</span>
    `;

    container.appendChild(toast);

    // Auto-remove after 5 seconds
    setTimeout(() => {
        toast.style.transition = 'all 0.3s ease';
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100%)';
        setTimeout(() => toast.remove(), 300);
    }, 5000);
}

// ============================================================
// Utility Functions
// ============================================================
function capitalize(str) {
    return str.charAt(0).toUpperCase() + str.slice(1);
}

function formatDate(isoString) {
    try {
        const date = new Date(isoString);
        return date.toLocaleDateString('en-US', {
            year: 'numeric',
            month: 'short',
            day: 'numeric',
        });
    } catch {
        return isoString;
    }
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// ============================================================
// Initialization
// ============================================================
document.addEventListener('DOMContentLoaded', async () => {
    // Restore last channel from localStorage
    const lastChannel = localStorage.getItem('lastChannel');
    const input = document.getElementById('channelInput');
    if (lastChannel && !input.value) {
        input.value = lastChannel;
    }

    // Set default filter
    setFilter('all');

    // Try loading existing lectures
    await loadLectures();
});
