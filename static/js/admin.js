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
        notifications: 'Notifications',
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
        if (tab === 'notifications') loadNotifications();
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
            $('badgeAllNotif').textContent = s.unread_notifications ?? 0;
            $('badgeAllNotif').classList.toggle('hidden', !(s.unread_notifications > 0));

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

        // Load Nepali Date + Hamro Patro + IPOs
        loadDashboardWidgets(false);

        // Load compact Collective Spending preview on Overview
        try {
            const fd = await api('/api/admin/finance');
            const f = fd.finance || {};
            const st = f.stats || {};
            $('ovFinTotal').textContent = `Rs. ${Number(st.totalSpent || 0).toLocaleString()}`;
            $('ovFinMonth').textContent = st.currentMonthLabel
                ? `${st.currentMonthLabel}: Rs. ${Number(st.currentMonthTotal || 0).toLocaleString()}`
                : 'No entries logged yet';
            const badge = $('ovFoodBadge');
            if (f.foodAlert) {
                badge.textContent = `${f.foodAlert.monthUnhealthyDays || 0}d unhealthy`;
                badge.className = 'pill pill-pending';
            } else {
                badge.textContent = 'Clean eating';
                badge.className = 'pill pill-approved';
            }
            renderSpendingBars($('ovMiniChart'), (f.monthly || []).slice(-6), 'shortLabel');
        } catch {}
    }

    async function loadDashboardWidgets(refresh = false) {
        try {
            const w = await api('/api/admin/dashboard-widgets' + (refresh ? '?refresh=1' : ''));
            const cal = w.calendar || {};
            $('wDateNp').textContent = cal.nepali_date_np || cal.nepali_date_en || 'Hamro Patro Calendar';
            const enParts = [cal.nepali_date_en, cal.english_date, cal.npt_time ? cal.npt_time + ' NPT' : ''].filter(Boolean);
            $('wDateEn').textContent = enParts.join(' · ') || 'Nepal Time';
            $('wTithi').textContent = [cal.tithi, cal.event_en || cal.event_np].filter(Boolean).join(' · ');
            if (refresh && $('hamroPatroFrame')) {
                $('hamroPatroFrame').src = 'https://www.hamropatro.com/widgets/calender-medium.php?t=' + Date.now();
            }
            const ipos = w.ipos || [];
            $('ovIpoCount').textContent = ipos.length;
            $('wIpos').innerHTML = ipos.length
                ? ipos.slice(0, 5).map(i => `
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

    $('btnRefreshWidgets')?.addEventListener('click', () => loadDashboardWidgets(true));

    // Universal copy-input helper
    document.addEventListener('click', async (e) => {
        const btn = e.target.closest('[data-copy-input]');
        if (!btn) return;
        const inp = $(btn.dataset.copyInput);
        if (!inp) return;
        try {
            await navigator.clipboard.writeText(inp.value);
            toast('Copied to clipboard!');
        } catch {
            inp.select();
            document.execCommand('copy');
            toast('Copied!');
        }
    });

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
    // Personal Tools: GreatDoctor (Inbox, Settings, Topic Bank, Recycle Bin)
    // =========================================================================
    function switchGdSub(sub) {
        document.querySelectorAll('[data-gd-sub]').forEach(b => b.classList.toggle('is-active', b.dataset.gdSub === sub));
        document.querySelectorAll('.gd-sub-panel').forEach(p => p.classList.toggle('hidden', p.id !== 'gdSub-' + sub));
        if (sub === 'inbox') loadGreatDoctor();
        if (sub === 'settings') loadGdSettings();
        if (sub === 'topics') loadGdTopics();
        if (sub === 'bin') loadGdBin();
    }
    document.querySelectorAll('[data-gd-sub]').forEach(b => b.addEventListener('click', () => switchGdSub(b.dataset.gdSub)));

    async function loadGreatDoctor() {
        try {
            const data = await api('/api/admin/greatdoctor/lessons');
            const lessons = data.lessons || [];
            const s = data.stats || {};
            $('gdStats').textContent = `${s.total ?? 0} total · ${s.unread ?? 0} unread · ${s.topic_count ?? 0} topics`;
            $('gdList').innerHTML = lessons.length
                ? lessons.map(l => {
                    const vUrl = l.video_info && l.video_info.url ? l.video_info.url : '';
                    return `
                    <div class="list-row" style="align-items:flex-start;">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(l.name)} ${l.read ? '<span class="pill pill-read">Read</span>' : '<span class="pill pill-unread">Unread</span>'}</div>
                            <div class="list-row-meta">${esc(l.category || 'Medicine')} &middot; ${fmtDate(l.sent_at)}</div>
                        </div>
                        <div class="list-row-actions">
                            ${vUrl ? `<a class="btn btn-ghost btn-sm" href="${esc(vUrl)}" target="_blank" rel="noopener"><i class="ri-youtube-line"></i> Video</a>` : ''}
                            ${!l.read ? `<button type="button" class="btn btn-mint btn-sm" data-gd-read="${esc(l.id)}">Read</button>` : ''}
                            <button type="button" class="btn btn-ghost btn-sm" data-gd-resend="${esc(l.id)}" title="Resend email"><i class="ri-mail-send-line"></i></button>
                            <button type="button" class="btn btn-danger btn-sm btn-icon" data-gd-trash="${esc(l.id)}" title="Move to recycle bin"><i class="ri-delete-bin-line"></i></button>
                        </div>
                    </div>`;
                }).join('')
                : '<div class="empty-msg">No daily lessons yet. Click <strong>Send Lesson Now</strong> to generate your first one.</div>';

            $('gdList').querySelectorAll('[data-gd-read]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/greatdoctor/lessons/${b.dataset.gdRead}/read`, { method: 'POST' });
                    toast('Lesson marked read.');
                    loadGreatDoctor();
                } catch (e) { toast(e.message, true); }
            }));
            $('gdList').querySelectorAll('[data-gd-resend]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/greatdoctor/lessons/${b.dataset.gdResend}/resend`, { method: 'POST' });
                    toast('Lesson email resent!');
                } catch (e) { toast(e.message, true); }
            }));
            $('gdList').querySelectorAll('[data-gd-trash]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/greatdoctor/lessons/${b.dataset.gdTrash}/trash`, { method: 'POST' });
                    toast('Moved to recycle bin.');
                    loadGreatDoctor();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (err) { toast(err.message, true); }
    }

    $('btnGdMarkAll')?.addEventListener('click', async () => {
        try {
            await api('/api/admin/greatdoctor/lessons/mark-all-read', { method: 'POST' });
            toast('All lessons marked read.');
            loadGreatDoctor();
        } catch (e) { toast(e.message, true); }
    });

    $('btnGdSendNow')?.addEventListener('click', async () => {
        $('btnGdSendNow').disabled = true;
        try {
            const r = await api('/api/admin/greatdoctor/send-now', { method: 'POST' });
            toast(r.email_sent ? `Sent: ${r.topic}` : `Logged: ${r.topic}${r.email_error ? ' (' + r.email_error + ')' : ''}`);
            loadGreatDoctor();
        } catch (e) { toast(e.message, true); }
        finally { $('btnGdSendNow').disabled = false; }
    });

    async function loadGdSettings() {
        try {
            const data = await api('/api/admin/greatdoctor/settings');
            const s = data.settings || {};
            $('gdSendDaily').checked = s.send_daily !== false;
            $('gdToEmail').value = s.to_email || '';
            $('gdHour').value = s.send_hour ?? 7;
            $('gdMinute').value = s.send_minute ?? 0;
        } catch (e) { toast(e.message, true); }
    }

    $('gdSettingsForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
            await api('/api/admin/greatdoctor/settings', {
                method: 'PUT',
                body: JSON.stringify({
                    send_daily: $('gdSendDaily').checked,
                    to_email: $('gdToEmail').value.trim(),
                    send_hour: Number($('gdHour').value),
                    send_minute: Number($('gdMinute').value),
                }),
            });
            toast('GreatDoctor settings saved!');
        } catch (err) { toast(err.message, true); }
    });

    let gdTopicsCache = [];
    async function loadGdTopics() {
        try {
            const data = await api('/api/admin/greatdoctor/topics');
            gdTopicsCache = data.topics || [];
            $('gdTopicsCount').textContent = gdTopicsCache.length;
            $('gdTopicsList').innerHTML = gdTopicsCache.length
                ? gdTopicsCache.map(t => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(t.name)}</div>
                            <div class="list-row-meta">${esc(t.category)} &middot; Query: ${esc(t.query)}</div>
                        </div>
                        <div class="list-row-actions">
                            <button type="button" class="btn btn-ghost btn-sm" data-gt-edit="${esc(t.id)}">Edit</button>
                            <button type="button" class="btn btn-danger btn-sm btn-icon" data-gt-del="${esc(t.id)}"><i class="ri-delete-bin-line"></i></button>
                        </div>
                    </div>`).join('')
                : '<div class="empty-msg">No topics yet.</div>';

            $('gdTopicsList').querySelectorAll('[data-gt-edit]').forEach(b => b.addEventListener('click', () => {
                const t = gdTopicsCache.find(x => x.id === b.dataset.gtEdit);
                if (!t) return;
                $('gdTopicEditId').value = t.id;
                $('gdTopicName').value = t.name;
                $('gdTopicCat').value = t.category;
                $('gdTopicQuery').value = t.query;
                $('gdTopicFormTitle').textContent = 'Edit Topic';
                $('gdTopicCancelBtn').classList.remove('hidden');
            }));
            $('gdTopicsList').querySelectorAll('[data-gt-del]').forEach(b => b.addEventListener('click', async () => {
                if (!confirm('Delete this topic?')) return;
                try {
                    await api(`/api/admin/greatdoctor/topics/${b.dataset.gtDel}`, { method: 'DELETE' });
                    toast('Topic deleted.');
                    loadGdTopics();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (e) { toast(e.message, true); }
    }

    $('gdTopicCancelBtn')?.addEventListener('click', () => {
        $('gdTopicForm').reset();
        $('gdTopicEditId').value = '';
        $('gdTopicFormTitle').textContent = 'Add Topic';
        $('gdTopicCancelBtn').classList.add('hidden');
    });

    $('gdTopicForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const editId = $('gdTopicEditId').value.trim();
        const payload = {
            name: $('gdTopicName').value.trim(),
            category: $('gdTopicCat').value.trim(),
            query: $('gdTopicQuery').value.trim(),
        };
        try {
            if (editId) {
                await api(`/api/admin/greatdoctor/topics/${editId}`, { method: 'PUT', body: JSON.stringify(payload) });
                toast('Topic updated!');
            } else {
                await api('/api/admin/greatdoctor/topics', { method: 'POST', body: JSON.stringify(payload) });
                toast('Topic added!');
            }
            $('gdTopicCancelBtn').click();
            loadGdTopics();
        } catch (err) { toast(err.message, true); }
    });

    async function loadGdBin() {
        try {
            const data = await api('/api/admin/greatdoctor/recycle-bin');
            const items = data.items || [];
            $('gdBinList').innerHTML = items.length
                ? items.map(i => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">${esc(i.name)}</div>
                            <div class="list-row-meta">${esc(i.category)} &middot; Deleted ${fmtDate(i.deleted_at)}</div>
                        </div>
                        <div class="list-row-actions">
                            <button type="button" class="btn btn-mint btn-sm" data-gb-res="${esc(i.id)}">Restore</button>
                            <button type="button" class="btn btn-danger btn-sm" data-gb-del="${esc(i.id)}">Delete Forever</button>
                        </div>
                    </div>`).join('')
                : '<div class="empty-msg">Recycle bin is empty.</div>';

            $('gdBinList').querySelectorAll('[data-gb-res]').forEach(b => b.addEventListener('click', async () => {
                try {
                    await api(`/api/admin/greatdoctor/recycle-bin/${b.dataset.gbRes}/restore`, { method: 'POST' });
                    toast('Lesson restored.');
                    loadGdBin();
                } catch (e) { toast(e.message, true); }
            }));
            $('gdBinList').querySelectorAll('[data-gb-del]').forEach(b => b.addEventListener('click', async () => {
                if (!confirm('Permanently delete this lesson?')) return;
                try {
                    await api(`/api/admin/greatdoctor/recycle-bin/${b.dataset.gbDel}`, { method: 'DELETE' });
                    toast('Deleted permanently.');
                    loadGdBin();
                } catch (e) { toast(e.message, true); }
            }));
        } catch (e) { toast(e.message, true); }
    }

    // =========================================================================
    // Habits (iPhone XR Scriptable Sync, Streak, Milestones, Settings)
    // =========================================================================
    function fmtDuration(ms) {
        const s = Math.max(0, Math.floor((ms || 0) / 1000));
        const d = Math.floor(s / 86400);
        const h = Math.floor((s % 86400) / 3600);
        const m = Math.floor((s % 3600) / 60);
        if (d > 0) return `${d}d ${h}h`;
        if (h > 0) return `${h}h ${m}m`;
        return `${m}m`;
    }

    function toLocalDatetimeInput(iso) {
        if (!iso) return '';
        const d = new Date(iso);
        if (isNaN(d)) return '';
        const pad = (n) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function renderHabit(h, syncUrl) {
        const st = h.stats || {};
        $('habitName').textContent = h.name || 'Clean Streak';
        $('habitStreak').textContent = fmtDuration(st.currentStreakMs);
        $('habitLongest').textContent = fmtDuration(st.longestStreakMs);
        $('habitAvg').textContent = fmtDuration(st.avgStreakMs);
        $('habitCounts').textContent = `${st.totalCount || 0} / ${st.todayCount || 0}`;
        $('habitSetName').value = h.name || '';
        $('habitSetStart').value = toLocalDatetimeInput(h.startedAt);
        if (syncUrl) $('habitSyncUrl').value = syncUrl;
        if (h.syncToken) $('habitSyncToken').value = h.syncToken;
        $('habitLastSynced').textContent = h.lastSyncedAt ? `Synced ${fmtDate(h.lastSyncedAt)}` : 'Never synced';

        const milestones = st.milestones || [];
        $('habitMilestones').innerHTML = milestones.length
            ? milestones.slice(0, 6).map(m => `
                <div class="milestone-row">
                    <div class="milestone-head">
                        <span>${esc(m.label)} ${m.achieved ? '✓' : ''}</span>
                        <span style="color:var(--mint);">${m.percent}%</span>
                    </div>
                    <div class="milestone-track"><div class="milestone-fill" style="width:${m.percent}%;"></div></div>
                </div>`).join('')
            : '<div class="empty-msg">No milestones yet.</div>';

        const logs = [...(h.history || h.logs || [])].reverse();
        $('habitLogs').innerHTML = logs.length
            ? logs.slice(0, 25).map(l => `
                <div class="list-row">
                    <div>
                        <div class="list-row-title">${fmtDate(l.timestamp)} <span class="pill pill-purple">${fmtDuration(l.durationMs)}</span></div>
                        <div class="list-row-meta">${esc(l.note || 'Logged reset')}</div>
                    </div>
                    <button type="button" class="btn btn-danger btn-sm btn-icon" data-h-del="${esc(l.id)}"><i class="ri-delete-bin-line"></i></button>
                </div>`).join('')
            : '<div class="empty-msg">No habit logs yet.</div>';

        $('habitLogs').querySelectorAll('[data-h-del]').forEach(b => b.addEventListener('click', async () => {
            try {
                const res = await api(`/api/admin/habits/logs/${b.dataset.hDel}`, { method: 'DELETE' });
                toast('Entry removed.');
                renderHabit(res.habit);
            } catch (e) { toast(e.message, true); }
        }));
    }

    async function loadHabits() {
        try {
            const data = await api('/api/admin/habits');
            renderHabit(data.habit || {}, data.syncUrl);
        } catch (e) { toast(e.message, true); }
    }

    $('btnResetNow')?.addEventListener('click', async () => {
        if (!confirm('Reset streak right now?')) return;
        try {
            const r = await api('/api/admin/habits/logs', {
                method: 'POST',
                body: JSON.stringify({ timestamp: new Date().toISOString(), note: $('habitNote').value.trim() }),
            });
            $('habitNote').value = '';
            toast('Streak reset logged.');
            renderHabit(r.habit);
        } catch (e) { toast(e.message, true); }
    });

    $('btnLogHabit')?.addEventListener('click', async () => {
        const rawDt = $('habitLogDate').value;
        const ts = rawDt ? new Date(rawDt).toISOString() : new Date().toISOString();
        try {
            const r = await api('/api/admin/habits/logs', {
                method: 'POST',
                body: JSON.stringify({ timestamp: ts, note: $('habitNote').value.trim() }),
            });
            $('habitNote').value = '';
            $('habitLogDate').value = '';
            toast('Entry logged.');
            renderHabit(r.habit);
        } catch (e) { toast(e.message, true); }
    });

    $('habitSettingsForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const rawStart = $('habitSetStart').value;
        try {
            const r = await api('/api/admin/habits/settings', {
                method: 'PUT',
                body: JSON.stringify({
                    name: $('habitSetName').value.trim(),
                    startedAt: rawStart ? new Date(rawStart).toISOString() : undefined,
                }),
            });
            toast('Habit settings saved!');
            renderHabit(r.habit);
        } catch (err) { toast(err.message, true); }
    });

    $('btnRotateHabitToken')?.addEventListener('click', async () => {
        if (!confirm('Generate a new sync token? You will need to update X-Habit-Token on your iPhone XR.')) return;
        try {
            const r = await api('/api/admin/habits/rotate-token', { method: 'POST' });
            $('habitSyncToken').value = r.syncToken;
            toast('Sync token rotated!');
        } catch (err) { toast(err.message, true); }
    });

    // =========================================================================
    // Finance (Collective Spending Chart + Eating Habit Alerts + Shortcut Sync)
    // =========================================================================
    let finChartMode = 'monthly';
    let finCache = null;

    function renderSpendingBars(container, rows, labelKey = 'label') {
        if (!container) return;
        if (!rows || !rows.length) {
            container.innerHTML = '<div class="empty-msg" style="width:100%;">No spending data yet. Import Apple Notes or add an expense.</div>';
            return;
        }
        const maxVal = Math.max(...rows.map(r => Number(r.total || 0)), 1);
        container.innerHTML = rows.map(r => {
            const pct = Math.max(4, Math.round((Number(r.total || 0) / maxVal) * 100));
            const rawLbl = String(r[labelKey] || r.label || r.date || '');
            const shortLbl = rawLbl.length > 9 ? rawLbl.slice(-5) : rawLbl;
            return `
                <div class="chart-col" title="${esc(rawLbl)}: Rs. ${Number(r.total || 0).toLocaleString()}">
                    <span class="chart-val">${Math.round(Number(r.total || 0))}</span>
                    <div class="chart-bar" style="height:${pct}%;"></div>
                    <span class="chart-lbl">${esc(shortLbl)}</span>
                </div>`;
        }).join('');
    }

    function renderFinance(f, syncUrl, syncToken) {
        finCache = f;
        const st = f.stats || {};
        $('finTotal').textContent = `Rs. ${Number(st.totalSpent || 0).toLocaleString()}`;
        $('finCurMonthLbl').textContent = st.currentMonthLabel || 'Latest Month';
        $('finCurMonth').textContent = `Rs. ${Number(st.currentMonthTotal || 0).toLocaleString()}`;
        $('finAvgMonth').textContent = `Rs. ${Number(st.avgMonthlySpend || 0).toLocaleString()}`;
        $('finUnhealthy').textContent = `${st.unhealthyMonthCount || 0} (${st.unhealthyMonthDays || 0}d)`;
        $('finCount').textContent = `${st.totalEntries || 0} entries`;
        $('finLastSynced').textContent = f.lastSyncedAt ? `Synced ${fmtDate(f.lastSyncedAt)}` : 'Never synced';

        if (syncUrl) {
            $('finSyncUrl').value = syncUrl;
            $('finAlertUrl').value = syncUrl.replace('/api/finance/sync', '/api/finance/food-alert');
        }
        if (syncToken) $('finSyncToken').value = syncToken;

        const rows = finChartMode === 'daily' ? (f.daily || []).slice(-18) : (f.monthly || []).slice(-12);
        renderSpendingBars($('finChartBars'), rows, finChartMode === 'daily' ? 'date' : 'label');

        const alertBox = $('finFoodAlertBox');
        if (f.foodAlert) {
            alertBox.classList.remove('is-clean');
            $('finAlertTitle').textContent = f.foodAlert.title || 'Eating Habit Alert';
            $('finAlertBody').textContent = f.foodAlert.body || '';
        } else {
            alertBox.classList.add('is-clean');
            $('finAlertTitle').textContent = 'Great eating streak!';
            $('finAlertBody').textContent = 'No unhealthy food items flagged in your latest entries.';
        }

        const top = f.topUnhealthy || [];
        $('finTopUnhealthy').innerHTML = top.map(t => `<span class="pill pill-pending">${esc(t.item)} × ${t.count}</span>`).join('');
        $('finKeywords').value = Array.isArray(f.unhealthyKeywords) ? f.unhealthyKeywords.join(', ') : (f.unhealthyKeywords || '');

        const entries = f.entries || [];
        $('finList').innerHTML = entries.length
            ? entries.slice(0, 40).map(e => `
                <div class="list-row">
                    <div>
                        <div class="list-row-title">
                            ${esc(e.description || 'Expense')} &middot; Rs. ${Number(e.amount || 0).toLocaleString()}
                            ${e.isUnhealthy ? '<span class="pill pill-pending">Unhealthy</span>' : ''}
                        </div>
                        <div class="list-row-meta">${esc(e.bsDate || '')}</div>
                    </div>
                    <button type="button" class="btn btn-danger btn-sm btn-icon" data-f-del="${esc(e.id)}"><i class="ri-delete-bin-line"></i></button>
                </div>`).join('')
            : '<div class="empty-msg">No expenses recorded yet.</div>';

        $('finList').querySelectorAll('[data-f-del]').forEach(b => b.addEventListener('click', async () => {
            try {
                const r = await api(`/api/admin/finance/entries/${b.dataset.fDel}`, { method: 'DELETE' });
                toast('Expense deleted.');
                renderFinance(r.finance);
            } catch (e) { toast(e.message, true); }
        }));
    }

    document.querySelectorAll('[data-fin-chart]').forEach(b => b.addEventListener('click', () => {
        finChartMode = b.dataset.finChart;
        document.querySelectorAll('[data-fin-chart]').forEach(x => x.classList.toggle('is-active', x === b));
        if (finCache) renderFinance(finCache);
    }));

    async function loadFinance() {
        try {
            const data = await api('/api/admin/finance');
            renderFinance(data.finance || {}, data.syncUrl, data.syncToken);
        } catch (e) { toast(e.message, true); }
    }

    $('finKeywordsForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
            const r = await api('/api/admin/finance/settings', {
                method: 'PUT',
                body: JSON.stringify({ unhealthyKeywords: $('finKeywords').value }),
            });
            toast('Eating-habit keywords saved & rechecked!');
            renderFinance(r.finance);
        } catch (err) { toast(err.message, true); }
    });

    $('finImportForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = $('finNotesText').value.trim();
        if (!text) return;
        try {
            const r = await api('/api/admin/finance/sync-notes', { method: 'POST', body: JSON.stringify({ text }) });
            $('finNotesText').value = '';
            toast(`Imported ${r.insertedCount || 0} new entries.`);
            renderFinance(r.finance);
        } catch (err) { toast(err.message, true); }
    });

    $('finAddForm')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const f = e.target;
        try {
            const r = await api('/api/admin/finance/entries', {
                method: 'POST',
                body: JSON.stringify({ bsDate: f.bsDate.value.trim(), description: f.description.value.trim(), amount: Number(f.amount.value) }),
            });
            f.reset();
            toast('Expense added.');
            renderFinance(r.finance);
        } catch (err) { toast(err.message, true); }
    });

    // =========================================================================
    // Unified Notifications
    // =========================================================================
    async function loadNotifications() {
        try {
            const data = await api('/api/admin/notifications');
            const items = data.notifications || [];
            $('badgeAllNotif').textContent = data.unread_count || 0;
            $('badgeAllNotif').classList.toggle('hidden', !(data.unread_count > 0));
            $('notifList').innerHTML = items.length
                ? items.map(n => `
                    <div class="list-row">
                        <div class="list-row-main">
                            <div class="list-row-title">
                                ${esc(n.title)}
                                <span class="pill ${n.is_read ? 'pill-read' : 'pill-pending'}">${esc(n.type)}</span>
                            </div>
                            <div class="list-row-meta">${esc(n.subtitle || '')} &middot; ${fmtDate(n.created_at)}</div>
                            ${n.preview ? `<p style="font-size:13.5px;color:var(--text-2);margin-top:5px;">${esc(n.preview)}</p>` : ''}
                        </div>
                    </div>`).join('')
                : '<div class="empty-msg">All caught up!</div>';
        } catch (e) { toast(e.message, true); }
    }

    $('btnNotifReadAll')?.addEventListener('click', async () => {
        try {
            await api('/api/admin/notifications/read-all', { method: 'POST' });
            toast('All notifications marked read.');
            loadNotifications();
        } catch (e) { toast(e.message, true); }
    });

    // Boot
    loadOverview();
})();
