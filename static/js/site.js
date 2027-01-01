/* Rajan Poudel — Minimal, fast, zero-dependency portfolio interactions */
(function () {
    'use strict';

    // Sticky header border
    const header = document.getElementById('siteHeader');
    if (header) {
        const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 12);
        onScroll();
        window.addEventListener('scroll', onScroll, { passive: true });
    }

    // Mobile nav toggle
    const navToggle = document.getElementById('navToggle');
    const navLinks = document.getElementById('navLinks');
    if (navToggle && navLinks) {
        const closeNav = () => {
            navLinks.classList.remove('is-open');
            navToggle.classList.remove('is-open');
            navToggle.setAttribute('aria-expanded', 'false');
            document.body.style.overflow = '';
        };
        navToggle.addEventListener('click', () => {
            const open = !navLinks.classList.contains('is-open');
            navLinks.classList.toggle('is-open', open);
            navToggle.classList.toggle('is-open', open);
            navToggle.setAttribute('aria-expanded', String(open));
            document.body.style.overflow = open ? 'hidden' : '';
        });
        navLinks.querySelectorAll('a').forEach(a => a.addEventListener('click', closeNav));
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && navLinks.classList.contains('is-open')) closeNav();
        });
        window.addEventListener('resize', () => {
            if (window.innerWidth > 960 && navLinks.classList.contains('is-open')) closeNav();
        }, { passive: true });
    }

    // Scroll-spy for top navigation active indicator on homepage
    const homeSection = document.querySelector('main #home');
    if (navLinks && homeSection) {
        const normalizePath = (p) => (p || '/').replace(/\/+$/, '') || '/';
        const homePath = normalizePath(window.location.pathname);
        const navAnchors = Array.from(navLinks.querySelectorAll('a[href]'));
        const linkBySection = new Map();

        navAnchors.forEach(a => {
            let url;
            try {
                url = new URL(a.getAttribute('href'), window.location.origin);
            } catch {
                return;
            }
            if (url.origin !== window.location.origin) return;

            const path = normalizePath(url.pathname);
            let targetId = '';
            if (url.hash) {
                targetId = decodeURIComponent(url.hash.slice(1));
            } else if (path === homePath) {
                targetId = 'home';
            } else if (path === '/blog' && document.getElementById('blog')) {
                targetId = 'blog';
            } else if (path === '/contact' && document.getElementById('contact')) {
                targetId = 'contact';
            }

            if (targetId && document.getElementById(targetId) && !linkBySection.has(targetId)) {
                linkBySection.set(targetId, a);
            }
        });

        const trackedSections = Array.from(document.querySelectorAll('main section[id]'))
            .filter(sec => linkBySection.has(sec.id));

        if (trackedSections.length) {
            let activeId = '';
            let lockedId = '';
            let lockTimer = null;
            let ticking = false;

            const setActive = (id) => {
                if (!id || id === activeId || !linkBySection.has(id)) return;
                activeId = id;
                const activeLink = linkBySection.get(id);
                navAnchors.forEach(a => {
                    const isActive = a === activeLink;
                    a.classList.toggle('active', isActive);
                    if (isActive) {
                        a.setAttribute('aria-current', 'location');
                    } else {
                        a.removeAttribute('aria-current');
                    }
                });
            };

            const clearLock = () => {
                lockedId = '';
                if (lockTimer) {
                    clearTimeout(lockTimer);
                    lockTimer = null;
                }
            };

            const lockTo = (id) => {
                if (!linkBySection.has(id)) return;
                clearLock();
                lockedId = id;
                setActive(id);
                lockTimer = setTimeout(() => {
                    lockedId = '';
                    lockTimer = null;
                    updateActiveNav();
                }, 900);
            };

            const updateActiveNav = () => {
                if (lockedId) {
                    setActive(lockedId);
                    return;
                }

                if (window.scrollY < 40) {
                    setActive(trackedSections[0].id);
                    return;
                }

                const doc = document.documentElement;
                if (window.innerHeight + window.scrollY >= doc.scrollHeight - 4) {
                    setActive(trackedSections[trackedSections.length - 1].id);
                    return;
                }

                const headerHeight = header ? header.offsetHeight : 80;
                const triggerLine = Math.min(220, Math.max(headerHeight + 48, window.innerHeight * 0.25));
                let current = trackedSections[0].id;

                for (const sec of trackedSections) {
                    if (sec.getBoundingClientRect().top <= triggerLine) {
                        current = sec.id;
                    } else {
                        break;
                    }
                }
                setActive(current);
            };

            const onSpyScroll = () => {
                if (ticking) return;
                ticking = true;
                requestAnimationFrame(() => {
                    ticking = false;
                    updateActiveNav();
                });
            };

            navAnchors.forEach(a => {
                a.addEventListener('click', () => {
                    let url;
                    try {
                        url = new URL(a.getAttribute('href'), window.location.origin);
                    } catch {
                        return;
                    }
                    if (url.origin !== window.location.origin) return;
                    const path = normalizePath(url.pathname);
                    if (path === homePath && url.hash) {
                        lockTo(decodeURIComponent(url.hash.slice(1)));
                    } else if (path === homePath && !url.hash) {
                        lockTo('home');
                    }
                });
            });

            ['wheel', 'touchstart'].forEach(evt => {
                window.addEventListener(evt, clearLock, { passive: true });
            });
            window.addEventListener('scrollend', () => {
                if (lockedId) {
                    clearLock();
                    updateActiveNav();
                }
            }, { passive: true });
            window.addEventListener('scroll', onSpyScroll, { passive: true });
            window.addEventListener('resize', onSpyScroll, { passive: true });
            window.addEventListener('hashchange', () => {
                const hashId = window.location.hash ? decodeURIComponent(window.location.hash.slice(1)) : '';
                if (hashId && linkBySection.has(hashId)) {
                    lockTo(hashId);
                } else {
                    clearLock();
                    updateActiveNav();
                }
            });
            window.addEventListener('load', updateActiveNav);

            // Initial sync on page load (handles direct /#section URLs and restored scroll positions)
            const initialHash = window.location.hash ? decodeURIComponent(window.location.hash.slice(1)) : '';
            if (initialHash && linkBySection.has(initialHash) && window.scrollY < 40) {
                setActive(initialHash);
            } else {
                updateActiveNav();
            }
        }
    }

    // Timeline filter tabs (Experience / Education / Publications / Certifications)
    const tabBtns = document.querySelectorAll('[data-tl-filter]');
    const tlItems = document.querySelectorAll('[data-tl-kind]');
    const certSection = document.getElementById('tlCertifications');
    const tlListWrap = document.getElementById('tlListWrap');

    if (tabBtns.length) {
        const applyFilter = (filter) => {
            tabBtns.forEach(b => b.classList.toggle('is-active', b.dataset.tlFilter === filter));
            if (filter === 'certification') {
                if (tlListWrap) tlListWrap.classList.add('hidden');
                if (certSection) certSection.classList.remove('hidden');
                return;
            }
            if (certSection) certSection.classList.add('hidden');
            if (tlListWrap) tlListWrap.classList.remove('hidden');
            tlItems.forEach(item => {
                const show = filter === 'all' || item.dataset.tlKind === filter;
                item.classList.toggle('hidden', !show);
            });
        };
        tabBtns.forEach(btn => btn.addEventListener('click', () => applyFilter(btn.dataset.tlFilter)));
        applyFilter('experience');
    }

    // FAQ accordion
    document.querySelectorAll('.faq-q').forEach(btn => {
        btn.addEventListener('click', () => {
            const item = btn.closest('.faq-item');
            const answer = item.querySelector('.faq-a');
            const isOpen = item.classList.contains('is-open');
            document.querySelectorAll('.faq-item.is-open').forEach(other => {
                if (other !== item) {
                    other.classList.remove('is-open');
                    other.querySelector('.faq-q').setAttribute('aria-expanded', 'false');
                    other.querySelector('.faq-a').style.maxHeight = null;
                }
            });
            item.classList.toggle('is-open', !isOpen);
            btn.setAttribute('aria-expanded', String(!isOpen));
            answer.style.maxHeight = !isOpen ? answer.scrollHeight + 'px' : null;
        });
    });

    // Project detail modal
    const projectModal = document.getElementById('projectModal');
    if (projectModal) {
        const titleEl = document.getElementById('pmTitle');
        const catEl = document.getElementById('pmCategory');
        const imgEl = document.getElementById('pmImage');
        const descEl = document.getElementById('pmDesc');
        const ctxEl = document.getElementById('pmContext');
        const stackEl = document.getElementById('pmStack');

        const openProject = (card) => {
            titleEl.textContent = card.dataset.title || '';
            catEl.textContent = card.dataset.category || '';
            descEl.textContent = card.dataset.details || '';
            ctxEl.textContent = card.dataset.context || '';
            if (imgEl && card.dataset.image) {
                imgEl.src = card.dataset.image;
                imgEl.alt = card.dataset.title || 'Project preview';
            }
            if (stackEl) {
                stackEl.innerHTML = '';
                (card.dataset.stack || '').split(',').map(s => s.trim()).filter(Boolean).forEach(s => {
                    const chip = document.createElement('span');
                    chip.className = 'tag-chip';
                    chip.textContent = s;
                    stackEl.appendChild(chip);
                });
            }
            projectModal.classList.add('is-open');
            document.body.style.overflow = 'hidden';
        };

        document.querySelectorAll('.project-card[data-title]').forEach(card => {
            card.addEventListener('click', () => openProject(card));
        });

        projectModal.addEventListener('click', (e) => {
            if (e.target === projectModal || e.target.closest('.modal-close')) {
                projectModal.classList.remove('is-open');
                document.body.style.overflow = '';
            }
        });
    }

    // Testimonial QR Share modal
    const qrModal = document.getElementById('qrModal');
    if (qrModal) {
        const qrImg = document.getElementById('qrCodeImage');
        const qrUrlInput = document.getElementById('qrShareUrl');
        const copyBtn = document.getElementById('qrCopyBtn');
        const dlBtn = document.getElementById('qrDownloadBtn');
        const shareUrl = qrModal.dataset.submitUrl || (window.location.origin + '/testimonials/submit');

        const loadQR = () => {
            if (qrUrlInput) qrUrlInput.value = shareUrl;
            const qrApi = 'https://api.qrserver.com/v1/create-qr-code/?size=420x420&margin=12&data=' + encodeURIComponent(shareUrl);
            if (qrImg && !qrImg.src) qrImg.src = qrApi;
            if (dlBtn) dlBtn.href = qrApi;
        };

        document.querySelectorAll('[data-open-qr]').forEach(btn => {
            btn.addEventListener('click', () => {
                loadQR();
                qrModal.classList.add('is-open');
                document.body.style.overflow = 'hidden';
            });
        });

        if (copyBtn && qrUrlInput) {
            copyBtn.addEventListener('click', async () => {
                try {
                    await navigator.clipboard.writeText(shareUrl);
                    const old = copyBtn.textContent;
                    copyBtn.textContent = 'Copied!';
                    setTimeout(() => (copyBtn.textContent = old), 1600);
                } catch {
                    qrUrlInput.select();
                    document.execCommand('copy');
                }
            });
        }

        qrModal.addEventListener('click', (e) => {
            if (e.target === qrModal || e.target.closest('.modal-close')) {
                qrModal.classList.remove('is-open');
                document.body.style.overflow = '';
            }
        });
    }

    // Escape closes modals
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.modal-backdrop.is-open').forEach(m => m.classList.remove('is-open'));
            document.body.style.overflow = '';
        }
    });

    // Blog reading progress bar
    const progressBar = document.getElementById('readProgress');
    if (progressBar) {
        window.addEventListener('scroll', () => {
            const h = document.documentElement.scrollHeight - window.innerHeight;
            const pct = h > 0 ? Math.min(100, Math.max(0, (window.scrollY / h) * 100)) : 0;
            progressBar.style.width = pct + '%';
        }, { passive: true });
    }

    // Antigravity-style footer wordmark trigger when scrolled into view
    const footerWordmark = document.getElementById('footerWordmark');
    if (footerWordmark) {
        if ('IntersectionObserver' in window) {
            const obs = new IntersectionObserver((entries, observer) => {
                entries.forEach(entry => {
                    if (entry.isIntersecting) {
                        footerWordmark.classList.add('is-visible');
                        observer.unobserve(entry.target);
                    }
                });
            }, { threshold: 0.25 });
            obs.observe(footerWordmark);
        } else {
            footerWordmark.classList.add('is-visible');
        }
    }
})();
