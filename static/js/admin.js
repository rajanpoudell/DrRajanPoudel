/* Rajan Poudel — Admin Workspace & Blog Studio JS (zero JSON editing!) */
(function () {
    'use strict';

    const state = {
        activeTab: 'overview',
        posts: [],
        postFilter: 'all',
        editingPostId: null,
        tags: [],
        testimonials: [],
        tFilter: 'pending',
        contacts: [],
        cFilter: 'all',
        submitUrl: document.body.dataset.testimonialUrl || (window.location.origin + '/testimonials/submit'),
    };

    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));

    function fmtDate(iso) {
        if (!iso) return '';
        const d = new Date(iso);
        return isNaN(d) ? String(iso).slice(0, 10) : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    }

    function toast(msg, isError = false) {
        const el = $('toast');
        if (!el) return;
        el.textContent = msg;
        el.classList.toggle('is-error', isError);
        el.classList.add('is-open');
        clearTimeout(toast._t);
        toast._t = setTimeout(() => el.classList.remove('is-open'), 2800);
    }

    async function api(url, opts = {}) {
        const res = await fetch(url, {
            headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
            ...opts,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
            throw new Error(data.error || `Request failed (${res.status})`);
        }
        return data;
    }

    function slugify(str) {
        return String(str || '').toLowerCase().trim()
            .replace(/[^a-z0-9\s-]/g, '')
            .replace(/[\s_-]+/g, '-')
            .replace(/^-+|-+$/g, '')
            .slice(0, 90);
    }

    // Navigation
    const TAB_TITLES = {
        overview: 'Overview',
        blog: 'Blog Studio',
        testimonials: 'Testimonials & QR',
        contacts: 'Messages',
        greatdoctor: 'GreatDoctor',
        habits: 'Habits',
        finance: 'Finance',
    };

    function switchTab(tab) {
        state.activeTab = tab;
        document.querySelectorAll('.sb-btn[data-tab]').forEach(b => {
            b.classList.toggle('is-active', b.dataset.tab === tab);
        });
        document.querySelectorAll('.tab-panel').forEach(p => {
            p.classList.toggle('hidden', p.id !== 'panel-' + tab);
        });
        if ($('pageTitle')) $('pageTitle').textContent = TAB_TITLES[tab] || 'Dashboard';
        $('sidebar')?.classList.remove('is-open');

        if (tab === 'overview') loadOverview();
        if (tab === 'blog') loadPosts();
        if (tab === 'testimonials') { initQR(); loadTestimonials(); }
        if (tab === 'contacts') loadContacts();
        if (tab === 'greatdoctor') loadGreatDoctor();
        if (tab === 'habits') loadHabits();
        if (tab === 'finance') loadFinance();
    }

    document.querySelectorAll('.sb-btn[data-tab]').forEach(btn => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });
    document.querySelectorAll('[data-jump-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
            const t = btn.dataset.jumpTab;
            switchTab(t);
            if (btn.dataset.action === 'new-post') openEditor(null);
        });
    });

    $('mobileMenuBtn')?.addEventListener('click', () => $('sidebar')?.classList.add('is-open'));
    $('sbClose')?.addEventListener('click', () => $('sidebar')?.classList.remove('is-open'));

    // =========================================================================
    // Overview
    // =========================================================================
    async function loadOverview() {
        try {
            const data = await api('/api/admin/overview');
            const s = data.stats || {};
            $('stPub').textContent = s.published_posts ?? 0;
            $('stDraft').textContent = s.draft_posts ?? 0;
            $('stPendingT').textContent = s.pending_testimonials ?? 0;
            $('stUnread').textContent = s.unread_contacts ?? 0;

            $('badgePendingT').textContent = s.pending_testimonials ?? 0;
            $('badgePendingT').classList.toggle('hidden', !(s.pending_testimonials > 0));
            $('badgeUnreadC').textContent = s.unread_contacts ?? 0;
            $('badgeUnreadC').classList.toggle('hidden', !(s.unread_contacts > 0));

            const recentPostsEl = $('ovRecentPosts');
            const posts = data.recent_posts || [];
            recentPostsEl.innerHTML = posts.length
                ? posts.map(p => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(p.title)} <span class="pill pill-${esc(p.status)}">${esc(p.status)}</span></div>
                            <div class="list-row-meta">${esc(p.category || 'Article')} &middot; ${p.read_time || 1} min read &middot; ${fmtDate(p.updated_at || p.created_at)}</div>
                        </div>
                        <button type="button" class="btn btn-ghost btn-sm" data-ov-edit-post="${esc(p.id)}">Edit</button>
                    </div>`).join('')
                : '<div class="empty-msg">No blog posts yet. Start your first article!</div>';

            recentPostsEl.querySelectorAll('[data-ov-edit-post]').forEach(b => {
                b.addEventListener('click', async () => {
                    await loadPosts();
                    const post = state.posts.find(x => x.id === b.dataset.ovEditPost);
                    switchTab('blog');
                    if (post) openEditor(post);
                });
            });

            const recentMsgEl = $('ovRecentContacts');
            const msgs = data.recent_contacts || [];
            recentMsgEl.innerHTML = msgs.length
                ? msgs.map(c => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(c.name)} <span class="pill pill-${esc(c.status)}">${esc(c.status)}</span></div>
                            <div class="list-row-meta">${esc(c.topic || 'Inquiry')} &middot; ${fmtDate(c.created_at)}</div>
                        </div>
                        <button type="button" class="btn btn-ghost btn-sm" data-open-msgs>Open</button>
                    </div>`).join('')
                : '<div class="empty-msg">No messages yet.</div>';
            recentMsgEl.querySelectorAll('[data-open-msgs]').forEach(b => b.addEventListener('click', () => switchTab('contacts')));
        } catch (err) {
            toast(err.message, true);
        }

        // Load Nepali Date + IPOs quietly
        try {
            const w = await api('/api/admin/dashboard-widgets');
            const cal = w.calendar || {};
            $('wDateNp').textContent = cal.nepali_date_en || cal.nepali_date_np || 'Unavailable';
            $('wDateEn').textContent = `${cal.english_date || ''}${cal.npt_time ? ' · ' + cal.npt_time + ' NPT' : ''}`;
            const ipos = w.ipos || [];
            $('wIpos').innerHTML = ipos.length
                ? ipos.slice(0, 4).map(i => `
                    <div class="list-row" style="padding:10px 14px;">
                        <div>
                            <div style="font-size:13.5px;font-weight:600;">${esc(i.company || i.company_name || i.name)}</div>
                            <div style="font-size:12px;color:var(--text-2);">${esc(i.days_label || i.opening_date || '')}</div>
                        </div>
                        <span class="pill ${i.is_open ? 'pill-open' : 'pill-purple'}">${esc(i.status)}</span>
                    </div>`).join('')
                : '<div style="font-size:13px;color:var(--text-muted);">No open or upcoming IPOs listed.</div>';
        } catch {}
    }

    // =========================================================================
    // Blog Studio
    // =========================================================================
    async function loadPosts() {
        try {
            const data = await api('/api/admin/blog');
            state.posts = data.posts || [];
            renderPostList();
        } catch (err) {
            toast(err.message, true);
        }
    }

    function renderPostList() {
        const search = ($('blogSearch')?.value || '').trim().toLowerCase();
        const filtered = state.posts.filter(p => {
            if (state.postFilter !== 'all' && p.status !== state.postFilter) return false;
            if (search) {
                const hay = `${p.title} ${p.category} ${p.excerpt} ${(p.tags || []).join(' ')}`.toLowerCase();
                if (!hay.includes(search)) return false;
            }
            return true;
        });

        const list = $('blogList');
        if (!filtered.length) {
            list.innerHTML = '<div class="empty-msg">No posts match this filter. Click <strong>New Post</strong> to start writing.</div>';
            return;
        }
        list.innerHTML = filtered.map(p => `
            <div class="list-row">
                <div class="list-row-main">
                    <div class="list-row-title">
                        ${esc(p.title)}
                        <span class="pill pill-${esc(p.status)}">${esc(p.status)}</span>
                        ${p.featured ? '<span class="pill pill-purple">Featured</span>' : ''}
                    </div>
                    <div class="list-row-meta">
                        ${esc(p.category || 'Engineering')} &middot; ${p.word_count || 0} words &middot; ${p.read_time || 1} min read &middot; Updated ${fmtDate(p.updated_at || p.created_at)}
                    </div>
                </div>
                <div class="list-row-actions">
                    <button type="button" class="btn btn-primary btn-sm" data-b-edit="${esc(p.id)}"><i class="ri-edit-line"></i> Edit</button>
                    <button type="button" class="btn btn-ghost btn-sm" data-b-toggle="${esc(p.id)}">${p.status === 'published' ? 'Unpublish' : 'Publish'}</button>
                    <a class="btn btn-ghost btn-sm btn-icon" title="View post" href="/blog/${esc(p.slug)}${p.status === 'draft' ? '?preview=1' : ''}" target="_blank" rel="noopener"><i class="ri-external-link-line"></i></a>
                    <button type="button" class="btn btn-ghost btn-sm btn-icon" title="Duplicate" data-b-dup="${esc(p.id)}"><i class="ri-file-copy-line"></i></button>
                    <button type="button" class="btn btn-danger btn-sm btn-icon" title="Delete" data-b-del="${esc(p.id)}"><i class="ri-delete-bin-line"></i></button>
                </div>
            </div>`).join('');

        list.querySelectorAll('[data-b-edit]').forEach(b => b.addEventListener('click', () => {
            const post = state.posts.find(x => x.id === b.dataset.bEdit);
            if (post) openEditor(post);
        }));
        list.querySelectorAll('[data-b-toggle]').forEach(b => b.addEventListener('click', async () => {
            try {
                await api(`/api/admin/blog/${b.dataset.bToggle}/toggle-publish`, { method: 'POST' });
                toast('Post status updated.');
                loadPosts();
            } catch (e) { toast(e.message, true); }
        }));
        list.querySelectorAll('[data-b-dup]').forEach(b => b.addEventListener('click', async () => {
            try {
                await api(`/api/admin/blog/${b.dataset.bDup}/duplicate`, { method: 'POST' });
                toast('Draft copy created.');
                loadPosts();
            } catch (e) { toast(e.message, true); }
        }));
        list.querySelectorAll('[data-b-del]').forEach(b => b.addEventListener('click', async () => {
            if (!confirm('Delete this blog post permanently?')) return;
            try {
                await api(`/api/admin/blog/${b.dataset.bDel}`, { method: 'DELETE' });
                toast('Post deleted.');
                loadPosts();
            } catch (e) { toast(e.message, true); }
        }));
    }

    document.querySelectorAll('[data-b-filter]').forEach(btn => {
        btn.addEventListener('click', () => {
            state.postFilter = btn.dataset.bFilter;
            document.querySelectorAll('[data-b-filter]').forEach(b => b.classList.toggle('is-active', b === btn));
            renderPostList();
        });
    });
    $('blogSearch')?.addEventListener('input', renderPostList);

    // Editor helpers
    function renderTags() {
        const box = $('edTagsList');
        if (!box) return;
        box.innerHTML = state.tags.map((t, i) => `
            <span class="tag-item">${esc(t)}<button type="button" data-rm-tag="${i}" aria-label="Remove tag">&times;</button></span>
        `).join('');
        box.querySelectorAll('[data-rm-tag]').forEach(btn => {
            btn.addEventListener('click', () => {
                state.tags.splice(Number(btn.dataset.rmTag), 1);
                renderTags();
            });
        });
    }

    function updateEditorMeta() {
        const html = $('edBody').innerHTML || '';
        const text = ($('edBody').innerText || '').trim();
        const words = text ? text.split(/\s+/).length : 0;
        const mins = Math.max(1, Math.ceil(words / 200));
        $('edWordCount').textContent = `${words} word${words === 1 ? '' : 's'} · ${mins} min read`;

        const title = ($('edSeoTitle').value || $('edTitle').value || 'Untitled Post').trim();
        const desc = ($('edSeoDesc').value || $('edExcerpt').value || 'Short description shown in Google search results...').trim();
        const slug = ($('edSlug').value || slugify($('edTitle').value) || 'your-post-slug').trim();

        $('seoTitleCount').textContent = `${($('edSeoTitle').value || '').length}/60`;
        $('seoDescCount').textContent = `${($('edSeoDesc').value || '').length}/160`;
        $('serpTitle').textContent = title;
        $('serpUrl').textContent = `rajan-poudel.com.np/blog/${slug}`;
        $('serpDesc').textContent = desc.slice(0, 165);
    }

    function updateCoverPreview() {
        const url = ($('edCover').value || '').trim();
        const prev = $('edCoverPreview');
        if (url) {
            prev.innerHTML = `<img src="${esc(url)}" alt="Cover preview" onerror="this.parentElement.textContent='Invalid image URL'">`;
        } else {
            prev.textContent = 'No cover image selected';
        }
    }

    let slugManual = false;
    function openEditor(post) {
        state.editingPostId = post ? post.id : null;
        slugManual = Boolean(post && post.slug);
        $('blogListView').classList.add('hidden');
        $('blogEditorView').classList.remove('hidden');

        $('edTitle').value = post ? post.title || '' : '';
        $('edSlug').value = post ? post.slug || '' : '';
        $('edExcerpt').value = post ? post.excerpt || '' : '';
        $('edBody').innerHTML = post ? post.content_html || '' : '';
        $('edCover').value = post ? post.cover_image || '' : '';
        $('edCategory').value = post ? post.category || 'Engineering' : 'Engineering';
        $('edFeatured').checked = Boolean(post && post.featured);
        $('edSeoTitle').value = post ? post.seo_title || '' : '';
        $('edSeoDesc').value = post ? post.seo_description || '' : '';
        $('edFocusKw').value = post ? post.focus_keyword || '' : '';
        $('edPubDate').value = post && post.published_at ? String(post.published_at).slice(0, 10) : '';
        state.tags = post && Array.isArray(post.tags) ? [...post.tags] : [];

        renderTags();
        updateCoverPreview();
        updateEditorMeta();
        $('edTitle').focus();
    }

    function closeEditor() {
        $('blogEditorView').classList.add('hidden');
        $('blogListView').classList.remove('hidden');
        loadPosts();
    }

    $('btnNewPost')?.addEventListener('click', () => openEditor(null));
    $('btnBackToPosts')?.addEventListener('click', closeEditor);
    $('edDefaultCover')?.addEventListener('click', () => {
        $('edCover').value = '/static/img/blog-default.jpg';
        updateCoverPreview();
    });

    $('edTitle')?.addEventListener('input', () => {
        if (!slugManual) $('edSlug').value = slugify($('edTitle').value);
        updateEditorMeta();
    });
    $('edSlug')?.addEventListener('input', () => { slugManual = true; updateEditorMeta(); });
    $('edExcerpt')?.addEventListener('input', updateEditorMeta);
    $('edSeoTitle')?.addEventListener('input', updateEditorMeta);
    $('edSeoDesc')?.addEventListener('input', updateEditorMeta);
    $('edCover')?.addEventListener('input', updateCoverPreview);
    $('edBody')?.addEventListener('input', updateEditorMeta);

    $('edTagInput')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault();
            const val = e.target.value.replace(',', '').trim();
            if (val && !state.tags.includes(val) && state.tags.length < 10) {
                state.tags.push(val);
                renderTags();
            }
            e.target.value = '';
        }
    });

    // Rich editor toolbar actions
    document.querySelectorAll('[data-cmd]').forEach(btn => {
        btn.addEventListener('click', () => {
            $('edBody').focus();
            const cmd = btn.dataset.cmd;
            const val = btn.dataset.val || null;
            if (cmd === 'createLink') {
                const url = prompt('Enter link URL (https://...):', 'https://');
                if (url) document.execCommand('createLink', false, url);
            } else if (cmd === 'insertImage') {
                const url = prompt('Enter image URL (https://... or /static/img/...):');
                if (url) document.execCommand('insertImage', false, url);
            } else if (cmd === 'codeBlock') {
                document.execCommand('formatBlock', false, 'PRE');
            } else if (cmd === 'inlineCode') {
                const sel = window.getSelection();
                if (sel && sel.toString()) {
                    document.execCommand('insertHTML', false, `<code>${esc(sel.toString())}</code>`);
                }
            } else {
                document.execCommand(cmd, false, val);
            }
            updateEditorMeta();
        });
    });

    async function savePost(targetStatus) {
        const title = $('edTitle').value.trim();
        if (title.length < 2) {
            toast('Please enter a post title first.', true);
            $('edTitle').focus();
            return;
        }
        const payload = {
            title,
            slug: $('edSlug').value.trim() || slugify(title),
            excerpt: $('edExcerpt').value.trim(),
            content_html: $('edBody').innerHTML,
            cover_image: $('edCover').value.trim(),
            category: $('edCategory').value.trim() || 'Engineering',
            tags: state.tags,
            status: targetStatus,
            featured: $('edFeatured').checked,
            seo_title: $('edSeoTitle').value.trim(),
            seo_description: $('edSeoDesc').value.trim(),
            focus_keyword: $('edFocusKw').value.trim(),
            published_at: $('edPubDate').value ? `${$('edPubDate').value}T09:00:00+00:00` : '',
        };

        $('btnSaveDraft').disabled = true;
        $('btnPublish').disabled = true;
        try {
            const url = state.editingPostId ? `/api/admin/blog/${state.editingPostId}` : '/api/admin/blog';
            const method = state.editingPostId ? 'PUT' : 'POST';
            const data = await api(url, { method, body: JSON.stringify(payload) });
            state.editingPostId = data.post.id;
            $('edSlug').value = data.post.slug;
            updateEditorMeta();
            toast(targetStatus === 'published' ? 'Post published live!' : 'Draft saved.');
        } catch (err) {
            toast(err.message, true);
        } finally {
            $('btnSaveDraft').disabled = false;
            $('btnPublish').disabled = false;
        }
    }

    $('btnSaveDraft')?.addEventListener('click', () => savePost('draft'));
    $('btnPublish')?.addEventListener('click', () => savePost('published'));
    $('btnPreviewPost')?.addEventListener('click', () => {
        const slug = $('edSlug').value.trim();
        if (!state.editingPostId || !slug) return toast('Save draft first to preview live.', true);
        window.open(`/blog/${encodeURIComponent(slug)}?preview=1`, '_blank');
    });

    // Ctrl+S shortcut inside editor
    document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's' && state.activeTab === 'blog' && !$('blogEditorView').classList.contains('hidden')) {
            e.preventDefault();
            savePost('draft');
        }
    });

    // =========================================================================
    // Testimonials & QR
    // =========================================================================
    function initQR() {
        const qrApi = 'https://api.qrserver.com/v1/create-qr-code/?size=420x420&margin=12&data=' + encodeURIComponent(state.submitUrl);
        if ($('adminQrImg') && !$('adminQrImg').src) $('adminQrImg').src = qrApi;
        if ($('adminQrUrl')) $('adminQrUrl').value = state.submitUrl;
        if ($('adminQrDownload')) $('adminQrDownload').href = qrApi;
    }

    $('adminQrCopy')?.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(state.submitUrl);
            toast('Testimonial link copied!');
        } catch {
            $('adminQrUrl')?.select();
            document.execCommand('copy');
            toast('Copied!');
        }
    });

    async function loadTestimonials() {
        try {
            const data = await api('/api/admin/testimonials');
            state.testimonials = data.testimonials || [];
            renderTestimonials();
        } catch (err) { toast(err.message, true); }
    }

    function renderTestimonials() {
        const items = state.testimonials.filter(t => state.tFilter === 'all' || t.status === state.tFilter);
        const list = $('testimonialsList');
        if (!items.length) {
            list.innerHTML = `<div class="empty-msg">No ${state.tFilter === 'all' ? '' : state.tFilter + ' '}testimonials yet.</div>`;
            return;
        }
        list.innerHTML = items.map(t => `
            <div class="list-row" style="align-items:flex-start;">
                <div class="list-row-main">
                    <div class="list-row-title">
                        ${esc(t.name)}
                        <span style="color:var(--amber);font-size:13px;">${'★'.repeat(t.rating || 5)}</span>
                        <span class="pill pill-${esc(t.status)}">${esc(t.status)}</span>
                    </div>
                    <div class="list-row-meta">${esc(t.role || t.relationship || '')} &middot; ${fmtDate(t.created_at)}</div>
                    <p style="margin-top:8px;font-size:14px;color:#e0e0ec;line-height:1.55;">&ldquo;${esc(t.quote)}&rdquo;</p>
                </div>
                <div class="list-row-actions">
                    ${t.status !== 'approved' ? `<button type="button" class="btn btn-mint btn-sm" data-t-set="approved" data-t-id="${esc(t.id)}">Approve</button>` : ''}
                    ${t.status !== 'hidden' ? `<button type="button" class="btn btn-ghost btn-sm" data-t-set="hidden" data-t-id="${esc(t.id)}">Hide</button>` : ''}
                    <button type="button" class="btn btn-danger btn-sm btn-icon" data-t-del="${esc(t.id)}" title="Delete"><i class="ri-delete-bin-line"></i></button>
                </div>
            </div>`).join('');

        list.querySelectorAll('[data-t-set]').forEach(b => b.addEventListener('click', async () => {
            try {
                await api(`/api/admin/testimonials/${b.dataset.tId}`, { method: 'PATCH', body: JSON.stringify({ status: b.dataset.tSet }) });
                toast(`Testimonial ${b.dataset.tSet}.`);
                loadTestimonials();
            } catch (e) { toast(e.message, true); }
        }));
        list.querySelectorAll('[data-t-del]').forEach(b => b.addEventListener('click', async () => {
            if (!confirm('Delete this testimonial?')) return;
            try {
                await api(`/api/admin/testimonials/${b.dataset.tDel}`, { method: 'DELETE' });
                toast('Testimonial deleted.');
                loadTestimonials();
            } catch (e) { toast(e.message, true); }
        }));
    }

    document.querySelectorAll('[data-t-filter]').forEach(b => {
        b.addEventListener('click', () => {
            state.tFilter = b.dataset.tFilter;
            document.querySelectorAll('[data-t-filter]').forEach(x => x.classList.toggle('is-active', x === b));
            renderTestimonials();
        });
    });

    // Add testimonial modal
    $('btnOpenAddT')?.addEventListener('click', () => $('addTModal').classList.add('is-open'));
    $('addTModal')?.addEventListener('click', (e) => {
        if (e.target === $('addTModal') || e.target.closest('[data-close-modal]')) $('addTModal').classList.remove('is-open');
    });
    $('addTForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const f = e.target;
        try {
            await api('/api/admin/testimonials', {
                method: 'POST',
                body: JSON.stringify({
                    name: f.name.value.trim(),
                    role: f.role.value.trim(),
                    relationship: f.relationship.value,
                    rating: Number(f.rating.value),
                    quote: f.quote.value.trim(),
                    status: 'approved',
                }),
            });
            f.reset();
            $('addTModal').classList.remove('is-open');
            toast('Testimonial added and approved!');
            state.tFilter = 'all';
            loadTestimonials();
        } catch (err) { toast(err.message, true); }
    });

    // =========================================================================
    // Messages
    // =========================================================================
    async function loadContacts() {
        try {
            const data = await api('/api/admin/contacts');
            state.contacts = data.contacts || [];
            renderContacts();
        } catch (err) { toast(err.message, true); }
    }

    function renderContacts() {
        const items = state.contacts.filter(c => state.cFilter === 'all' || c.status === state.cFilter);
        const list = $('contactsList');
        if (!items.length) {
            list.innerHTML = '<div class="empty-msg">No messages here yet.</div>';
            return;
        }
        list.innerHTML = items.map(c => `
            <div class="list-row" style="align-items:flex-start;">
                <div class="list-row-main">
                    <div class="list-row-title">
                        ${esc(c.name)}
                        <span class="pill pill-${esc(c.status)}">${esc(c.status)}</span>
                    </div>
                    <div class="list-row-meta">${esc(c.email)} &middot; ${esc(c.topic || 'General')} &middot; ${fmtDate(c.created_at)}</div>
                    <p style="margin-top:8px;font-size:14px;color:#e0e0ec;line-height:1.55;white-space:pre-line;">${esc(c.message)}</p>
                </div>
                <div class="list-row-actions">
                    <a class="btn btn-primary btn-sm" href="mailto:${encodeURIComponent(c.email)}?subject=${encodeURIComponent('Re: ' + (c.topic || 'Your inquiry'))}"><i class="ri-reply-line"></i> Reply</a>
                    ${c.status === 'unread' ? `<button type="button" class="btn btn-ghost btn-sm" data-c-read="${esc(c.id)}">Mark Read</button>` : ''}
                    <button type="button" class="btn btn-danger btn-sm btn-icon" data-c-del="${esc(c.id)}" title="Delete"><i class="ri-delete-bin-line"></i></button>
                </div>
            </div>`).join('');

        list.querySelectorAll('[data-c-read]').forEach(b => b.addEventListener('click', async () => {
            try {
                await api(`/api/admin/contacts/${b.dataset.cRead}`, { method: 'PATCH', body: JSON.stringify({ status: 'read' }) });
                toast('Marked as read.');
                loadContacts();
            } catch (e) { toast(e.message, true); }
        }));
        list.querySelectorAll('[data-c-del]').forEach(b => b.addEventListener('click', async () => {
            if (!confirm('Delete this message?')) return;
            try {
                await api(`/api/admin/contacts/${b.dataset.cDel}`, { method: 'DELETE' });
                toast('Message deleted.');
                loadContacts();
            } catch (e) { toast(e.message, true); }
        }));
    }

    document.querySelectorAll('[data-c-filter]').forEach(b => {
        b.addEventListener('click', () => {
            state.cFilter = b.dataset.cFilter;
            document.querySelectorAll('[data-c-filter]').forEach(x => x.classList.toggle('is-active', x === b));
            renderContacts();
        });
    });

    // =========================================================================
    // Personal Tools (GreatDoctor, Habits, Finance — simplified & clean)
    // =========================================================================
    async function loadGreatDoctor() {
        try {
            const data = await api('/api/admin/greatdoctor/lessons');
            const lessons = data.lessons || [];
            const s = data.stats || {};
            $('gdStats').textContent = `${s.total ?? s.total_sent ?? 0} sent · ${s.unread || 0} unread`;
            $('gdList').innerHTML = lessons.length
                ? lessons.slice(0, 20).map(l => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(l.name)} ${l.read ? '<span class="pill pill-read">Read</span>' : '<span class="pill pill-unread">Unread</span>'}</div>
                            <div class="list-row-meta">${esc(l.category || 'Medicine')} &middot; ${fmtDate(l.sent_at)}</div>
                        </div>
                        <div class="list-row-actions">
                            ${!l.read ? `<button type="button" class="btn btn-mint btn-sm" data-gd-read="${esc(l.id)}">Mark Read</button>` : ''}
                        </div>
                    </div>`).join('')
                : '<div class="empty-msg">No daily lessons yet.</div>';
            $('gdList').querySelectorAll('[data-gd-read]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/greatdoctor/lessons/${b.dataset.gdRead}/read`, { method: 'POST' });
                    toast('Lesson marked read.');
                    loadGreatDoctor();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (err) { toast(err.message, true); }
    }

    $('btnGdSendNow')?.addEventListener('click', async () => {
        try {
            await api('/api/admin/greatdoctor/send-now', { method: 'POST' });
            toast('Daily lesson dispatched!');
            loadGreatDoctor();
        } catch (e) { toast(e.message, true); }
    });

    async function loadHabits() {
        try {
            const data = await api('/api/admin/habits');
            const h = data.habit || {};
            $('habitName').textContent = h.name || 'Habit Tracker';
            const logs = h.logs || [];
            $('habitLogs').innerHTML = logs.length
                ? logs.slice(0, 15).map(l => `
                    <div class="list-row">
                        <div>
                            <div class="list-row-title">${fmtDate(l.timestamp)}</div>
                            <div class="list-row-meta">${esc(l.note || 'Logged reset')}</div>
                        </div>
                        <button type="button" class="btn btn-danger btn-sm btn-icon" data-h-del="${esc(l.id)}"><i class="ri-delete-bin-line"></i></button>
                    </div>`).join('')
                : '<div class="empty-msg">No habit logs yet.</div>';
            $('habitLogs').querySelectorAll('[data-h-del]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/habits/logs/${b.dataset.hDel}`, { method: 'DELETE' });
                    toast('Entry removed.');
                    loadHabits();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (e) { toast(e.message, true); }
    }

    $('btnLogHabit')?.addEventListener('click', async () => {
        const note = $('habitNote').value.trim();
        try {
            await api('/api/admin/habits/logs', { method: 'POST', body: JSON.stringify({ timestamp: new Date().toISOString(), note }) });
            $('habitNote').value = '';
            toast('Logged.');
            loadHabits();
        } catch (e) { toast(e.message, true); }
    });

    async function loadFinance() {
        try {
            const data = await api('/api/admin/finance');
            const f = data.finance || {};
            const st = f.stats || {};
            $('finTotal').textContent = `Rs. ${Number(st.totalSpent || st.totalAmount || 0).toLocaleString()}`;
            $('finCount').textContent = `${st.totalEntries || 0} entries`;
            const entries = f.entries || [];
            $('finList').innerHTML = entries.length
                ? entries.slice(0, 25).map(e => `
                    <div class="list-row">
                        <div>
                            <div class="list-row-title">${esc(e.description || 'Expense')} &middot; Rs. ${Number(e.amount || 0).toLocaleString()}</div>
                            <div class="list-row-meta">${esc(e.bsDate || e.date || '')}</div>
                        </div>
                        <button type="button" class="btn btn-danger btn-sm btn-icon" data-f-del="${esc(e.id)}"><i class="ri-delete-bin-line"></i></button>
                    </div>`).join('')
                : '<div class="empty-msg">No expenses recorded.</div>';
            $('finList').querySelectorAll('[data-f-del]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/finance/entries/${b.dataset.fDel}`, { method: 'DELETE' });
                    toast('Expense deleted.');
                    loadFinance();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (e) { toast(e.message, true); }
    }

    $('finImportForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = $('finNotesText').value.trim();
        if (!text) return;
        try {
            const r = await api('/api/admin/finance/sync-notes', { method: 'POST', body: JSON.stringify({ text }) });
            $('finNotesText').value = '';
            toast(`Imported ${r.insertedCount || 0} new entries.`);
            loadFinance();
        } catch (err) { toast(err.message, true); }
    });

    $('finAddForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const f = e.target;
        try {
            await api('/api/admin/finance/entries', {
                method: 'POST',
                body: JSON.stringify({ bsDate: f.bsDate.value.trim(), description: f.description.value.trim(), amount: Number(f.amount.value) }),
            });
            f.reset();
            toast('Expense added.');
            loadFinance();
        } catch (err) { toast(err.message, true); }
    });

    // Boot
    loadOverview();
})();
