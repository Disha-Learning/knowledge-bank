const THREADS_KEY = 'kb_threads_v1';
const THEME_KEY = 'kb_theme_v1';
const MOBILE_BREAKPOINT = 900;

const STARTER_PROMPTS = [
  {
    label: '10 mixed practice questions',
    prompt: 'Generate 10 practice questions across easy, medium, and hard difficulty from this chapter.',
    mode: 'questions',
  },
  {
    label: '5-question MCQ test',
    prompt: 'Create 5 multiple-choice questions (A-D) testing the core ideas in this chapter.',
    mode: 'mcq',
  },
  {
    label: 'Hard short-answer test',
    prompt: 'Generate 5 challenging short-answer and application questions from this chapter.',
    mode: 'chat',
  },
];

function isMobileViewport() {
  return window.innerWidth <= MOBILE_BREAKPOINT;
}

const state = {
  theme: localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light',
  sidebarOpen: !isMobileViewport(),
  threads: loadThreads(),
  activeThreadId: null,
  books: [],
  booksLoading: false,
  booksError: null,
  chaptersByBook: {},
  chaptersLoading: false,
  mode: 'chat',
  sending: false,
  readerChapter: null,
  readerContent: '',
  pickedFile: null,
};

state.activeThreadId = state.threads[0].id;

const el = {
  sidebar: document.getElementById('sidebar'),
  sidebarBackdrop: document.getElementById('sidebarBackdrop'),
  collapseSidebarBtn: document.getElementById('collapseSidebarBtn'),
  expandSidebarBtn: document.getElementById('expandSidebarBtn'),
  newChatBtn: document.getElementById('newChatBtn'),
  openIngestSidebarBtn: document.getElementById('openIngestSidebarBtn'),
  threadList: document.getElementById('threadList'),
  refreshBooksBtn: document.getElementById('refreshBooksBtn'),
  booksContainer: document.getElementById('booksContainer'),
  chaptersSection: document.getElementById('chaptersSection'),
  chaptersLoadingLabel: document.getElementById('chaptersLoadingLabel'),
  chaptersContainer: document.getElementById('chaptersContainer'),
  themeToggleBtn: document.getElementById('themeToggleBtn'),
  themeIcon: document.getElementById('themeIcon'),
  themeLabel: document.getElementById('themeLabel'),
  headerThreadTitle: document.getElementById('headerThreadTitle'),
  headerContextChip: document.getElementById('headerContextChip'),
  headerReaderBtn: document.getElementById('headerReaderBtn'),
  chatScroll: document.getElementById('chatScroll'),
  welcomeView: document.getElementById('welcomeView'),
  welcomeTitle: document.getElementById('welcomeTitle'),
  starterGrid: document.getElementById('starterGrid'),
  messageColumn: document.getElementById('messageColumn'),
  composerInput: document.getElementById('composerInput'),
  composerUploadBtn: document.getElementById('composerUploadBtn'),
  bookSelect: document.getElementById('bookSelect'),
  chapterSelect: document.getElementById('chapterSelect'),
  modeSelect: document.getElementById('modeSelect'),
  sendBtn: document.getElementById('sendBtn'),
  composerHint: document.getElementById('composerHint'),
  artifactPane: document.getElementById('artifactPane'),
  artifactTitle: document.getElementById('artifactTitle'),
  artifactMeta: document.getElementById('artifactMeta'),
  artifactQuizBtn: document.getElementById('artifactQuizBtn'),
  artifactCopyBtn: document.getElementById('artifactCopyBtn'),
  artifactCloseBtn: document.getElementById('artifactCloseBtn'),
  artifactBody: document.getElementById('artifactBody'),
  ingestModal: document.getElementById('ingestModal'),
  closeModalBtn: document.getElementById('closeModalBtn'),
  cancelModalBtn: document.getElementById('cancelModalBtn'),
  ingestForm: document.getElementById('ingestForm'),
  pdfFileInput: document.getElementById('pdfFileInput'),
  dropzoneTitle: document.getElementById('dropzoneTitle'),
  dropzoneSub: document.getElementById('dropzoneSub'),
  bookNameInput: document.getElementById('bookNameInput'),
  bookSubjectInput: document.getElementById('bookSubjectInput'),
  bookGradeInput: document.getElementById('bookGradeInput'),
  ingestError: document.getElementById('ingestError'),
  ingestSuccess: document.getElementById('ingestSuccess'),
  submitIngestBtn: document.getElementById('submitIngestBtn'),
};

function createThread(bookId = null, chapterId = null) {
  return {
    id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random()),
    title: 'New test session',
    updatedAt: new Date().toISOString(),
    bookId,
    chapterId,
    messages: [],
  };
}

function loadThreads() {
  try {
    const raw = localStorage.getItem(THREADS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch {
    // ignore storage errors
  }
  return [createThread()];
}

function saveThreads() {
  localStorage.setItem(THREADS_KEY, JSON.stringify(state.threads));
}

function getActiveThread() {
  return state.threads.find((t) => t.id === state.activeThreadId) || state.threads[0];
}

function closeSidebarOnMobile() {
  if (isMobileViewport() && state.sidebarOpen) {
    state.sidebarOpen = false;
    renderSidebarToggle();
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatInlineText(str) {
  return escapeHtml(str)
    .replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
}

function formatMessageHtml(text) {
  const blocks = String(text).replace(/\r\n/g, '\n').split(/\n{2,}/);
  return blocks
    .map((block) => {
      const trimmed = block.trim();
      if (!trimmed) return '';
      if (trimmed.startsWith('```') && trimmed.endsWith('```')) {
        const inner = trimmed.replace(/^```[^\n]*\n?/, '').replace(/```$/, '');
        return `<pre><code>${escapeHtml(inner)}</code></pre>`;
      }

      const lines = trimmed.split('\n');
      if (lines.length === 1 && /^#{1,4}\s+/.test(lines[0])) {
        const heading = lines[0].replace(/^#{1,4}\s+/, '');
        return `<h4>${formatInlineText(heading)}</h4>`;
      }
      if (lines.every((l) => /^\d+\.\s+/.test(l.trim()))) {
        const items = lines
          .map((l) => `<li>${formatInlineText(l.trim().replace(/^\d+\.\s+/, ''))}</li>`)
          .join('');
        return `<ol>${items}</ol>`;
      }
      if (lines.every((l) => /^[-*]\s+/.test(l.trim()))) {
        const items = lines
          .map((l) => `<li>${formatInlineText(l.trim().replace(/^[-*]\s+/, ''))}</li>`)
          .join('');
        return `<ul>${items}</ul>`;
      }
      return `<p>${lines.map(formatInlineText).join('<br>')}</p>`;
    })
    .join('');
}

async function apiJson(path, init) {
  const res = await fetch(path, init);
  const ct = res.headers.get('content-type') || '';
  const body = ct.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    const detail =
      body && typeof body === 'object' && 'detail' in body
        ? String(body.detail)
        : typeof body === 'string' && body
          ? body
          : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return body;
}

async function fetchBooks() {
  state.booksLoading = true;
  state.booksError = null;
  renderLibrary();
  try {
    const payload = await apiJson('/books/?page=1&size=50');
    state.books = payload.data || [];
    const thread = getActiveThread();
    const bookExists = state.books.some((b) => b.id === thread.bookId);
    if ((!bookExists || thread.bookId == null) && state.books.length > 0) {
      thread.bookId = state.books[0].id;
      thread.chapterId = null;
      saveThreads();
    } else if (!bookExists) {
      thread.bookId = null;
      thread.chapterId = null;
      saveThreads();
    }
    if (thread.bookId != null) {
      await fetchChapters(thread.bookId);
    }
  } catch (err) {
    state.booksError = err.message || 'Unable to load books.';
  } finally {
    state.booksLoading = false;
    renderAll();
  }
}

async function fetchChapters(bookId) {
  if (bookId == null) return;
  state.chaptersLoading = true;
  renderLibrary();
  try {
    const payload = await apiJson(`/chapters/?book_id=${encodeURIComponent(bookId)}`);
    const chapters = payload.data || [];
    state.chaptersByBook[bookId] = chapters;
    const thread = getActiveThread();
    if (thread.bookId === bookId) {
      const chapterExists = chapters.some((c) => c.id === thread.chapterId);
      if (!chapterExists) {
        thread.chapterId = chapters.length > 0 ? chapters[0].id : null;
        saveThreads();
      }
    }
  } catch {
    delete state.chaptersByBook[bookId];
  } finally {
    state.chaptersLoading = false;
    renderAll();
  }
}

async function openReader(chapter) {
  closeSidebarOnMobile();
  state.readerChapter = chapter;
  state.readerContent = '';
  el.artifactPane.classList.remove('hidden');
  el.artifactTitle.textContent = chapter.name;
  el.artifactMeta.textContent = `Chapter #${chapter.id}`;
  el.artifactBody.innerHTML = '<div class="artifact-empty">Loading chapter text…</div>';
  renderHeader();

  try {
    const payload = await apiJson(`/chapters/content/${chapter.id}`);
    const text = payload.data || '';
    state.readerContent = text;
    const words = text.trim() ? text.trim().split(/\s+/).length : 0;
    el.artifactMeta.textContent = `Chapter #${chapter.id} · ${words.toLocaleString()} words`;
    el.artifactBody.innerHTML = text
      ? `<article class="chapter-reader-text">${escapeHtml(text)}</article>`
      : '<div class="artifact-empty">No extracted text stored for this chapter yet.</div>';
  } catch (err) {
    el.artifactBody.innerHTML = `<div class="artifact-error">${escapeHtml(err.message)}</div>`;
  }
}

/**
 * Send a chat turn for the selected chapter via POST /questions/ask.
 */
async function sendStudyTurn(prompt) {
  const thread = getActiveThread();
  const chapters = thread.bookId != null ? state.chaptersByBook[thread.bookId] || [] : [];
  const chapter = chapters.find((c) => c.id === thread.chapterId);

  if (!chapter) {
    throw new Error('Please select a book and chapter first so the AI knows which chapter to build a test from.');
  }

  const modePrefix =
    state.mode === 'questions'
      ? '[Mode: 10 mixed practice questions] '
      : state.mode === 'mcq'
        ? '[Mode: Multiple-choice quiz (A-D)] '
        : '';

  const payload = await apiJson('/questions/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      input: `${modePrefix}${prompt}`,
      session_id: thread.id,
      chapter_id: chapter.id,
    }),
  });

  const data = payload.data && typeof payload.data === 'object' ? payload.data : {};
  return {
    text: typeof payload.data === 'string' ? payload.data : data.answer || '',
    artifactChapterId: chapter.id,
    metrics: {
      inputTokens: data.input_tokens ?? null,
      outputTokens: data.output_tokens ?? null,
      cachedTokens: data.cached_tokens ?? null,
      totalTokens: data.total_tokens ?? null,
      responseTimeMs: data.response_time_ms ?? null,
    },
  };
}

function renderTheme() {
  document.documentElement.dataset.theme = state.theme;
  el.themeIcon.textContent = state.theme === 'light' ? '☾' : '☀';
  el.themeLabel.textContent = state.theme === 'light' ? 'Dark mode' : 'Light mode';
}

function renderSidebarToggle() {
  el.sidebar.classList.toggle('collapsed', !state.sidebarOpen);
  el.expandSidebarBtn.classList.toggle('hidden', state.sidebarOpen && !isMobileViewport());
  el.sidebarBackdrop.classList.toggle('hidden', !(state.sidebarOpen && isMobileViewport()));
}

function renderThreads() {
  el.threadList.innerHTML = state.threads
    .map((t) => {
      const active = t.id === state.activeThreadId ? 'active' : '';
      const delBtn =
        state.threads.length > 1
          ? `<button type="button" class="thread-delete" data-del-thread="${escapeHtml(t.id)}" title="Delete session" aria-label="Delete session">✕</button>`
          : '';
      return `
        <div class="thread-item ${active}" data-thread-id="${escapeHtml(t.id)}">
          <span class="truncate">${escapeHtml(t.title)}</span>
          ${delBtn}
        </div>
      `;
    })
    .join('');
}

function renderLibrary() {
  const thread = getActiveThread();
  if (state.booksError) {
    el.booksContainer.innerHTML = `<div class="sidebar-hint error-text">${escapeHtml(state.booksError)}</div>`;
  } else if (state.books.length === 0 && !state.booksLoading) {
    el.booksContainer.innerHTML =
      '<button type="button" id="emptyUploadBtn" class="empty-library-card">+ Upload your first textbook PDF</button>';
  } else {
    el.booksContainer.innerHTML = state.books
      .map((book) => {
        const active = book.id === thread.bookId ? 'active' : '';
        const badge = book.grade ? `G${book.grade}` : book.subject || '';
        return `
          <button type="button" class="library-item ${active}" data-book-id="${book.id}">
            <span class="truncate">${escapeHtml(book.name)}</span>
            ${badge ? `<span class="meta-badge">${escapeHtml(badge)}</span>` : ''}
          </button>
        `;
      })
      .join('');
  }

  if (thread.bookId == null) {
    el.chaptersSection.classList.add('hidden');
    return;
  }

  el.chaptersSection.classList.remove('hidden');
  el.chaptersLoadingLabel.classList.toggle('hidden', !state.chaptersLoading);
  const chapters = state.chaptersByBook[thread.bookId] || [];

  if (chapters.length === 0 && !state.chaptersLoading) {
    el.chaptersContainer.innerHTML = '<div class="sidebar-hint">No chapters found.</div>';
    return;
  }

  el.chaptersContainer.innerHTML = chapters
    .map((ch) => {
      const active = ch.id === thread.chapterId ? 'active' : '';
      return `
        <div class="chapter-row ${active}">
          <button type="button" class="chapter-select-btn" data-chapter-id="${ch.id}" title="${escapeHtml(ch.name)}">
            <span class="truncate">${escapeHtml(ch.name)}</span>
          </button>
          <button type="button" class="mini-icon-btn" data-read-chapter="${ch.id}" title="Read chapter text" aria-label="Read ${escapeHtml(ch.name)}">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
            </svg>
          </button>
        </div>
      `;
    })
    .join('');
}

function renderComposerSelects() {
  const thread = getActiveThread();
  el.bookSelect.innerHTML =
    '<option value="">All books</option>' +
    state.books
      .map(
        (b) =>
          `<option value="${b.id}" ${b.id === thread.bookId ? 'selected' : ''}>${escapeHtml(b.name)}</option>`,
      )
      .join('');

  const chapters = thread.bookId != null ? state.chaptersByBook[thread.bookId] || [] : [];
  el.chapterSelect.disabled = chapters.length === 0;
  el.chapterSelect.innerHTML =
    `<option value="">${chapters.length === 0 ? 'No chapters' : 'All chapters'}</option>` +
    chapters
      .map(
        (c) =>
          `<option value="${c.id}" ${c.id === thread.chapterId ? 'selected' : ''}>${escapeHtml(c.name)}</option>`,
      )
      .join('');

  el.modeSelect.value = state.mode;
}

function renderHeader() {
  const thread = getActiveThread();
  const book = state.books.find((b) => b.id === thread.bookId);
  const chapters = thread.bookId != null ? state.chaptersByBook[thread.bookId] || [] : [];
  const chapter = chapters.find((c) => c.id === thread.chapterId);

  el.headerThreadTitle.textContent = thread.title;
  if (book) {
    el.headerContextChip.textContent = chapter ? `${book.name} / ${chapter.name}` : book.name;
    el.headerContextChip.classList.remove('hidden');
  } else {
    el.headerContextChip.classList.add('hidden');
  }

  if (chapter) {
    el.headerReaderBtn.classList.remove('hidden');
    const isOpen = state.readerChapter && state.readerChapter.id === chapter.id;
    el.headerReaderBtn.classList.toggle('active', Boolean(isOpen));
    el.headerReaderBtn.textContent = isOpen ? 'Reader open' : 'Read chapter';
  } else {
    el.headerReaderBtn.classList.add('hidden');
  }
}

function formatDuration(ms) {
  if (ms == null) return null;
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function formatMetricsHtml(metrics) {
  if (!metrics) return '';
  const items = [];
  const duration = formatDuration(metrics.responseTimeMs);
  if (duration) {
    items.push(
      `<span class="metric-item metric-time"><span class="metric-dot" aria-hidden="true"></span><span class="metric-val">${escapeHtml(duration)}</span></span>`,
    );
  }
  if (metrics.inputTokens != null) {
    items.push(
      `<span class="metric-item"><span class="metric-lbl">In</span><span class="metric-val">${metrics.inputTokens.toLocaleString()}</span></span>`,
    );
  }
  if (metrics.outputTokens != null) {
    items.push(
      `<span class="metric-item"><span class="metric-lbl">Out</span><span class="metric-val">${metrics.outputTokens.toLocaleString()}</span></span>`,
    );
  }
  if (metrics.cachedTokens != null) {
    items.push(
      `<span class="metric-item metric-cached"><span class="metric-lbl">Cached</span><span class="metric-val">${metrics.cachedTokens.toLocaleString()}</span></span>`,
    );
  }
  if (metrics.totalTokens != null) {
    items.push(
      `<span class="metric-item metric-total"><span class="metric-lbl">Total</span><span class="metric-val">${metrics.totalTokens.toLocaleString()}</span></span>`,
    );
  }
  return items.length ? `<div class="message-metrics" aria-label="Response metrics">${items.join('')}</div>` : '';
}

function renderMessages() {
  const thread = getActiveThread();
  const chapters = thread.bookId != null ? state.chaptersByBook[thread.bookId] || [] : [];
  const chapter = chapters.find((c) => c.id === thread.chapterId);

  if (thread.messages.length === 0) {
    el.welcomeView.classList.remove('hidden');
    el.messageColumn.classList.add('hidden');
    el.welcomeTitle.textContent = chapter
      ? `Create a test: ${chapter.name}`
      : 'Build chapter tests directly from your textbooks';
    el.starterGrid.innerHTML = STARTER_PROMPTS.map(
      (s, i) => `
        <button type="button" class="starter-card" data-starter-idx="${i}">
          <span class="starter-label">${escapeHtml(s.label)}</span>
          <span class="starter-desc">${escapeHtml(s.prompt)}</span>
        </button>
      `,
    ).join('');
    return;
  }

  el.welcomeView.classList.add('hidden');
  el.messageColumn.classList.remove('hidden');

  const rows = thread.messages
    .map((m) => {
      if (m.role === 'user') {
        const ctxTag =
          m.context && m.context.chapterName
            ? `<div class="msg-context-tag">${escapeHtml(m.context.chapterName)}</div>`
            : '';
        return `
          <div class="message-row user">
            <div class="message-bubble user">
              ${ctxTag}
              <div class="message-prose">${formatMessageHtml(m.content)}</div>
            </div>
          </div>
        `;
      }

      const readerAction =
        m.artifactChapterId != null
          ? `<button type="button" class="msg-action-btn" data-open-chapter="${m.artifactChapterId}">Open chapter text</button>`
          : '';

      const metricsHtml = formatMetricsHtml(m.metrics);

      return `
        <div class="message-row assistant">
          <div class="assistant-avatar" aria-hidden="true">KB</div>
          <div class="message-bubble assistant ${m.isError ? 'error' : ''}">
            <div class="message-prose">${formatMessageHtml(m.content)}</div>
            <div class="message-footer">
              <div class="message-actions">
                <button type="button" class="msg-action-btn" data-copy-msg="${escapeHtml(m.id)}">Copy</button>
                ${readerAction}
              </div>
              ${metricsHtml}
            </div>
          </div>
        </div>
      `;
    })
    .join('');

  const thinking = state.sending
    ? `
      <div class="message-row assistant">
        <div class="assistant-avatar" aria-hidden="true">KB</div>
        <div class="thinking-pill"><span class="dot"></span><span class="dot"></span><span class="dot"></span></div>
      </div>
    `
    : '';

  el.messageColumn.innerHTML = rows + thinking;
  el.chatScroll.scrollTop = el.chatScroll.scrollHeight;
}

function renderAll() {
  renderTheme();
  renderSidebarToggle();
  renderThreads();
  renderLibrary();
  renderComposerSelects();
  renderHeader();
  renderMessages();
}

function updateSendButton() {
  el.sendBtn.disabled = state.sending || !el.composerInput.value.trim();
}

function resizeTextarea() {
  el.composerInput.style.height = 'auto';
  el.composerInput.style.height = `${Math.min(el.composerInput.scrollHeight, 160)}px`;
}

function showComposerHint(message) {
  if (!el.composerHint) return;
  if (!message) {
    el.composerHint.classList.add('hidden');
    el.composerHint.textContent = '';
    return;
  }
  el.composerHint.textContent = message;
  el.composerHint.classList.remove('hidden');
}

async function handleSend(rawPrompt) {
  const prompt = rawPrompt.trim();
  if (!prompt || state.sending) return;

  const thread = getActiveThread();
  const book = state.books.find((b) => b.id === thread.bookId);
  const chapters = thread.bookId != null ? state.chaptersByBook[thread.bookId] || [] : [];
  const chapter = chapters.find((c) => c.id === thread.chapterId);

  if (!chapter) {
    showComposerHint(
      book
        ? 'Select a chapter below before sending your question.'
        : 'Upload or select a book and chapter first before sending.',
    );
    (book ? el.chapterSelect : el.bookSelect).focus();
    return;
  }

  showComposerHint('');

  if (thread.messages.length === 0) {
    thread.title = prompt.length > 42 ? `${prompt.slice(0, 42)}...` : prompt;
  }

  thread.messages.push({
    id: String(Date.now()),
    role: 'user',
    content: prompt,
    context: {
      chapterName: chapter ? chapter.name : null,
    },
  });
  thread.updatedAt = new Date().toISOString();
  saveThreads();

  el.composerInput.value = '';
  resizeTextarea();
  state.sending = true;
  updateSendButton();
  renderAll();

  try {
    const reply = await sendStudyTurn(prompt);
    thread.messages.push({
      id: String(Date.now() + 1),
      role: 'assistant',
      content: reply.text,
      artifactChapterId: reply.artifactChapterId,
      metrics: reply.metrics,
    });
  } catch (err) {
    thread.messages.push({
      id: String(Date.now() + 1),
      role: 'assistant',
      content: err.message || 'Request failed.',
      isError: true,
    });
  } finally {
    state.sending = false;
    saveThreads();
    updateSendButton();
    renderAll();
  }
}

function selectBook(bookId) {
  const thread = getActiveThread();
  thread.bookId = bookId;
  const cached = bookId != null ? state.chaptersByBook[bookId] : null;
  thread.chapterId = cached && cached.length > 0 ? cached[0].id : null;
  saveThreads();
  if (bookId != null && (!cached || cached.length === 0)) {
    fetchChapters(bookId);
  }
  renderAll();
}

function selectChapter(chapterId) {
  const thread = getActiveThread();
  thread.chapterId = chapterId;
  showComposerHint('');
  saveThreads();
  renderAll();
}

function openIngestModal() {
  closeSidebarOnMobile();
  state.pickedFile = null;
  el.ingestForm.reset();
  el.dropzoneTitle.textContent = 'Choose a PDF file to upload';
  el.dropzoneSub.textContent = 'Must be a text-layer PDF (not scanned images)';
  el.ingestError.classList.add('hidden');
  el.ingestSuccess.classList.add('hidden');
  el.submitIngestBtn.classList.remove('hidden');
  el.submitIngestBtn.disabled = false;
  el.submitIngestBtn.textContent = 'Ingest book';
  el.cancelModalBtn.textContent = 'Cancel';
  el.ingestModal.classList.remove('hidden');
}

function closeIngestModal() {
  el.ingestModal.classList.add('hidden');
}

// Event Listeners
el.collapseSidebarBtn.addEventListener('click', () => {
  state.sidebarOpen = false;
  renderSidebarToggle();
});

el.sidebarBackdrop.addEventListener('click', () => {
  state.sidebarOpen = false;
  renderSidebarToggle();
});

el.expandSidebarBtn.addEventListener('click', () => {
  state.sidebarOpen = true;
  renderSidebarToggle();
});

window.addEventListener('resize', renderSidebarToggle);

el.themeToggleBtn.addEventListener('click', () => {
  state.theme = state.theme === 'light' ? 'dark' : 'light';
  localStorage.setItem(THEME_KEY, state.theme);
  renderTheme();
});

el.newChatBtn.addEventListener('click', () => {
  const curr = getActiveThread();
  const next = createThread(curr.bookId, curr.chapterId);
  state.threads.unshift(next);
  state.activeThreadId = next.id;
  saveThreads();
  closeSidebarOnMobile();
  renderAll();
});

el.refreshBooksBtn.addEventListener('click', fetchBooks);
el.openIngestSidebarBtn.addEventListener('click', openIngestModal);
el.composerUploadBtn.addEventListener('click', openIngestModal);
el.closeModalBtn.addEventListener('click', closeIngestModal);
el.cancelModalBtn.addEventListener('click', closeIngestModal);

el.threadList.addEventListener('click', (e) => {
  const delBtn = e.target.closest('[data-del-thread]');
  if (delBtn) {
    const id = delBtn.getAttribute('data-del-thread');
    state.threads = state.threads.filter((t) => t.id !== id);
    if (state.threads.length === 0) state.threads.push(createThread());
    if (state.activeThreadId === id) state.activeThreadId = state.threads[0].id;
    saveThreads();
    renderAll();
    return;
  }

  const item = e.target.closest('[data-thread-id]');
  if (item) {
    state.activeThreadId = item.getAttribute('data-thread-id');
    const thread = getActiveThread();
    if (thread.bookId != null && !state.chaptersByBook[thread.bookId]) {
      fetchChapters(thread.bookId);
    }
    closeSidebarOnMobile();
    renderAll();
  }
});

el.booksContainer.addEventListener('click', (e) => {
  if (e.target.closest('#emptyUploadBtn')) {
    openIngestModal();
    return;
  }
  const btn = e.target.closest('[data-book-id]');
  if (btn) {
    selectBook(Number(btn.getAttribute('data-book-id')));
  }
});

el.chaptersContainer.addEventListener('click', (e) => {
  const readBtn = e.target.closest('[data-read-chapter]');
  if (readBtn) {
    const id = Number(readBtn.getAttribute('data-read-chapter'));
    const thread = getActiveThread();
    const ch = (state.chaptersByBook[thread.bookId] || []).find((c) => c.id === id);
    if (ch) openReader(ch);
    return;
  }

  const selectBtn = e.target.closest('[data-chapter-id]');
  if (selectBtn) {
    selectChapter(Number(selectBtn.getAttribute('data-chapter-id')));
    closeSidebarOnMobile();
  }
});

el.bookSelect.addEventListener('change', (e) => {
  selectBook(e.target.value ? Number(e.target.value) : null);
});

el.chapterSelect.addEventListener('change', (e) => {
  selectChapter(e.target.value ? Number(e.target.value) : null);
});

el.modeSelect.addEventListener('change', (e) => {
  state.mode = e.target.value;
});

el.headerReaderBtn.addEventListener('click', () => {
  const thread = getActiveThread();
  const chapters = state.chaptersByBook[thread.bookId] || [];
  const ch = chapters.find((c) => c.id === thread.chapterId);
  if (!ch) return;
  if (state.readerChapter && state.readerChapter.id === ch.id) {
    state.readerChapter = null;
    el.artifactPane.classList.add('hidden');
    renderHeader();
  } else {
    openReader(ch);
  }
});

el.starterGrid.addEventListener('click', (e) => {
  const card = e.target.closest('[data-starter-idx]');
  if (!card) return;
  const starter = STARTER_PROMPTS[Number(card.getAttribute('data-starter-idx'))];
  if (!starter) return;
  state.mode = starter.mode;
  renderComposerSelects();
  handleSend(starter.prompt);
});

el.messageColumn.addEventListener('click', async (e) => {
  const copyBtn = e.target.closest('[data-copy-msg]');
  if (copyBtn) {
    const id = copyBtn.getAttribute('data-copy-msg');
    const msg = getActiveThread().messages.find((m) => m.id === id);
    if (msg) {
      await navigator.clipboard.writeText(msg.content);
      copyBtn.textContent = 'Copied';
      setTimeout(() => {
        copyBtn.textContent = 'Copy';
      }, 1500);
    }
    return;
  }

  const openBtn = e.target.closest('[data-open-chapter]');
  if (openBtn) {
    const id = Number(openBtn.getAttribute('data-open-chapter'));
    const allChapters = Object.values(state.chaptersByBook).flat();
    const ch = allChapters.find((c) => c.id === id) || { id, name: `Chapter #${id}` };
    openReader(ch);
  }
});

el.composerInput.addEventListener('input', () => {
  resizeTextarea();
  updateSendButton();
});

el.composerInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    handleSend(el.composerInput.value);
  }
});

el.sendBtn.addEventListener('click', () => handleSend(el.composerInput.value));

el.artifactCloseBtn.addEventListener('click', () => {
  state.readerChapter = null;
  el.artifactPane.classList.add('hidden');
  renderHeader();
});

el.artifactCopyBtn.addEventListener('click', async () => {
  if (!state.readerContent) return;
  await navigator.clipboard.writeText(state.readerContent);
  el.artifactCopyBtn.title = 'Copied!';
  setTimeout(() => {
    el.artifactCopyBtn.title = 'Copy chapter text';
  }, 1500);
});

el.artifactQuizBtn.addEventListener('click', () => {
  if (!state.readerChapter) return;
  selectChapter(state.readerChapter.id);
  if (isMobileViewport()) {
    state.readerChapter = null;
    el.artifactPane.classList.add('hidden');
    renderHeader();
  }
  el.composerInput.value = `Generate 10 mixed practice questions from "${state.readerChapter.name}".`;
  resizeTextarea();
  updateSendButton();
  el.composerInput.focus();
});

el.pdfFileInput.addEventListener('change', (e) => {
  const file = e.target.files && e.target.files[0];
  state.pickedFile = file || null;
  el.ingestError.classList.add('hidden');
  if (file) {
    el.dropzoneTitle.textContent = file.name;
    el.dropzoneSub.textContent = `${(file.size / (1024 * 1024)).toFixed(2)} MB`;
    if (!el.bookNameInput.value.trim()) {
      el.bookNameInput.value = file.name.replace(/\.pdf$/i, '').slice(0, 50);
    }
  }
});

el.ingestForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  el.ingestError.classList.add('hidden');

  if (!state.pickedFile) {
    el.ingestError.textContent = 'Please choose a PDF textbook file.';
    el.ingestError.classList.remove('hidden');
    return;
  }
  if (!el.bookNameInput.value.trim()) {
    el.ingestError.textContent = 'Please enter a book name.';
    el.ingestError.classList.remove('hidden');
    return;
  }

  const fd = new FormData();
  fd.append('file', state.pickedFile);
  fd.append('name', el.bookNameInput.value.trim());
  if (el.bookSubjectInput.value.trim()) fd.append('subject', el.bookSubjectInput.value.trim());
  if (el.bookGradeInput.value) fd.append('grade', el.bookGradeInput.value);

  el.submitIngestBtn.disabled = true;
  el.submitIngestBtn.textContent = 'Ingesting PDF…';

  try {
    const payload = await apiJson('/books/ingest', { method: 'POST', body: fd });
    const toc = payload.data || [];
    const preview = toc
      .slice(0, 8)
      .map(
        ([title, page]) =>
          `<li><span class="truncate">${escapeHtml(title)}</span><span class="toc-page">p. ${page + 1}</span></li>`,
      )
      .join('');
    el.ingestSuccess.innerHTML = `
      <div class="ingest-success-title">✓ Ingested ${toc.length} chapters</div>
      <ul class="toc-preview">${preview}</ul>
    `;
    el.ingestSuccess.classList.remove('hidden');
    el.submitIngestBtn.classList.add('hidden');
    el.cancelModalBtn.textContent = 'Done';
    await fetchBooks();
  } catch (err) {
    el.ingestError.textContent = err.message || 'Failed to ingest PDF.';
    el.ingestError.classList.remove('hidden');
    el.submitIngestBtn.disabled = false;
    el.submitIngestBtn.textContent = 'Ingest book';
  }
});

renderAll();
fetchBooks();
