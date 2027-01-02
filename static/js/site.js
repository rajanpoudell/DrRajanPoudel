/* Rajan Poudel — Portfolio interactions + portfolio-inspired motion engine */
(function () {
    'use strict';

    window.__rpAnimReady = true;

    const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const finePointer = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;
    const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
    const lerp = (a, b, t) => a + (b - a) * t;
    const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);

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

    // Add constellation progress beam inside each timeline-wrap
    const timelineWraps = Array.from(document.querySelectorAll('.timeline-wrap'));
    const timelineBeams = timelineWraps.map(wrap => {
        const beam = document.createElement('div');
        beam.className = 'timeline-beam';
        beam.setAttribute('aria-hidden', 'true');
        wrap.prepend(beam);
        return { wrap, beam };
    });

    const replayEnter = (nodes, cls) => {
        if (reduceMotion) return;
        nodes.forEach((node, idx) => {
            node.classList.remove(cls);
            node.style.setProperty('--d', Math.min(idx * 0.055, 0.36).toFixed(3) + 's');
            // Force reflow once per item only on explicit tab change
            void node.offsetWidth;
            node.classList.add(cls);
        });
    };

    const updateTimelines = () => {
        const vh = window.innerHeight || 800;
        const trigger = vh * 0.72;
        timelineBeams.forEach(({ wrap, beam }) => {
            if (wrap.classList.contains('hidden')) return;
            const rect = wrap.getBoundingClientRect();
            const prog = rect.height > 0 ? clamp((trigger - rect.top) / rect.height, 0, 1) : 0;
            beam.style.setProperty('--tl-prog', prog.toFixed(4));

            const items = wrap.querySelectorAll('.timeline-item:not(.hidden)');
            items.forEach(item => {
                const ir = item.getBoundingClientRect();
                const lit = ir.top + 34 <= trigger;
                item.classList.toggle('is-lit', lit);
            });
        });
    };

    if (tabBtns.length) {
        let firstRun = true;
        const applyFilter = (filter) => {
            tabBtns.forEach(b => b.classList.toggle('is-active', b.dataset.tlFilter === filter));
            if (filter === 'certification') {
                if (tlListWrap) tlListWrap.classList.add('hidden');
                if (certSection) {
                    certSection.classList.remove('hidden');
                    if (!firstRun) {
                        replayEnter(Array.from(certSection.querySelectorAll('.cert-card')), 'tl-enter');
                    }
                }
                firstRun = false;
                return;
            }
            if (certSection) certSection.classList.add('hidden');
            if (tlListWrap) tlListWrap.classList.remove('hidden');
            const shown = [];
            tlItems.forEach(item => {
                const show = filter === 'all' || item.dataset.tlKind === filter;
                item.classList.toggle('hidden', !show);
                if (show) shown.push(item);
            });
            if (!firstRun) replayEnter(shown, 'tl-enter');
            firstRun = false;
            requestAnimationFrame(updateTimelines);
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

    // Project detail modal (with focus restoration & re-triggered stagger)
    const projectModal = document.getElementById('projectModal');
    let lastProjectTrigger = null;

    const closeModal = (modal) => {
        if (!modal) return;
        modal.classList.remove('is-open');
        document.body.style.overflow = '';
        if (modal === projectModal && lastProjectTrigger) {
            lastProjectTrigger.focus({ preventScroll: true });
            lastProjectTrigger = null;
        }
    };

    if (projectModal) {
        const titleEl = document.getElementById('pmTitle');
        const catEl = document.getElementById('pmCategory');
        const imgEl = document.getElementById('pmImage');
        const descEl = document.getElementById('pmDesc');
        const ctxEl = document.getElementById('pmContext');
        const stackEl = document.getElementById('pmStack');
        const bodyEl = projectModal.querySelector('.modal-body');

        const openProject = (card) => {
            lastProjectTrigger = card;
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
            projectModal.classList.remove('is-open');
            if (bodyEl) void bodyEl.offsetWidth;
            projectModal.classList.add('is-open');
            document.body.style.overflow = 'hidden';
        };

        document.querySelectorAll('.project-card[data-title]').forEach(card => {
            card.addEventListener('click', () => openProject(card));
        });

        projectModal.addEventListener('click', (e) => {
            if (e.target === projectModal || e.target.closest('.modal-close')) {
                closeModal(projectModal);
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
                closeModal(qrModal);
            }
        });
    }

    // Escape closes modals
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.modal-backdrop.is-open').forEach(closeModal);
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
    const footerWordmarkInner = footerWordmark ? footerWordmark.querySelector('.footer-wordmark') : null;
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

    // =========================================================================
    // Portfolio-Inspired Motion Engine
    // Damped scroll progress, ambient starlight/haze canvas, interactive dots,
    // pointer parallax, card spotlight, staggered reveals & testimonial sway
    // =========================================================================

    if (reduceMotion) {
        updateTimelines();
        window.addEventListener('scroll', updateTimelines, { passive: true });
        return;
    }

    // 1. Staggered Scroll Reveals via IntersectionObserver
    const revealGroups = [
        { sel: '.section-head-split, .section-head-center, .awards-heading, .page-hero .container > *', step: 0.06, base: 0 },
        { sel: '.bento-grid .project-card', step: 0.08, base: 0.04 },
        { sel: '.more-projects-grid .mini-project-card', step: 0.07, base: 0.04 },
        { sel: '.about-photo, .about-copy', step: 0.1, base: 0 },
        { sel: '.pillars-row .pillar-card', step: 0.07, base: 0.06 },
        { sel: '.skill-pills .skill-pill', step: 0.025, base: 0.02, max: 0.45 },
        { sel: '.services-grid .service-card', step: 0.07, base: 0.03 },
        { sel: '.process-grid .process-card', step: 0.065, base: 0.03 },
        { sel: '.testimonials-grid .testimonial-card', step: 0.085, base: 0.03 },
        { sel: '.testimonials-empty, .testimonials-action-bar', step: 0.06, base: 0.04 },
        { sel: '.awards-cards .award-pill', step: 0.065, base: 0.03 },
        { sel: '.blog-grid .blog-card', step: 0.08, base: 0.03 },
        { sel: '.faq-list .faq-item', step: 0.045, base: 0.02, max: 0.35 },
        { sel: '.cta-panel', step: 0, base: 0.04 },
        { sel: '.contact-row, .form-card, .empty-state', step: 0.065, base: 0.03 }
    ];

    const revealEls = [];
    revealGroups.forEach(({ sel, step, base, max }) => {
        const nodes = document.querySelectorAll(sel);
        nodes.forEach((el, idx) => {
            if (el.classList.contains('rp-reveal')) return;
            el.classList.add('rp-reveal');
            const delay = Math.min(base + idx * step, max != null ? max : 0.48);
            el.style.setProperty('--d', delay.toFixed(3) + 's');
            revealEls.push(el);
        });
    });

    // Also observe skill bars so they smoothly draw from scaleX(0) -> scaleX(1)
    const skillBarItems = Array.from(document.querySelectorAll('.skill-bars-grid > div'));
    skillBarItems.forEach((el, idx) => {
        el.style.setProperty('--d', Math.min(idx * 0.055, 0.38).toFixed(3) + 's');
    });

    if ('IntersectionObserver' in window) {
        const revealObs = new IntersectionObserver((entries, observer) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-in');
                    observer.unobserve(entry.target);
                }
            });
        }, { threshold: 0.1, rootMargin: '0px 0px -6% 0px' });

        revealEls.forEach(el => revealObs.observe(el));
        skillBarItems.forEach(el => revealObs.observe(el));
    } else {
        revealEls.forEach(el => el.classList.add('is-in'));
        skillBarItems.forEach(el => el.classList.add('is-in'));
    }

    // 2. Hero Stat Count-Up (preserves exact numeric value & suffix/prefix)
    const statEls = document.querySelectorAll('.hero-stats .stat-value');
    statEls.forEach((el, idx) => {
        const raw = el.textContent.trim();
        const match = raw.match(/^([^\d]*)(\d+)(.*)$/);
        if (!match) return;
        const [, prefix, numStr, suffix] = match;
        const targetVal = parseInt(numStr, 10);
        if (!targetVal || targetVal <= 0) return;

        const duration = 900 + idx * 120;
        const delay = 360 + idx * 70;
        el.textContent = prefix + '0' + suffix;

        setTimeout(() => {
            const start = performance.now();
            const step = (now) => {
                const t = clamp((now - start) / duration, 0, 1);
                const val = Math.round(targetVal * easeOutCubic(t));
                el.textContent = prefix + val + suffix;
                if (t < 1) {
                    requestAnimationFrame(step);
                } else {
                    el.textContent = raw;
                }
            };
            requestAnimationFrame(step);
        }, delay);
    });

    // 3. Tactile Pointer Spotlight inside cards (fine pointers only)
    if (finePointer) {
        const spotSelector = '.project-card, .mini-project-card, .service-card, .process-card, .pillar-card, .testimonial-card, .blog-card, .award-pill, .cert-card';
        document.querySelectorAll(spotSelector).forEach(card => {
            card.addEventListener('pointermove', (e) => {
                const rect = card.getBoundingClientRect();
                const x = ((e.clientX - rect.left) / rect.width) * 100;
                const y = ((e.clientY - rect.top) / rect.height) * 100;
                card.style.setProperty('--spot-x', x.toFixed(1) + '%');
                card.style.setProperty('--spot-y', y.toFixed(1) + '%');
            }, { passive: true });
        });
    }

    // 4. Unified Ambient Canvas (twinkling stars + soft drifting haze + interactive cursor-repelling hero dots)
    const canvas = document.getElementById('ambientCanvas');
    const ctx = canvas ? canvas.getContext('2d') : null;
    const heroEl = document.getElementById('home');
    const heroGlowPurple = document.querySelector('.hero-glow-purple');
    const heroGlowMint = document.querySelector('.hero-glow-mint');
    const heroPortrait = document.querySelector('.hero-portrait-card');
    const scrollProgEl = document.getElementById('scrollProg');
    const testimonialCards = finePointer ? Array.from(document.querySelectorAll('.testimonial-card')) : [];

    let W = window.innerWidth;
    let H = window.innerHeight;
    let dpr = Math.min(window.devicePixelRatio || 1, 2);
    let stars = [];
    let haze = [];
    let heroDots = [];

    // Seeded pseudo-random generator (deterministic constellation placement, inspired by portfolio)
    const rng = (seed) => {
        let s = seed >>> 0;
        return () => {
            s = (s * 1664525 + 1013904223) >>> 0;
            return s / 4294967296;
        };
    };

    const buildScene = () => {
        W = window.innerWidth;
        H = window.innerHeight;
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        if (canvas && ctx) {
            canvas.width = Math.round(W * dpr);
            canvas.height = Math.round(H * dpr);
            canvas.style.width = W + 'px';
            canvas.style.height = H + 'px';
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }

        const narrow = W < 768;
        const r = rng(2027);

        // Delicate twinkling starfield
        const starCount = narrow ? 38 : 74;
        stars = [];
        for (let i = 0; i < starCount; i++) {
            const tintRoll = r();
            const tone = tintRoll < 0.56 ? 0 : (tintRoll < 0.8 ? 1 : 2); // 0=white, 1=purple, 2=mint
            stars.push({
                x: r() * W,
                y: r() * H,
                rad: 0.6 + r() * 1.15,
                phase: r() * Math.PI * 2,
                speed: 0.45 + r() * 1.35,
                baseAlpha: 0.14 + r() * 0.28,
                depth: 0.08 + r() * 0.24,
                tone
            });
        }

        // 3 soft drifting atmospheric haze glows (dark indigo, violet, mint)
        haze = [
            { bx: W * 0.2, by: H * 0.24, r: Math.max(W, H) * 0.34, speed: 0.008, color: '108, 92, 231', alpha: 0.075, phase: 0.4 },
            { bx: W * 0.82, by: H * 0.42, r: Math.max(W, H) * 0.3, speed: -0.006, color: '142, 247, 212', alpha: 0.042, phase: 2.1 },
            { bx: W * 0.5, by: H * 0.82, r: Math.max(W, H) * 0.38, speed: 0.005, color: '88, 76, 185', alpha: 0.055, phase: 4.0 }
        ];

        // 6 interactive accent dots (inspired by portfolio's six signature dots)
        const dotCoords = [
            [0.14, 0.22, 3.0, 2, 0.55],
            [0.28, 0.72, 3.2, 1, 0.62],
            [0.56, 0.18, 2.8, 2, 0.52],
            [0.78, 0.28, 3.2, 1, 0.58],
            [0.88, 0.66, 2.6, 2, 0.48],
            [0.42, 0.84, 3.0, 1, 0.54]
        ];
        heroDots = dotCoords.map(([fx, fy, rad, tone, alpha], i) => ({
            fx, fy, rad, tone, alpha,
            px: 0, py: 0,
            bobPhase: i * 1.15
        }));
    };

    buildScene();

    // Damped state (same lerp philosophy as portfolio/index.html)
    let scrollTarget = 0;
    let scrollCur = 0;
    let lastScrollY = window.scrollY;
    let scrollVel = 0;

    let mxT = 0, myT = 0, mx = 0, my = 0;
    let ptx = -9999, pty = -9999;

    const readScrollTarget = () => {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        scrollTarget = max > 0 ? clamp(window.scrollY / max, 0, 1) : 0;
    };
    readScrollTarget();

    window.addEventListener('scroll', readScrollTarget, { passive: true });

    if (finePointer) {
        window.addEventListener('pointermove', (e) => {
            if (e.pointerType !== 'mouse') return;
            ptx = e.clientX;
            pty = e.clientY;
            mxT = (e.clientX / W) * 2 - 1;
            myT = (e.clientY / H) * 2 - 1;
        }, { passive: true });

        document.addEventListener('pointerleave', () => {
            ptx = -9999;
            pty = -9999;
            mxT = 0;
            myT = 0;
        });
    }

    let resizeTimer = null;
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
            buildScene();
            readScrollTarget();
            updateTimelines();
        }, 120);
    }, { passive: true });

    const STAR_RGB = ['242, 240, 255', '139, 124, 246', '142, 247, 212'];
    let lastProgStr = '';
    let lastFrameTime = performance.now();
    let rafId = 0;

    const drawCanvas = (now) => {
        if (!ctx) return;
        const t = now * 0.001;
        ctx.clearRect(0, 0, W, H);

        // Soft drifting atmospheric haze
        for (let i = 0; i < haze.length; i++) {
            const h = haze[i];
            const driftX = Math.sin(t * 0.14 + h.phase) * 34 - mx * 22 * (i + 1) * 0.4;
            const driftY = Math.cos(t * 0.11 + h.phase) * 24 - scrollCur * 90 * (i === 1 ? -0.6 : 0.7) - my * 16;
            const cx = h.bx + driftX;
            const cy = h.by + driftY;
            const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, h.r);
            g.addColorStop(0, `rgba(${h.color}, ${h.alpha})`);
            g.addColorStop(0.55, `rgba(${h.color}, ${(h.alpha * 0.35).toFixed(4)})`);
            g.addColorStop(1, `rgba(${h.color}, 0)`);
            ctx.fillStyle = g;
            ctx.beginPath();
            ctx.arc(cx, cy, h.r, 0, Math.PI * 2);
            ctx.fill();
        }

        // Batched twinkling stars (Path2D grouped by tone for low draw overhead)
        const buckets = [new Path2D(), new Path2D(), new Path2D()];
        for (let i = 0; i < stars.length; i++) {
            const s = stars[i];
            const twinkle = 0.55 + 0.45 * Math.sin(t * s.speed + s.phase);
            // Subtle vertical scroll parallax with seamless wrap
            let y = (s.y - window.scrollY * s.depth) % H;
            if (y < 0) y += H;
            const x = s.x - mx * (14 * s.depth);
            const r = s.rad * (0.8 + 0.3 * twinkle);
            buckets[s.tone].moveTo(x + r, y);
            buckets[s.tone].arc(x, y, r, 0, Math.PI * 2);
        }
        ctx.fillStyle = 'rgba(242, 240, 255, 0.34)';
        ctx.fill(buckets[0]);
        ctx.fillStyle = 'rgba(139, 124, 246, 0.32)';
        ctx.fill(buckets[1]);
        ctx.fillStyle = 'rgba(142, 247, 212, 0.28)';
        ctx.fill(buckets[2]);

        // 6 Interactive cursor-repelling hero dots
        if (heroEl) {
            const hr = heroEl.getBoundingClientRect();
            const heroVis = clamp(1 - Math.max(0, -hr.top) / (hr.height * 0.9 || 1), 0, 1);
            if (heroVis > 0.02 && hr.bottom > 0) {
                for (let i = 0; i < heroDots.length; i++) {
                    const d = heroDots[i];
                    const bx = hr.left + d.fx * hr.width;
                    const by = hr.top + d.fy * hr.height + Math.sin(t * 1.15 + d.bobPhase) * 4.5;

                    // Soft pointer dodge spring (from portfolio dots)
                    const dx = bx - ptx;
                    const dy = by - pty;
                    const dist = Math.hypot(dx, dy);
                    const radius = 140;
                    let tx = 0, ty = 0;
                    if (dist < radius && dist > 0.1) {
                        const force = Math.pow(1 - dist / radius, 2) * 34;
                        tx = (dx / dist) * force;
                        ty = (dy / dist) * force;
                    }
                    d.px += (tx - d.px) * 0.16;
                    d.py += (ty - d.py) * 0.16;

                    const x = bx + d.px;
                    const y = by + d.py;
                    const alpha = d.alpha * heroVis;
                    const rgb = STAR_RGB[d.tone];

                    ctx.fillStyle = `rgba(${rgb}, ${(alpha * 0.24).toFixed(3)})`;
                    ctx.beginPath();
                    ctx.arc(x, y, d.rad * 2.8, 0, Math.PI * 2);
                    ctx.fill();

                    ctx.fillStyle = `rgba(${rgb}, ${alpha.toFixed(3)})`;
                    ctx.beginPath();
                    ctx.arc(x, y, d.rad, 0, Math.PI * 2);
                    ctx.fill();
                }
            }
        }
    };

    const tick = (now) => {
        if (document.hidden) {
            rafId = 0;
            return;
        }
        const dt = clamp((now - lastFrameTime) / 16.67, 0.25, 3);
        lastFrameTime = now;

        // Smooth scroll progress damping
        scrollCur = Math.abs(scrollTarget - scrollCur) > 0.00004
            ? scrollCur + (scrollTarget - scrollCur) * 0.14
            : scrollTarget;

        if (scrollProgEl) {
            const ps = scrollCur.toFixed(4);
            if (ps !== lastProgStr) {
                lastProgStr = ps;
                scrollProgEl.style.transform = `scaleX(${ps})`;
            }
        }

        // Scroll velocity for subtle testimonial pendulum sway
        const curY = window.scrollY;
        const instantVel = (curY - lastScrollY) / dt;
        lastScrollY = curY;
        scrollVel = lerp(scrollVel, clamp(instantVel, -40, 40), 0.16);

        // Pointer damping (portfolio's 0.07 easing)
        mx += (mxT - mx) * 0.07;
        my += (myT - my) * 0.07;

        // Hero glows & portrait counter-parallax
        if (heroGlowPurple) {
            heroGlowPurple.style.setProperty('--gp-x', (mx * -26).toFixed(1) + 'px');
            heroGlowPurple.style.setProperty('--gp-y', (my * -18 + Math.min(curY * 0.12, 60)).toFixed(1) + 'px');
        }
        if (heroGlowMint) {
            heroGlowMint.style.setProperty('--gm-x', (mx * 20).toFixed(1) + 'px');
            heroGlowMint.style.setProperty('--gm-y', (my * 16 + Math.min(curY * 0.08, 42)).toFixed(1) + 'px');
        }
        if (heroPortrait && finePointer) {
            heroPortrait.style.setProperty('--img-x', (mx * -10).toFixed(1) + 'px');
            heroPortrait.style.setProperty('--img-y', (my * -8).toFixed(1) + 'px');
        }

        // Subtle footer wordmark pointer nudge
        if (footerWordmarkInner && finePointer) {
            footerWordmarkInner.style.setProperty('--fw-x', (mx * -12).toFixed(1) + 'px');
            footerWordmarkInner.style.setProperty('--fw-y', (my * -6).toFixed(1) + 'px');
        }

        // Subtle damped sway on visible testimonial cards (echoes portfolio clotheslines)
        if (testimonialCards.length) {
            const swayBase = clamp(scrollVel * 0.032, -1.1, 1.1);
            if (Math.abs(swayBase) > 0.02 || Math.abs(scrollVel) > 0.08) {
                testimonialCards.forEach((card, idx) => {
                    const dir = idx % 2 === 0 ? 1 : -0.82;
                    card.style.setProperty('--sway-rot', (swayBase * dir).toFixed(2) + 'deg');
                });
            }
        }

        // Update timeline constellation beam
        updateTimelines();

        // Draw ambient canvas
        drawCanvas(now);

        rafId = requestAnimationFrame(tick);
    };

    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && !rafId) {
            lastFrameTime = performance.now();
            rafId = requestAnimationFrame(tick);
        }
    });

    rafId = requestAnimationFrame(tick);
})();

