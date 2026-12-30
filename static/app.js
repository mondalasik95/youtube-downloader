/**
 * YouTube Downloader — Frontend Application Logic
 */

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

let allFormats = [];
let selectedFormatId = null;
let currentUrl = '';
let activeFilter = 'all';
let activeSort = 'resolution_desc';
let jobs = [];
let system = { file_manager: 'folder', is_local: true };
let currentVideoInfo = null;
let currentPlaylistEntries = [];

// ---------------------------------------------------------------------------
// DOM references
// ---------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);

// Tabs
const tabDownloader = $('tab-downloader');
const tabHistory = $('tab-history');
const viewDownloader = $('view-downloader');
const viewHistory = $('view-history');
const historyGallery = $('history-gallery');

const urlInput = $('url-input');
const fetchBtn = $('fetch-btn');
const fetchBtnText = $('fetch-btn-text');
const fetchSpinner = $('fetch-spinner');
const depBanner = $('dep-banner');

const clippingSection = $('clipping-section');
const timeSlider = $('time-slider');
const sliderRangeLabel = $('slider-range-label');

const subtitleSection = $('subtitle-section');
const embedSubtitlesCheck = $('embed-subtitles');
const subtitleLangSelect = $('subtitle-lang');

const audioLangSection = $('audio-lang-section');
const audioLangSelect = $('audio-lang');

const videoInfoSection = $('video-info-section');
const videoThumbnail = $('video-thumbnail');
const videoTitle = $('video-title');
const videoChannel = $('video-channel');
const videoDuration = $('video-duration');
const videoViews = $('video-views');
const videoViewsItem = $('video-views-item');

// Playlist
const playlistInfoSection = $('playlist-info-section');
const playlistTitle = $('playlist-title');
const playlistCount = $('playlist-count');
const playlistUl = $('playlist-ul');
const btnDownloadPlaylist = $('btn-download-playlist');
const btnDownloadPlaylistMp3 = $('btn-download-playlist-mp3');
const checkAllPlaylist = $('check-all-playlist');

// Search Results
const searchResultsSection = $('search-results-section');
const searchResultsCount = $('search-results-count');
const searchResultsGrid = $('search-results-grid');

// Modals
const mergeModal = $('merge-modal');
const closeMergeModalBtn = $('close-merge-modal');
const btnConfirmMerge = $('btn-confirm-merge');
const mergeVideoCodec = $('merge-video-codec');
const mergeAudioCodec = $('merge-audio-codec');

const videoModal = $('video-modal');
const closeVideoModalBtn = $('close-video-modal');
const videoIframe = $('video-iframe');

const formatsSection = $('formats-section');
const formatCount = $('format-count');
const formatsTbody = $('formats-tbody');
const filtersBar = $('filters-bar');
const sortSelect = $('sort-select');

const actionsSection = $('actions-section');
const btnDownloadSelected = $('btn-download-selected');
const btnDownloadBest = $('btn-download-best');
const btnDownloadMp4 = $('btn-download-mp4');
const btnDownloadAudio = $('btn-download-audio');

const optionsSection = $('options-section');
const maxQualitySelect = $('max-quality');
const compatibilitySelect = $('compatibility');
const removeSponsorsCheck = $('remove-sponsors');
const sizeInfo = $('size-info');

const queueSection = $('queue-section');
const queueList = $('queue-list');
const queueCount = $('queue-count');

const mergeBtnVideoOnly = $('merge-btn-video-only');
const mergeBtnMerge = $('merge-btn-merge');

const errorToast = $('error-toast');
const errorToastMessage = $('error-toast-message');
const errorToastClose = $('error-toast-close');

// ---------------------------------------------------------------------------
// Initialization
// ---------------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', () => {
  checkDependencies();
  setupEventListeners();
  connectQueue();
});

async function checkDependencies() {
  try {
    system = await api('/api/check-deps');
  } catch {
    return; // Server might not be up yet
  }
  const issues = [];
  if (!system.ffmpeg) issues.push(`FFmpeg is not installed. To install it: ${system.ffmpeg_hint}`);
  if (!system.js_runtime) issues.push(`No JavaScript runtime found, so some formats may be missing. To install one: ${system.js_hint}`);
  depBanner.textContent = '⚠️ ' + issues.join(' | ');
  depBanner.classList.toggle('visible', issues.length > 0);

  $('download-dir').textContent = `Saving to ${system.download_dir}`;
  $('ytdlp-version').textContent = `yt-dlp ${system.ytdlp_version}`;
  $('btn-update-ytdlp').style.display = system.is_local ? '' : 'none';
  $('update-banner').style.display = system.ytdlp_outdated && system.is_local ? 'flex' : 'none';
  renderQueue();
}

// Call the server. Throws an Error with a readable message if it fails.
async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('Could not reach the app. Is it still running?');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail;
    // Validation errors arrive as a list
    const message = Array.isArray(detail) ? detail[0]?.msg?.replace(/^Value error, /, '') : detail?.error;
    throw new Error(message || 'Something went wrong');
  }
  return data;
}

async function updateYtdlp() {
  const buttons = [$('btn-update-ytdlp'), $('btn-update-banner')];
  buttons.forEach(b => { b.disabled = true; b.textContent = 'Updating…'; });
  try {
    const result = await api('/api/ytdlp/update', {});
    $('update-banner').style.display = 'none';
    showNotice(result.restart_needed
      ? `yt-dlp ${result.version} is installed. Close and start the app again to use it.`
      : `yt-dlp ${result.version} is already the latest version.`);
  } catch (err) {
    showError(err.message);
  } finally {
    buttons.forEach(b => { b.disabled = false; b.textContent = 'Update yt-dlp'; });
  }
}

function setupEventListeners() {
  tabDownloader.addEventListener('click', () => switchTab('downloader'));
  tabHistory.addEventListener('click', () => switchTab('history'));

  fetchBtn.addEventListener('click', handleFetch);
  urlInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') handleFetch();
  });

  filtersBar.addEventListener('click', (e) => {
    const chip = e.target.closest('.filter-chip');
    if (!chip) return;
    filtersBar.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
    chip.classList.add('active');
    activeFilter = chip.dataset.filter;
    renderFormats();
  });

  // Main Thumbnail Watch Button
  $('main-watch-btn').addEventListener('click', () => {
    if (currentVideoInfo && currentVideoInfo.id) {
      openVideoModal(currentVideoInfo.id);
    }
  });

  sortSelect.addEventListener('change', () => {
    activeSort = sortSelect.value;
    renderFormats();
  });

  btnDownloadSelected.addEventListener('click', handleDownloadSelected);
  btnDownloadBest.addEventListener('click', () => startDownload('best'));
  btnDownloadMp4.addEventListener('click', () => startDownload('best_mp4'));
  btnDownloadAudio.addEventListener('click', () => startDownload('audio_only'));
  
  btnDownloadPlaylist.addEventListener('click', () => downloadPlaylist('best_mp4'));
  if (btnDownloadPlaylistMp3) {
    btnDownloadPlaylistMp3.addEventListener('click', () => downloadPlaylist('audio_only'));
  }

  checkAllPlaylist.addEventListener('change', (e) => {
    const cbs = document.querySelectorAll('.playlist-cb');
    cbs.forEach(cb => cb.checked = e.target.checked);
  });

  playlistUl.addEventListener('change', (e) => {
    if (e.target.classList.contains('playlist-cb')) {
      const allCbs = Array.from(document.querySelectorAll('.playlist-cb'));
      checkAllPlaylist.checked = allCbs.every(cb => cb.checked);
    }
  });
  
  $('btn-cancel-all').addEventListener('click', () => jobAction('/api/jobs/cancel-all'));
  $('btn-clear-finished').addEventListener('click', () => jobAction('/api/jobs/clear'));
  $('btn-update-ytdlp').addEventListener('click', updateYtdlp);
  $('btn-update-banner').addEventListener('click', updateYtdlp);

  [maxQualitySelect, compatibilitySelect, removeSponsorsCheck, audioLangSelect]
    .forEach(el => el.addEventListener('change', updateSizeInfo));

  mergeBtnVideoOnly.addEventListener('click', () => {
    closeMergeModal();
    startDownload('selected', selectedFormatId);
  });
  mergeBtnMerge.addEventListener('click', () => {
    closeMergeModal();
    startDownload('merge', selectedFormatId);
  });

  errorToastClose.addEventListener('click', hideError);
  mergeModal.addEventListener('click', (e) => {
    if (e.target === mergeModal) closeMergeModal();
  });
}

// ---------------------------------------------------------------------------
// Tabs & History
// ---------------------------------------------------------------------------

function switchTab(tab) {
  if (tab === 'downloader') {
    tabDownloader.classList.add('active');
    tabHistory.classList.remove('active');
    viewDownloader.style.display = 'block';
    viewHistory.style.display = 'none';
  } else {
    tabHistory.classList.add('active');
    tabDownloader.classList.remove('active');
    viewDownloader.style.display = 'none';
    viewHistory.style.display = 'block';
    loadHistory();
  }
}

async function loadHistory() {
  historyGallery.innerHTML = '<div class="spinner"></div>';
  try {
    const res = await fetch('/api/history');
    const groupedData = await res.json();
    if (groupedData.length === 0) {
      historyGallery.innerHTML = '<p style="color:var(--text-muted)">No downloads yet.</p>';
      return;
    }
    historyGallery.innerHTML = '';
    
    groupedData.forEach(group => {
      // Date Header
      const header = document.createElement('h3');
      header.className = 'history-date-header';
      
      // Convert YYYY-MM-DD to DD-MM-YYYY for display
      const [year, month, day] = group.date.split('-');
      header.textContent = `${day}-${month}-${year}`;
      
      historyGallery.appendChild(header);
      
      // Grid Container
      const grid = document.createElement('div');
      grid.className = 'history-gallery-grid';
      
      group.items.forEach(item => {
        const el = document.createElement('div');
        el.className = 'history-card';
        el.innerHTML = `
          <img src="${escapeHtml(item.thumbnail)}" alt="" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 9%22><rect width=%2216%22 height=%229%22 fill=%22%23222%22/></svg>'">
          <div class="history-card-body">
            <div class="history-card-title">${escapeHtml(item.title)}</div>
            <div class="history-card-meta">${escapeHtml(item.download_date)}</div>
            <div class="history-card-file" title="${escapeHtml(item.filepath)}">${escapeHtml(fileName(item.filepath))}</div>
            <div class="file-buttons"></div>
            <button class="btn btn-sm btn-primary redownload-btn" data-url="${escapeHtml(item.url)}" style="margin-top: 10px; width: 100%;">
              ⬇ Redownload
            </button>
          </div>
        `;
        
        const fileButtons = el.querySelector('.file-buttons');
        if (item.exists) addFileButtons(fileButtons, item.filepath);
        else fileButtons.textContent = 'File moved or deleted';

        // Attach redownload click
        el.querySelector('.redownload-btn').addEventListener('click', (e) => {
          const url = e.target.dataset.url;
          urlInput.value = url;
          switchTab('downloader');
          handleFetch(); // Auto-fetch
        });
        
        grid.appendChild(el);
      });
      
      historyGallery.appendChild(grid);
    });
  } catch (err) {
    historyGallery.innerHTML = '<p style="color:red">Failed to load history.</p>';
  }
}

// ---------------------------------------------------------------------------
// Fetch video info
// ---------------------------------------------------------------------------

async function handleFetch() {
  const inputVal = urlInput.value.trim();
  if (!inputVal) {
    showError('Please enter a YouTube URL or search query.');
    return;
  }
  
  const url = looksLikeLink(inputVal) ? inputVal : `ytsearch20:${inputVal}`;

  currentUrl = url;
  setFetchLoading(true);
  hideAllSections();

  try {
    const data = await api('/api/info', { url });

    if (data.extractor === 'youtube:search' || data.id?.startsWith('ytsearch')) {
      displaySearchResults(data);
      showSearchResultsSection();
    } else if (data.entries) {
      // Playlist or channel
      currentVideoInfo = null;
      displayPlaylistInfo(data);
      updateSizeInfo();
      currentPlaylistEntries = data.entries;
      showPlaylistSections();
    } else {
      // Single Video
      currentVideoInfo = data;
      displayVideoInfo(data);
      updateSizeInfo();
      allFormats = data.formats || [];
      selectedFormatId = null;
      btnDownloadSelected.disabled = true;
      renderFormats();
      showSections();
    }
  } catch (err) {
    showError(err.message || 'Failed to fetch video information');
  } finally {
    setFetchLoading(false);
  }
}

// Anything else is treated as a search
function looksLikeLink(text) {
  return /^(https?:\/\/|(www\.|m\.|music\.)?youtube\.com\/|youtu\.be\/)\S+$/i.test(text);
}

function setFetchLoading(loading) {
  fetchBtn.disabled = loading;
  fetchBtnText.textContent = loading ? 'Fetching…' : 'Search / Fetch';
  fetchSpinner.style.display = loading ? 'inline-block' : 'none';
}

// ---------------------------------------------------------------------------
// Display Info
// ---------------------------------------------------------------------------

function displayVideoInfo(data) {
  videoThumbnail.src = data.thumbnail || '';
  videoTitle.textContent = data.title;
  videoChannel.textContent = data.channel;
  videoDuration.textContent = data.duration_string;
  
  if (data.view_count) {
    videoViews.textContent = `${formatNumber(data.view_count)} views`;
    videoViewsItem.style.display = 'flex';
  } else {
    videoViewsItem.style.display = 'none';
  }

  // Handle Clipping Slider
  if (data.duration > 0) {
    clippingSection.style.display = 'block';
    
    if (timeSlider.noUiSlider) {
      timeSlider.noUiSlider.destroy();
    }
    
    noUiSlider.create(timeSlider, {
      start: [0, data.duration],
      connect: true,
      range: {
        'min': 0,
        'max': data.duration
      },
      step: 1
    });

    timeSlider.noUiSlider.on('update', function (values) {
      const start = parseInt(values[0], 10);
      const end = parseInt(values[1], 10);
      sliderRangeLabel.textContent = `${formatTime(start)} - ${formatTime(end)}`;
    });
    timeSlider.noUiSlider.on('change', updateSizeInfo);
  } else {
    clippingSection.style.display = 'none';
  }

  // Handle Subtitles
  const manual = data.subtitles || [];
  const automatic = data.auto_subtitles || [];
  if (manual.length + automatic.length > 0) {
    subtitleSection.style.display = 'block';
    subtitleLangSelect.innerHTML = '';
    addSubtitleGroup('From the uploader', manual, '');
    addSubtitleGroup('Automatic', automatic, 'auto:');

    // Prefer English, and a person's subtitles over automatic ones
    const values = Array.from(subtitleLangSelect.options, o => o.value);
    const preferred = ['en', 'en-US', 'en-GB', 'auto:en-orig', 'auto:en'].find(v => values.includes(v));
    subtitleLangSelect.value = preferred || values[0];

    // Show/hide dropdown when checkbox toggles
    embedSubtitlesCheck.onchange = (e) => {
      subtitleLangSelect.style.display = e.target.checked ? 'inline-block' : 'none';
    };
    // Reset state
    embedSubtitlesCheck.checked = false;
    subtitleLangSelect.style.display = 'none';

  } else {
    subtitleSection.style.display = 'none';
    embedSubtitlesCheck.checked = false;
  }

  // Handle Audio Languages
  if (data.audio_langs && data.audio_langs.length > 1) {
    audioLangSection.style.display = 'block';
    
    // Populate dropdown
    audioLangSelect.innerHTML = '';
    
    // Add "Default/Original" option
    const defOpt = document.createElement('option');
    defOpt.value = '';
    defOpt.textContent = 'Default Track';
    defOpt.selected = true;
    audioLangSelect.appendChild(defOpt);

    data.audio_langs.forEach(lang => {
      const opt = document.createElement('option');
      opt.value = lang;
      opt.textContent = lang;
      audioLangSelect.appendChild(opt);
    });
  } else {
    audioLangSection.style.display = 'none';
  }

  allFormats = data.formats || [];
  selectedFormatId = null;
  btnDownloadSelected.disabled = true;

  renderFormats();
}

function addSubtitleGroup(label, languages, prefix) {
  if (languages.length === 0) return;
  const group = document.createElement('optgroup');
  group.label = label;
  languages.forEach(lang => {
    const original = lang.endsWith('-orig');
    const code = lang.replace(/-orig$/, '');
    group.appendChild(new Option(`${languageName(code)}${original ? ' (original)' : ''}`, prefix + lang));
  });
  subtitleLangSelect.appendChild(group);
}

function languageName(code) {
  try {
    const name = new Intl.DisplayNames(['en'], { type: 'language' }).of(code);
    return name && name !== code ? `${name} [${code}]` : code;
  } catch {
    return code;
  }
}

function displayPlaylistInfo(data) {
  playlistTitle.textContent = data.title || "Playlist";
  playlistCount.textContent = `Found ${data.entries.length} videos`;
  playlistUl.innerHTML = '';
  checkAllPlaylist.checked = true;
  
  data.entries.forEach((v, i) => {
    const li = document.createElement('li');
    li.className = 'playlist-li';
    li.innerHTML = `
      <input type="checkbox" class="playlist-cb" value="${i}" checked>
      <div style="position: relative; width: 80px; height: 45px; flex-shrink: 0;">
        <img src="${v.thumbnail || `https://img.youtube.com/vi/${v.id}/mqdefault.jpg`}" alt="thumb" style="width: 100%; height: 100%; object-fit: cover;">
        <button class="watch-btn" data-id="${v.id}" style="position: absolute; bottom: 2px; right: 2px; padding: 2px 4px; font-size: 0.7rem; border-radius: 2px; z-index: 10;">
          <svg viewBox="0 0 24 24" width="10" height="10" fill="white"><path d="M8 5v14l11-7z"/></svg>
        </button>
      </div>
      <div class="playlist-li-title">${escapeHtml(v.title || v.id)}</div>
      <div style="font-size:0.85rem;color:var(--text-muted)">${v.duration_string || ''}</div>
    `;
    
    const watchBtn = li.querySelector('.watch-btn');
    if (watchBtn) {
      watchBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openVideoModal(v.id);
      });
    }

    playlistUl.appendChild(li);
  });
}

function displaySearchResults(data) {
  searchResultsCount.textContent = `Showing top ${data.entries.length} results`;
  searchResultsGrid.innerHTML = '';
  
  data.entries.forEach(v => {
    // Only display actual videos (exclude live streams or playlists if yt-dlp mixes them, but ytsearch usually returns videos)
    const el = document.createElement('div');
    el.className = 'history-card';
    el.style.cursor = 'pointer';
    
    // We use history-card layout for search results since it's identical
    el.innerHTML = `
      <div style="position: relative;">
        <img src="${v.thumbnail || `https://img.youtube.com/vi/${v.id}/mqdefault.jpg`}" alt="Thumbnail" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 9%22><rect width=%2216%22 height=%229%22 fill=%22%23222%22/></svg>'">
        <button class="watch-btn" data-id="${v.id}" style="position: absolute; bottom: 8px; right: 8px; z-index: 10;">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="white"><path d="M8 5v14l11-7z"/></svg> Watch
        </button>
      </div>
      <div class="history-card-body">
        <div class="history-card-title">${escapeHtml(v.title)}</div>
        <div class="history-card-meta">${escapeHtml(v.uploader || v.channel || '')} • ${v.duration_string || ''}</div>
      </div>
    `;
    
    // When clicked, fetch this specific video
    el.addEventListener('click', (e) => {
      // Ignore click if they clicked the watch button
      if (e.target.closest('.watch-btn')) return;
      urlInput.value = v.url || `https://www.youtube.com/watch?v=${v.id}`;
      handleFetch();
    });

    const watchBtn = el.querySelector('.watch-btn');
    if (watchBtn) {
      watchBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openVideoModal(v.id);
      });
    }
    
    searchResultsGrid.appendChild(el);
  });
}

function formatNumber(n) {
  if (n >= 1_000_000_000) return (n / 1_000_000_000).toFixed(1) + 'B';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
  return n.toString();
}

// ---------------------------------------------------------------------------
// Format table rendering
// ---------------------------------------------------------------------------

function renderFormats() {
  let formats = filterFormats(allFormats);
  formats = sortFormats(formats);

  formatCount.textContent = formats.length;
  formatsTbody.innerHTML = '';

  if (formats.length === 0) {
    formatsTbody.innerHTML = `<tr><td colspan="9" style="text-align:center;padding:2rem;">No formats found.</td></tr>`;
    return;
  }

  formats.forEach((fmt) => {
    const tr = document.createElement('tr');
    const isSelected = selectedFormatId === fmt.format_id;
    if (isSelected) tr.classList.add('selected');

    tr.innerHTML = `
      <td><input type="radio" class="format-radio" name="format" value="${escapeHtml(fmt.format_id)}" ${isSelected ? 'checked' : ''}/></td>
      <td>${escapeHtml(fmt.format_id)}</td>
      <td>${escapeHtml(fmt.resolution)}</td>
      <td>${escapeHtml(fmt.container.toUpperCase())}</td>
      <td>${formatFileSize(fmt.filesize || fmt.filesize_approx)}</td>
      <td>${formatCodec(fmt.vcodec)}</td>
      <td>${formatCodec(fmt.acodec)}</td>
      <td>${fmt.fps != null ? Math.round(fmt.fps) : '—'}</td>
      <td>${typeBadge(fmt.type_label)}</td>
    `;
    tr.addEventListener('click', (e) => {
      if (e.target.tagName === 'INPUT') return;
      tr.querySelector('.format-radio').checked = true;
      selectFormat(fmt.format_id);
    });
    tr.querySelector('input')?.addEventListener('change', () => selectFormat(fmt.format_id));
    formatsTbody.appendChild(tr);
  });
}

function selectFormat(formatId) {
  selectedFormatId = formatId;
  btnDownloadSelected.disabled = false;
  formatsTbody.querySelectorAll('tr').forEach(tr => {
    const r = tr.querySelector('.format-radio');
    if (r && r.value === formatId) tr.classList.add('selected');
    else tr.classList.remove('selected');
  });
}

function filterFormats(formats) {
  switch (activeFilter) {
    case 'video_audio': return formats.filter(f => f.type_label === 'Video + Audio');
    case 'video_only': return formats.filter(f => f.type_label === 'Video Only');
    case 'audio_only': return formats.filter(f => f.type_label === 'Audio Only');
    case 'mp4': return formats.filter(f => f.container?.toLowerCase() === 'mp4');
    case 'webm': return formats.filter(f => f.container?.toLowerCase() === 'webm');
    default: return formats;
  }
}

function sortFormats(formats) {
  const sorted = [...formats];
  switch (activeSort) {
    case 'resolution_desc': sorted.sort((a, b) => (b.height || 0) - (a.height || 0)); break;
    case 'resolution_asc': sorted.sort((a, b) => (a.height || 0) - (b.height || 0)); break;
    case 'size_desc': sorted.sort((a, b) => (getSize(b)) - (getSize(a))); break;
    case 'size_asc': sorted.sort((a, b) => (getSize(a)) - (getSize(b))); break;
  }
  return sorted;
}

function getSize(fmt) { return fmt.filesize || fmt.filesize_approx || 0; }

function formatFileSize(bytes) {
  if (!bytes || bytes === 0) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  let i = 0; let size = bytes;
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++; }
  return size.toFixed(i > 0 ? 1 : 0) + ' ' + units[i];
}

function formatTime(seconds) {
  if (isNaN(seconds)) return "00:00:00";
  const h = Math.floor(seconds / 3600).toString().padStart(2, '0');
  const m = Math.floor((seconds % 3600) / 60).toString().padStart(2, '0');
  const s = Math.floor(seconds % 60).toString().padStart(2, '0');
  return `${h}:${m}:${s}`;
}

function formatCodec(codec) {
  if (!codec || codec === 'none') return '<span style="color:var(--text-muted)">—</span>';
  const short = codec.replace('avc1.', 'H.264/').replace('av01.', 'AV1/').replace('vp9', 'VP9').replace('vp09.', 'VP9/').replace('mp4a.', 'AAC/').replace('opus', 'Opus');
  return escapeHtml(short.length > 18 ? short.substring(0, 18) + '…' : short);
}

function typeBadge(type) {
  switch (type) {
    case 'Video + Audio': return `<span class="badge badge-video-audio">✔ Video + Audio</span>`;
    case 'Video Only': return `<span class="badge badge-video-only">📹 Video Only</span> <span class="badge badge-no-audio">🔇 No Audio</span>`;
    case 'Audio Only': return `<span class="badge badge-audio-only">🎵 Audio Only</span>`;
    default: return escapeHtml(type);
  }
}

function escapeHtml(str) {
  if (str == null) return '';
  const div = document.createElement('div');
  div.textContent = String(str);
  return div.innerHTML;
}

// ---------------------------------------------------------------------------
// Download actions
// ---------------------------------------------------------------------------

function handleDownloadSelected() {
  if (!selectedFormatId) return showError('Please select a format first.');
  const fmt = allFormats.find(f => f.format_id === selectedFormatId);
  if (fmt && fmt.type_label === 'Video Only') {
    openMergeModal();
    return;
  }
  startDownload('selected', selectedFormatId);
}

// Options shared by single videos and playlists
function commonOptions() {
  return {
    max_height: Number(maxQualitySelect.value) || null,
    compatible: compatibilitySelect.value === '1',
    remove_sponsors: removeSponsorsCheck.checked,
  };
}

// Options that belong to the video being viewed
function videoRequest(action, formatId = null) {
  const request = {
    url: currentUrl,
    action,
    format_id: formatId,
    title: currentVideoInfo.title,
    thumbnail: currentVideoInfo.thumbnail,
    ...commonOptions(),
  };
  if (currentVideoInfo.duration > 0 && timeSlider.noUiSlider) {
    const [start, end] = timeSlider.noUiSlider.get().map(v => parseInt(v, 10));
    // Only a clip if the range was changed
    if (start > 0 || end < currentVideoInfo.duration) {
      request.start_time = formatTime(start);
      request.end_time = formatTime(end);
    }
  }
  if (embedSubtitlesCheck.checked && subtitleLangSelect.value) {
    request.subtitle_auto = subtitleLangSelect.value.startsWith('auto:');
    request.subtitle_lang = subtitleLangSelect.value.replace(/^auto:/, '');
  }
  if (audioLangSection.style.display !== 'none' && audioLangSelect.value) {
    request.audio_lang = audioLangSelect.value;
  }
  return request;
}

async function startDownload(action, formatId = null) {
  if (!currentVideoInfo) return;
  const request = videoRequest(action, formatId);
  try {
    const estimate = await api('/api/estimate', request);
    if (!estimate.enough_space && !confirm(
      `This download needs about ${formatFileSize(estimate.needed)} while it is being processed, ` +
      `but only ${formatFileSize(estimate.free)} is free. Download anyway?`
    )) return;
    await api('/api/download', request);
    queueSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } catch (err) {
    showError(err.message);
  }
}

async function downloadPlaylist(action) {
  const selected = Array.from(playlistUl.querySelectorAll('.playlist-cb:checked'), cb => currentPlaylistEntries[cb.value]);
  if (selected.length === 0) return showError('No videos selected!');

  btnDownloadPlaylist.disabled = btnDownloadPlaylistMp3.disabled = true;
  let added = 0;
  let problem = '';
  for (const video of selected) {
    try {
      await api('/api/download', {
        url: video.url,
        action,
        title: video.title,
        thumbnail: video.thumbnail || thumbnailUrl(video.id),
        ...commonOptions(),
      });
      added++;
    } catch (err) {
      problem = err.message;
    }
  }
  btnDownloadPlaylist.disabled = btnDownloadPlaylistMp3.disabled = false;
  if (problem) showError(`Added ${added} of ${selected.length} videos. ${problem}`);
  queueSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function thumbnailUrl(videoId) {
  return `https://img.youtube.com/vi/${videoId}/mqdefault.jpg`;
}

// ---------------------------------------------------------------------------
// Size and disk space
// ---------------------------------------------------------------------------

let sizeRequest = 0;

async function updateSizeInfo() {
  const thisRequest = ++sizeRequest;
  try {
    if (!currentVideoInfo) {
      sizeInfo.textContent = '';
      return;
    }
    const actions = { 'Best Quality': 'best', 'Best MP4': 'best_mp4', 'MP3': 'audio_only' };
    const results = await Promise.all(
      Object.values(actions).map(action => api('/api/estimate', videoRequest(action)))
    );
    if (thisRequest !== sizeRequest) return; // The options changed in the meantime

    sizeInfo.innerHTML = '';
    Object.keys(actions).forEach((label, i) => {
      const { size, height, vcodec, enough_space: enough } = results[i];
      const item = document.createElement('span');
      item.className = 'size-item' + (enough ? '' : ' size-warning');
      const details = [height && `${height}p`, vcodec && codecName(vcodec), size ? `~${formatFileSize(size)}` : 'size unknown'];
      item.innerHTML = `<strong>${label}</strong> ${escapeHtml(details.filter(Boolean).join(' · '))}${enough ? '' : ' ⚠️ not enough space'}`;
      sizeInfo.appendChild(item);
    });
    const free = document.createElement('span');
    free.className = 'size-item';
    free.innerHTML = `<strong>Free space</strong> ${formatFileSize(results[0].free)}`;
    sizeInfo.appendChild(free);
  } catch {
    if (thisRequest === sizeRequest) sizeInfo.textContent = '';
  }
}

function codecName(codec) {
  if (/^(avc|h264)/.test(codec)) return 'H.264';
  if (/^av01/.test(codec)) return 'AV1';
  if (/^vp0?9/.test(codec)) return 'VP9';
  return codec.split('.')[0];
}

// ---------------------------------------------------------------------------
// Download queue
// ---------------------------------------------------------------------------

const ACTIVE = ['queued', 'downloading', 'processing'];
const STATUS_LABELS = {
  queued: 'Waiting', downloading: 'Downloading', processing: 'Processing',
  complete: 'Complete', error: 'Failed', cancelled: 'Cancelled',
};

function connectQueue() {
  const source = new EventSource('/api/jobs/stream');
  source.onopen = () => queueSection.classList.remove('disconnected');
  source.onmessage = (event) => {
    jobs = JSON.parse(event.data);
    renderQueue();
  };
  // The browser reconnects by itself unless the connection was refused outright
  source.onerror = () => {
    queueSection.classList.add('disconnected');
    if (source.readyState === EventSource.CLOSED) setTimeout(connectQueue, 3000);
  };
}

async function jobAction(path, method = 'POST') {
  try {
    await api(path, {}, method);
  } catch (err) {
    showError(err.message);
  }
}

function renderQueue() {
  queueSection.style.display = jobs.length ? 'block' : 'none';
  const active = jobs.filter(job => ACTIVE.includes(job.status)).length;
  queueCount.textContent = active ? `${active} active` : jobs.length;
  $('btn-cancel-all').style.display = active > 1 ? '' : 'none';
  $('btn-clear-finished').style.display = active < jobs.length ? '' : 'none';
  document.title = active ? `(${active}) YouTube Downloader` : 'YouTube Downloader';

  // Update rows in place, so buttons keep focus and images don't flicker
  const rows = new Map(Array.from(queueList.children, row => [row.dataset.id, row]));
  jobs.forEach((job, index) => {
    const row = rows.get(job.id) || createQueueRow(job);
    rows.delete(job.id);
    updateQueueRow(row, job);
    if (queueList.children[index] !== row) queueList.insertBefore(row, queueList.children[index] || null);
  });
  rows.forEach(row => row.remove());
}

function createQueueRow(job) {
  const row = document.createElement('li');
  row.className = 'queue-row';
  row.dataset.id = job.id;
  row.innerHTML = `
    <img class="queue-thumb" src="${escapeHtml(job.thumbnail)}" alt="">
    <div class="queue-body">
      <div class="queue-title">${escapeHtml(job.title)}</div>
      <div class="progress-bar-wrapper"><div class="progress-bar"></div></div>
      <div class="queue-meta"></div>
    </div>
    <div class="queue-buttons"></div>
  `;
  row.querySelector('img').addEventListener('error', (e) => { e.target.style.visibility = 'hidden'; });
  return row;
}

function updateQueueRow(row, job) {
  const active = ACTIVE.includes(job.status);
  row.querySelector('.progress-bar-wrapper').style.display = active ? '' : 'none';
  row.querySelector('.progress-bar').style.width = `${job.percentage}%`;

  const details = { complete: fileName(job.filepath), error: job.message }[job.status];
  const progress = job.status === 'downloading' && job.percentage
    ? [job.message, `${job.percentage.toFixed(1)}%`, job.speed, job.eta && `${job.eta} left`].filter(Boolean).join(' · ')
    : job.message;
  row.querySelector('.queue-meta').textContent = details ? `${STATUS_LABELS[job.status]}: ${details}` : progress;

  // Only rebuild the buttons when they need to change
  const state = `${job.status} ${system.file_manager} ${system.is_local}`;
  if (row.dataset.state === state) return;
  row.dataset.state = state;
  row.classList.toggle('queue-error', job.status === 'error');
  row.classList.toggle('queue-complete', job.status === 'complete');

  const buttons = row.querySelector('.queue-buttons');
  buttons.innerHTML = '';
  if (active) {
    addButton(buttons, 'Cancel', () => jobAction(`/api/jobs/${job.id}/cancel`));
    return;
  }
  if (job.status === 'complete') addFileButtons(buttons, job.filepath);
  else addButton(buttons, 'Try again', () => jobAction(`/api/jobs/${job.id}/retry`));
  addButton(buttons, '✕', () => jobAction(`/api/jobs/${job.id}`, 'DELETE'), 'Remove from this list (keeps the file)');
}

function addButton(parent, label, onClick, description = '') {
  const button = document.createElement('button');
  button.className = 'btn btn-sm btn-secondary';
  button.textContent = label;
  if (description) {
    button.title = description;
    button.setAttribute('aria-label', description);
  }
  button.addEventListener('click', onClick);
  parent.appendChild(button);
}

function addFileButtons(parent, path) {
  if (!system.is_local) return; // Files open on the computer running the app
  const open = (how) => api(`/api/files/${how}`, { path }).catch(err => showError(err.message));
  addButton(parent, '▶ Play', () => open('play'));
  addButton(parent, `Show in ${system.file_manager}`, () => open('reveal'));
}

function fileName(path) {
  return (path || '').split(/[\\/]/).pop();
}

function openMergeModal() { mergeModal.classList.add('visible'); }
function closeMergeModal() { mergeModal.classList.remove('visible'); }

function openVideoModal(videoId) {
  if (!videoId) return;
  videoIframe.src = `https://www.youtube.com/embed/${videoId}?autoplay=1`;
  videoModal.classList.add('visible');
}

closeVideoModalBtn.addEventListener('click', () => {
  videoModal.classList.remove('visible');
  videoIframe.src = '';
});

// Escape key to close modals
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (mergeModal.classList.contains('visible')) {
      mergeModal.classList.remove('visible');
    }
    if (videoModal.classList.contains('visible')) {
      videoModal.classList.remove('visible');
      videoIframe.src = '';
    }
  }
});

function hideAllSections() {
  videoInfoSection.classList.remove('visible');
  formatsSection.classList.remove('visible');
  actionsSection.classList.remove('visible');
  optionsSection.classList.remove('visible');

  playlistInfoSection.classList.remove('visible');
  playlistInfoSection.style.display = 'none';
  
  searchResultsSection.classList.remove('visible');
  searchResultsSection.style.display = 'none';
}

function showSections() {
  videoInfoSection.classList.add('visible');
  optionsSection.classList.add('visible');
  formatsSection.classList.add('visible');
  actionsSection.classList.add('visible');
}

function showPlaylistSections() {
  playlistInfoSection.style.display = 'block';
  playlistInfoSection.classList.add('visible');
  optionsSection.classList.add('visible');
}

function showSearchResultsSection() {
  searchResultsSection.style.display = 'block';
  searchResultsSection.classList.add('visible');
}

let errorTimeout = null;
function showNotice(msg) {
  showError(msg);
  errorToast.classList.add('notice');
}
function showError(msg) {
  errorToast.classList.remove('notice');
  errorToastMessage.textContent = msg;
  errorToast.classList.add('visible');
  if (errorTimeout) clearTimeout(errorTimeout);
  errorTimeout = setTimeout(hideError, 6000);
}
function hideError() {
  errorToast.classList.remove('visible');
  if (errorTimeout) { clearTimeout(errorTimeout); errorTimeout = null; }
}
