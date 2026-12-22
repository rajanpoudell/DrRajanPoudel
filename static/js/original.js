/* ===== MBBS Preloader ===== */
(function () {
    const preloader = document.getElementById('mbbs-preloader');
    if (preloader) {
        const hidePreloader = () => preloader.classList.add('is-done');
        window.addEventListener('load', () => setTimeout(hidePreloader, 420));
        setTimeout(hidePreloader, 1300);
    }
})();

/* ===== Particles (Desktop & Motion-Allowed Only, Deferred for TBT) ===== */
(function () {
    const canvas = document.getElementById('particles-canvas');
    if (!canvas) return;
    if (window.innerWidth < 900 ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
        !window.matchMedia('(pointer: fine)').matches) {
        canvas.remove();
        return;
    }
    const ctx = canvas.getContext('2d');
    let particles = [];
    let w, h;
    const PARTICLE_COUNT = 34;
    const MAX_DIST = 130;

    function resize() {
        w = canvas.width = window.innerWidth;
        h = canvas.height = window.innerHeight;
    }

    function createParticles() {
        particles = [];
        for (let i = 0; i < PARTICLE_COUNT; i++) {
            particles.push({
                x: Math.random() * w,
                y: Math.random() * h,
                vx: (Math.random() - 0.5) * 0.5,
                vy: (Math.random() - 0.5) * 0.5,
                r: Math.random() * 2 + 0.5,
                alpha: Math.random() * 0.4 + 0.1
            });
        }
    }

    function draw() {
        ctx.clearRect(0, 0, w, h);

        for (let i = 0; i < particles.length; i++) {
            const p = particles[i];
            p.x += p.vx;
            p.y += p.vy;

            if (p.x < 0) p.x = w;
            if (p.x > w) p.x = 0;
            if (p.y < 0) p.y = h;
            if (p.y > h) p.y = 0;

            ctx.beginPath();
            ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
            ctx.fillStyle = 'rgba(215, 255, 63, ' + p.alpha + ')';
            ctx.fill();

            for (let j = i + 1; j < particles.length; j++) {
                const p2 = particles[j];
                const dx = p.x - p2.x;
                const dy = p.y - p2.y;
                const dist = Math.sqrt(dx * dx + dy * dy);

                if (dist < MAX_DIST) {
                    ctx.beginPath();
                    ctx.moveTo(p.x, p.y);
                    ctx.lineTo(p2.x, p2.y);
                    ctx.strokeStyle = 'rgba(178, 140, 255, ' + (0.06 * (1 - dist / MAX_DIST)) + ')';
                    ctx.lineWidth = 0.5;
                    ctx.stroke();
                }
            }
        }

        requestAnimationFrame(draw);
    }

    resize();
    createParticles();
    if ('requestIdleCallback' in window) {
        window.requestIdleCallback(draw, { timeout: 1500 });
    } else {
        setTimeout(draw, 400);
    }

    let resizeTimer;
    window.addEventListener('resize', function () {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(function () {
            resize();
            createParticles();
        }, 180);
    }, { passive: true });
})();

/* ===== Navbar Scroll ===== */
(function () {
    const navbar = document.getElementById('navbar');
    if (!navbar) return;
    const navLinks = document.querySelectorAll('.nav-links a:not(.nav-cta)');
    const sections = document.querySelectorAll('.section');

    function onScroll() {
        if (window.scrollY > 50) {
            navbar.classList.add('scrolled');
        } else {
            navbar.classList.remove('scrolled');
        }

        let current = '';
        sections.forEach(function (sec) {
            const top = sec.offsetTop - 150;
            if (window.scrollY >= top) {
                current = sec.getAttribute('id');
            }
        });

        navLinks.forEach(function (link) {
            const href = link.getAttribute('href') || '';
            if (href.startsWith('#')) {
                link.classList.remove('active');
                if (href === '#' + current) {
                    link.classList.add('active');
                }
            }
        });
    }

    window.addEventListener('scroll', onScroll, { passive: true });
})();

/* ===== Mobile Nav Toggle ===== */
(function () {
    const toggle = document.getElementById('navToggle');
    const navLinks = document.getElementById('navLinks');
    const overlay = document.getElementById('navOverlay');
    if (!toggle || !navLinks || !overlay) return;
    const links = navLinks.querySelectorAll('a');

    function closeNav() {
        toggle.classList.remove('active');
        toggle.setAttribute('aria-expanded', 'false');
        navLinks.classList.remove('open');
        overlay.classList.remove('visible');
        document.body.style.overflow = '';
    }

    toggle.addEventListener('click', function () {
        const isOpen = navLinks.classList.contains('open');
        if (isOpen) {
            closeNav();
        } else {
            toggle.classList.add('active');
            toggle.setAttribute('aria-expanded', 'true');
            navLinks.classList.add('open');
            overlay.classList.add('visible');
            document.body.style.overflow = 'hidden';
        }
    });

    overlay.addEventListener('click', closeNav);

    links.forEach(function (link) {
        link.addEventListener('click', closeNav);
    });

    toggle.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            toggle.click();
        }
    });
})();

/* ===== Scroll Reveal (Intersection Observer) ===== */
(function () {
    const reveals = document.querySelectorAll('.reveal');
    if (!reveals.length) return;
    const observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                entry.target.classList.add('revealed');
                observer.unobserve(entry.target);
            }
        });
    }, {
        threshold: 0.05,
        rootMargin: '0px 0px -20px 0px'
    });

    reveals.forEach(function (el) {
        observer.observe(el);
    });
    // Ensure elements already above or in viewport are visible immediately
    setTimeout(function () {
        reveals.forEach(function (el) {
            const rect = el.getBoundingClientRect();
            if (rect.top < window.innerHeight + 60) {
                el.classList.add('revealed');
            }
        });
    }, 300);
})();

/* ===== Skill Bars Animation ===== */
(function () {
    const skillCards = document.querySelectorAll('.skill-card[data-skill]');
    if (!skillCards.length) return;
    const observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                const card = entry.target;
                const level = card.getAttribute('data-skill');
                const bar = card.querySelector('.skill-bar-fill');
                if (bar) {
                    setTimeout(function () {
                        bar.style.width = level + '%';
                    }, 200);
                }
                observer.unobserve(card);
            }
        });
    }, { threshold: 0.3 });

    skillCards.forEach(function (card) {
        observer.observe(card);
    });
})();

/* ===== Cursor Glow (Desktop Only) ===== */
(function () {
    if (window.matchMedia('(pointer: fine)').matches &&
        !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        var glow = document.getElementById('cursorGlow');
        if (!glow) return;
        var rafId = null;
        var pointer = { x: 0, y: 0 };

        document.addEventListener('mousemove', function (e) {
            pointer.x = e.clientX;
            pointer.y = e.clientY;
            if (rafId) return;
            rafId = window.requestAnimationFrame(function () {
                glow.style.left = pointer.x + 'px';
                glow.style.top = pointer.y + 'px';
                glow.style.opacity = '1';
                rafId = null;
            });
        });

        document.addEventListener('mouseleave', function () {
            glow.style.opacity = '0';
        });

        document.querySelectorAll('a, button, input, textarea, .nav-toggle, .skill-card, .choice-btn').forEach(function (target) {
            target.addEventListener('mouseenter', function () {
                glow.classList.add('is-hovering');
            });
            target.addEventListener('mouseleave', function () {
                glow.classList.remove('is-hovering');
            });
        });
    }
})();

/* ===== Depth Interaction ===== */
(function () {
    if (!window.matchMedia('(pointer: fine)').matches ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    var cards = document.querySelectorAll('.skill-card, .about-image-card, .research-card');
    cards.forEach(function (card) {
        card.addEventListener('pointermove', function (event) {
            var rect = card.getBoundingClientRect();
            var x = (event.clientX - rect.left) / rect.width - 0.5;
            var y = (event.clientY - rect.top) / rect.height - 0.5;
            card.style.transform = 'perspective(900px) rotateX(' + (y * -5) + 'deg) rotateY(' + (x * 5) + 'deg) translateY(-4px)';
        });
        card.addEventListener('pointerleave', function () {
            card.style.transform = '';
        });
    });

    var hero = document.querySelector('.hero');
    var objects = document.querySelector('.hero-3d-elements');
    var orbit = document.querySelector('.hero-orbit-stage');
    document.addEventListener('pointermove', function (event) {
        if (!hero || !objects || !orbit) return;
        var x = (event.clientX / window.innerWidth - 0.5) * 2;
        var y = (event.clientY / window.innerHeight - 0.5) * 2;
        objects.style.transform = 'perspective(900px) rotateY(' + (x * 4) + 'deg) rotateX(' + (y * -3) + 'deg)';
        orbit.style.marginLeft = (x * 14) + 'px';
        orbit.style.marginTop = (y * 10) + 'px';
    });

    var ticking = false;
    window.addEventListener('scroll', function () {
        if (ticking) return;
        ticking = true;
        window.requestAnimationFrame(function () {
            if (orbit) orbit.style.opacity = String(Math.max(.18, 1 - window.scrollY / 720));
            ticking = false;
        });
    }, { passive: true });
})();

/* ===== 4-Step Minimal Contact Wizard ===== */
(function () {
    var wizard = document.getElementById('contactWizard');
    if (!wizard) return;

    var steps = wizard.querySelectorAll('.wizard-step');
    var dots = wizard.querySelectorAll('.wizard-dots span');
    var stepLabel = document.getElementById('wizardStepLabel');
    var errorBox = document.getElementById('wizardError');
    var noBox = document.getElementById('wizardNoBox');
    var successBox = document.getElementById('wizardSuccessBox');
    var formBody = document.getElementById('wizardStepsBody');
    var articleBanner = document.getElementById('articleRefBanner');
    var articleRefInput = document.getElementById('contactArticleRef');

    var selectedTopic = 'Medicine / MBBS';

    function showStep(n) {
        errorBox.textContent = '';
        steps.forEach(function (s) {
            s.classList.toggle('is-active', Number(s.dataset.step) === n);
        });
        dots.forEach(function (d, idx) {
            d.classList.toggle('is-active', idx + 1 === n);
            d.classList.toggle('is-done', idx + 1 < n);
        });
        if (stepLabel) stepLabel.textContent = 'STEP 0' + n + ' / 04';
    }

    var params = new URLSearchParams(window.location.search);
    var qTopic = params.get('topic');
    var qArticle = params.get('article');
    if (qTopic || qArticle) {
        if (qTopic) selectedTopic = qTopic;
        if (qArticle && articleRefInput && articleBanner) {
            articleRefInput.value = qArticle;
            articleBanner.style.display = 'inline-flex';
            articleBanner.querySelector('span').textContent = 'Article: ' + qArticle;
        }
        wizard.querySelectorAll('.topic-choice').forEach(function (b) {
            b.classList.toggle('is-selected', b.dataset.topic === selectedTopic);
        });
        showStep(3);
    }

    var yesBtn = document.getElementById('wizardYesBtn');
    var noBtn = document.getElementById('wizardNoBtn');
    var reopenBtn = document.getElementById('wizardReopenBtn');
    var resetBtn = document.getElementById('wizardResetBtn');

    if (yesBtn) {
        yesBtn.addEventListener('click', function () {
            noBox.style.display = 'none';
            formBody.style.display = 'block';
            showStep(2);
        });
    }
    if (noBtn) {
        noBtn.addEventListener('click', function () {
            formBody.style.display = 'none';
            noBox.style.display = 'block';
        });
    }
    if (reopenBtn) {
        reopenBtn.addEventListener('click', function () {
            noBox.style.display = 'none';
            formBody.style.display = 'block';
            showStep(1);
        });
    }
    if (resetBtn) {
        resetBtn.addEventListener('click', function () {
            successBox.style.display = 'none';
            formBody.style.display = 'block';
            document.getElementById('contactName').value = '';
            document.getElementById('contactEmail').value = '';
            document.getElementById('contactMessage').value = '';
            showStep(1);
        });
    }

    wizard.querySelectorAll('.topic-choice').forEach(function (btn) {
        btn.addEventListener('click', function () {
            wizard.querySelectorAll('.topic-choice').forEach(function (b) { b.classList.remove('is-selected'); });
            btn.classList.add('is-selected');
            selectedTopic = btn.dataset.topic;
            showStep(3);
            setTimeout(function () {
                var el = document.getElementById('contactName');
                if (el) el.focus();
            }, 160);
        });
    });

    wizard.querySelectorAll('[data-go-step]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            showStep(Number(btn.dataset.goStep));
        });
    });

    var step3Next = document.getElementById('step3NextBtn');
    if (step3Next) {
        step3Next.addEventListener('click', function () {
            var name = document.getElementById('contactName').value.trim();
            var email = document.getElementById('contactEmail').value.trim();
            if (name.length < 2) {
                errorBox.textContent = 'Please enter your name.';
                return;
            }
            if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
                errorBox.textContent = 'Please enter a valid email address.';
                return;
            }
            showStep(4);
            setTimeout(function () {
                var el = document.getElementById('contactMessage');
                if (el) el.focus();
            }, 160);
        });
    }

    var submitBtn = document.getElementById('wizardSubmitBtn');
    if (submitBtn) {
        submitBtn.addEventListener('click', async function () {
            var name = document.getElementById('contactName').value.trim();
            var email = document.getElementById('contactEmail').value.trim();
            var message = document.getElementById('contactMessage').value.trim();
            var article_ref = articleRefInput ? articleRefInput.value.trim() : '';

            if (message.length < 3) {
                errorBox.textContent = 'Please write a short message.';
                return;
            }

            errorBox.textContent = '';
            var orig = submitBtn.innerHTML;
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<i class="ri-loader-4-line spin-icon"></i> Sending...';

            try {
                var res = await fetch('/api/contact', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        name: name,
                        email: email,
                        topic: selectedTopic,
                        article_ref: article_ref,
                        message: message
                    })
                });
                var data = await res.json();
                if (!res.ok || !data.ok) {
                    throw new Error(data.error || 'Could not send message.');
                }
                formBody.style.display = 'none';
                successBox.style.display = 'block';
                document.getElementById('successRefText').textContent = 'Topic: ' + selectedTopic + '. Sent to Dr. Rajan Poudel.';
            } catch (err) {
                errorBox.textContent = err.message;
            } finally {
                submitBtn.disabled = false;
                submitBtn.innerHTML = orig;
            }
        });
    }
})();
