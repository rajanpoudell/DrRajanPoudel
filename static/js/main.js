(function () {
    "use strict";

    /* ===== 1. MBBS Medical Preloader ===== */
    const preloader = document.getElementById("mbbs-preloader");
    if (preloader) {
        const hidePreloader = () => preloader.classList.add("is-done");
        window.addEventListener("load", () => setTimeout(hidePreloader, 420));
        setTimeout(hidePreloader, 1300);
    }

    /* ===== 2. Subtle Particles Canvas (Original Feel, Medical Palette) ===== */
    const canvas = document.getElementById("particles-canvas");
    if (canvas) {
        const ctx = canvas.getContext("2d");
        let particles = [];
        let w = 0, h = 0;
        const PARTICLE_COUNT = 48;
        const MAX_DIST = 135;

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
                    vx: (Math.random() - 0.5) * 0.42,
                    vy: (Math.random() - 0.5) * 0.42,
                    r: Math.random() * 1.8 + 0.6,
                    alpha: Math.random() * 0.35 + 0.1,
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
                ctx.fillStyle = `rgba(45, 212, 191, ${p.alpha})`;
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
                        ctx.strokeStyle = `rgba(56, 189, 248, ${0.07 * (1 - dist / MAX_DIST)})`;
                        ctx.lineWidth = 0.6;
                        ctx.stroke();
                    }
                }
            }
            requestAnimationFrame(draw);
        }

        resize();
        createParticles();
        draw();
        window.addEventListener("resize", () => {
            resize();
            createParticles();
        });
    }

    /* ===== 3. Navbar Scroll & Mobile Nav ===== */
    const navbar = document.getElementById("navbar");
    if (navbar) {
        const navLinks = document.querySelectorAll(".nav-links a:not(.nav-cta)");
        const sections = document.querySelectorAll(".section");

        const onScroll = () => {
            navbar.classList.toggle("scrolled", window.scrollY > 40);
            let current = "";
            sections.forEach((sec) => {
                if (window.scrollY >= sec.offsetTop - 160) {
                    current = sec.getAttribute("id");
                }
            });
            navLinks.forEach((link) => {
                const href = link.getAttribute("href") || "";
                if (href.includes("#") && current) {
                    link.classList.toggle("active", href.endsWith("#" + current));
                }
            });
        };
        window.addEventListener("scroll", onScroll, { passive: true });
        onScroll();
    }

    const toggle = document.getElementById("navToggle");
    const navLinksWrap = document.getElementById("navLinks");
    const overlay = document.getElementById("navOverlay");
    if (toggle && navLinksWrap && overlay) {
        const closeNav = () => {
            toggle.classList.remove("active");
            navLinksWrap.classList.remove("open");
            overlay.classList.remove("visible");
        };
        toggle.addEventListener("click", () => {
            const isOpen = navLinksWrap.classList.contains("open");
            if (isOpen) closeNav();
            else {
                toggle.classList.add("active");
                navLinksWrap.classList.add("open");
                overlay.classList.add("visible");
            }
        });
        overlay.addEventListener("click", closeNav);
        navLinksWrap.querySelectorAll("a").forEach((a) => a.addEventListener("click", closeNav));
    }

    /* ===== 4. Scroll Reveal ===== */
    const reveals = document.querySelectorAll(".reveal");
    if (reveals.length && "IntersectionObserver" in window) {
        const observer = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        entry.target.classList.add("revealed");
                        observer.unobserve(entry.target);
                    }
                });
            },
            { threshold: 0.12, rootMargin: "0px 0px -30px 0px" }
        );
        reveals.forEach((el) => observer.observe(el));
    } else {
        reveals.forEach((el) => el.classList.add("revealed"));
    }

    /* ===== 5. Cursor Glow + 3D Depth Parallax (Restored from Original) ===== */
    if (
        window.matchMedia("(pointer: fine)").matches &&
        !window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
        const glow = document.getElementById("cursorGlow");
        if (glow) {
            let rafId = null;
            let px = 0, py = 0;
            document.addEventListener("mousemove", (e) => {
                px = e.clientX;
                py = e.clientY;
                if (rafId) return;
                rafId = requestAnimationFrame(() => {
                    glow.style.left = px + "px";
                    glow.style.top = py + "px";
                    glow.style.opacity = "1";
                    rafId = null;
                });
            });
            document.addEventListener("mouseleave", () => { glow.style.opacity = "0"; });
            document.querySelectorAll("a, button, input, textarea, .skill-card, .choice-btn").forEach((el) => {
                el.addEventListener("mouseenter", () => glow.classList.add("is-hovering"));
                el.addEventListener("mouseleave", () => glow.classList.remove("is-hovering"));
            });
        }

        document.querySelectorAll(".skill-card, .about-image-card, .research-card").forEach((card) => {
            card.addEventListener("pointermove", (event) => {
                const rect = card.getBoundingClientRect();
                const x = (event.clientX - rect.left) / rect.width - 0.5;
                const y = (event.clientY - rect.top) / rect.height - 0.5;
                card.style.transform = `perspective(900px) rotateX(${(y * -5).toFixed(2)}deg) rotateY(${(x * 5).toFixed(2)}deg) translateY(-4px)`;
            });
            card.addEventListener("pointerleave", () => {
                card.style.transform = "";
            });
        });

        const objects = document.querySelector(".hero-3d-elements");
        const orbit = document.querySelector(".hero-orbit-stage");
        if (objects || orbit) {
            document.addEventListener("pointermove", (event) => {
                const x = (event.clientX / window.innerWidth - 0.5) * 2;
                const y = (event.clientY / window.innerHeight - 0.5) * 2;
                if (objects) {
                    objects.style.transform = `perspective(900px) rotateY(${(x * 4).toFixed(2)}deg) rotateX(${(y * -3).toFixed(2)}deg)`;
                }
                if (orbit) {
                    orbit.style.marginLeft = (x * 12).toFixed(1) + "px";
                    orbit.style.marginTop = (y * 10).toFixed(1) + "px";
                }
            });
        }
    }

    /* ===== 6. 4-Step Minimal Contact Wizard ===== */
    const wizard = document.getElementById("contactWizard");
    if (wizard) {
        const steps = wizard.querySelectorAll(".wizard-step");
        const dots = wizard.querySelectorAll(".wizard-dots span");
        const stepLabel = document.getElementById("wizardStepLabel");
        const errorBox = document.getElementById("wizardError");
        const noBox = document.getElementById("wizardNoBox");
        const successBox = document.getElementById("wizardSuccessBox");
        const formBody = document.getElementById("wizardStepsBody");
        const articleBanner = document.getElementById("articleRefBanner");
        const articleRefInput = document.getElementById("contactArticleRef");

        let selectedTopic = "Medical / MBBS";

        function showStep(n) {
            errorBox.textContent = "";
            steps.forEach((s) => s.classList.toggle("is-active", Number(s.dataset.step) === n));
            dots.forEach((d, idx) => {
                d.classList.toggle("is-active", idx + 1 === n);
                d.classList.toggle("is-done", idx + 1 < n);
            });
            if (stepLabel) stepLabel.textContent = `STEP 0${n} / 04`;
        }

        const params = new URLSearchParams(window.location.search);
        const qTopic = params.get("topic");
        const qArticle = params.get("article");
        if (qTopic || qArticle) {
            if (qTopic) selectedTopic = qTopic;
            if (qArticle && articleRefInput && articleBanner) {
                articleRefInput.value = qArticle;
                articleBanner.style.display = "inline-flex";
                articleBanner.querySelector("span").textContent = `Article: ${qArticle}`;
            }
            wizard.querySelectorAll(".topic-choice").forEach((b) => {
                b.classList.toggle("is-selected", b.dataset.topic === selectedTopic);
            });
            showStep(3);
        }

        document.getElementById("wizardYesBtn")?.addEventListener("click", () => {
            noBox.style.display = "none";
            formBody.style.display = "block";
            showStep(2);
        });

        document.getElementById("wizardNoBtn")?.addEventListener("click", () => {
            formBody.style.display = "none";
            noBox.style.display = "block";
        });

        document.getElementById("wizardReopenBtn")?.addEventListener("click", () => {
            noBox.style.display = "none";
            formBody.style.display = "block";
            showStep(1);
        });

        document.getElementById("wizardResetBtn")?.addEventListener("click", () => {
            successBox.style.display = "none";
            formBody.style.display = "block";
            document.getElementById("contactName").value = "";
            document.getElementById("contactEmail").value = "";
            document.getElementById("contactMessage").value = "";
            showStep(1);
        });

        wizard.querySelectorAll(".topic-choice").forEach((btn) => {
            btn.addEventListener("click", () => {
                wizard.querySelectorAll(".topic-choice").forEach((b) => b.classList.remove("is-selected"));
                btn.classList.add("is-selected");
                selectedTopic = btn.dataset.topic;
                showStep(3);
                setTimeout(() => document.getElementById("contactName")?.focus(), 160);
            });
        });

        wizard.querySelectorAll("[data-go-step]").forEach((btn) => {
            btn.addEventListener("click", () => showStep(Number(btn.dataset.goStep)));
        });

        document.getElementById("step3NextBtn")?.addEventListener("click", () => {
            const name = document.getElementById("contactName").value.trim();
            const email = document.getElementById("contactEmail").value.trim();
            if (name.length < 2) {
                errorBox.textContent = "Please enter your name.";
                return;
            }
            if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
                errorBox.textContent = "Please enter a valid email address.";
                return;
            }
            showStep(4);
            setTimeout(() => document.getElementById("contactMessage")?.focus(), 160);
        });

        const submitBtn = document.getElementById("wizardSubmitBtn");
        submitBtn?.addEventListener("click", async () => {
            const name = document.getElementById("contactName").value.trim();
            const email = document.getElementById("contactEmail").value.trim();
            const message = document.getElementById("contactMessage").value.trim();
            const article_ref = articleRefInput ? articleRefInput.value.trim() : "";

            if (message.length < 3) {
                errorBox.textContent = "Please enter a short message.";
                return;
            }

            errorBox.textContent = "";
            const orig = submitBtn.innerHTML;
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<i class="ri-loader-4-line"></i> Sending...';

            try {
                const res = await fetch("/api/contact", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        name,
                        email,
                        topic: selectedTopic,
                        article_ref,
                        message,
                    }),
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || "Could not send message.");
                formBody.style.display = "none";
                successBox.style.display = "block";
                document.getElementById("successRefText").textContent =
                    `Topic: ${selectedTopic} • Delivered to Dr. Rajan Poudel.`;
            } catch (err) {
                errorBox.textContent = err.message;
            } finally {
                submitBtn.disabled = false;
                submitBtn.innerHTML = orig;
            }
        });
    }
})();
