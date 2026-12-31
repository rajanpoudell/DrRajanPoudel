"""Structured portfolio data derived strictly from Rajan Poudel's CV.

Single source of truth for Home, About, Skills, and JSON-LD structured data.
"""

PROFILE = {
    "name": "Rajan Poudel",
    "brand": "RAJAN",
    "role_short": "MBBS Student & Software Developer",
    "location": "Bharatpur, Chitwan, Nepal",
    "email": "info@rajan-poudel.com.np",
    "phone_display": "+977 9802922270",
    "phone_href": "+9779802922270",
    "availability": "Open to Work · Software & Teaching",
    "github_handle": "@rajanpoudel-np",
    "linkedin_url": "https://www.linkedin.com/in/rajanpoudel-np/",
    "youtube_url": "https://www.youtube.com/@drrajanpoudel",
    "instagram_url": "https://www.instagram.com/_rajanpoudel",
    "tiktok_url": "https://www.tiktok.com/@_rajanpoudel",
    "facebook_url": "https://www.facebook.com/rajann.poudel",
    "globsoft_url": "https://globsoft.vercel.app",
    "cv_url": "/static/Rajan-Poudel-cv.pdf",
    "hero_summary": (
        "First-year MBBS student at Chitwan Medical College, software developer, "
        "and founder of GlobSoft Tech. Available for web development, app development, "
        "software engineering roles, and science or programming instruction."
    ),
    "stats": [
        {"value": "10+", "label": "Projects Built"},
        {"value": "30+", "label": "Certifications"},
        {"value": "2", "label": "Published Papers"},
    ],
}

MARQUEE_ITEMS = [
    "Python",
    "Full-Stack Web Development",
    "Flask",
    "JavaScript",
    "Flutter",
    "MongoDB",
    "AI & LLM Integration",
    "Robotics & IoT",
    "Research & Publishing",
    "Teaching & Tutoring",
    "Medical Sciences",
]

FEATURED_PROJECTS = [
    {
        "id": "medinep",
        "title": "MediNep",
        "category": "Healthcare · Flask",
        "badge_tone": "purple",
        "size": "wide",
        "image": "/static/img/proj-medinep.jpg",
        "summary": "A telemedicine platform engineered with Flask to improve remote clinical access, built for the BIC Hackathon.",
        "stack": ["Python", "Flask", "HTML/CSS", "JavaScript"],
        "context": "BIC Hackathon",
        "details": (
            "MediNep connects patients with medical consultation workflows through a lightweight "
            "web interface built in Python and Flask. Designed around low-bandwidth accessibility "
            "for regional healthcare scenarios in Nepal."
        ),
    },
    {
        "id": "nepgpt",
        "title": "NepGPT",
        "category": "AI & LLM",
        "badge_tone": "mint",
        "size": "narrow",
        "image": "/static/img/proj-nepgpt.jpg",
        "summary": "A conversational AI assistant powered by the Google Gemini API.",
        "stack": ["Python", "Gemini API", "Web UI"],
        "context": "Personal Project",
        "details": (
            "NepGPT wraps large language model capabilities via the Gemini API into a clean, "
            "responsive chat interface tailored for fast Q&A, study support, and general productivity."
        ),
    },
    {
        "id": "eagleeye",
        "title": "EagleEye",
        "category": "AI · Security",
        "badge_tone": "violet",
        "size": "narrow",
        "image": "/static/img/proj-eagleeye.jpg",
        "summary": "An AI-powered crime detection web application created for Cyberutsav Hackathon.",
        "stack": ["Python", "Computer Vision", "Flask", "Web App"],
        "context": "Cyberutsav Hackathon",
        "details": (
            "EagleEye applies computer vision and automated alerting inside a web dashboard to "
            "assist in real-time incident detection and safety monitoring."
        ),
    },
    {
        "id": "ankurova-v5",
        "title": "Ankurova V.5.0",
        "category": "Robotics · Hardware",
        "badge_tone": "mint",
        "size": "wide",
        "image": "/static/img/proj-ankurova.svg",
        "summary": "A humanoid robot powered by Raspberry Pi, advancing custom robotics engineering.",
        "stack": ["Raspberry Pi", "Python", "Sensors", "Actuators"],
        "context": "Tech & Robotics Club",
        "details": (
            "Built on a Raspberry Pi compute core, Ankurova V.5.0 represents the fifth iteration "
            "of the Ankurova robotics line, integrating sensor feedback, motion control, and "
            "modular Python software."
        ),
    },
    {
        "id": "cyber-ninja",
        "title": "Cyber Ninja",
        "category": "Game Dev · Python",
        "badge_tone": "amber",
        "size": "half",
        "image": "/static/img/proj-cyberninja.jpg",
        "summary": "Runner-up game at the 22nd International Computer Olympiad.",
        "stack": ["Python", "Game Design", "Interactive Logic"],
        "context": "22nd Int'l Computer Olympiad",
        "details": (
            "An original game built in Python that earned Runner-up honors at the 22nd "
            "International Computer Olympiad, recognized for gameplay polish and execution."
        ),
    },
    {
        "id": "bill-splitter",
        "title": "Bill Splitter",
        "category": "Mobile · Flutter",
        "badge_tone": "rose",
        "size": "half",
        "image": "/static/img/proj-billsplitter.jpg",
        "summary": "A cross-platform Flutter app simplifying shared expense tracking among groups.",
        "stack": ["Flutter", "Dart", "Mobile UI"],
        "context": "Personal Project",
        "details": (
            "A utility mobile application built with Flutter that calculates fair expense splits "
            "and balances cleanly for friends, roommates, and student groups."
        ),
    },
]

MORE_PROJECTS = [
    {
        "title": "ThingFinder",
        "category": "Flask Web App",
        "summary": "A lost-and-found web platform built in Flask to help attendees recover misplaced items during fairs and campus events.",
    },
    {
        "title": "YouTube Downloader",
        "category": "Flask Web App",
        "summary": "A Python and Flask web utility supporting audio, video, and playlist downloads through a minimal browser interface.",
    },
    {
        "title": "Ankurova",
        "category": "Arduino Robotics",
        "summary": "An Arduino and FlySky FS-i6 radio-controlled combat robot built for competitive robotics demonstrations.",
    },
    {
        "title": "AnkuDrone",
        "category": "Embedded Systems",
        "summary": "A custom quadcopter drone engineered with Arduino and MPU-6050 gyroscope/accelerometer stabilization.",
    },
]

ABOUT_PILLARS = [
    {
        "icon": "ri-code-s-slash-line",
        "title": "Software Builder",
        "subtitle": "Python, Flask, web apps, APIs, and cross-platform Flutter tools.",
    },
    {
        "icon": "ri-file-text-line",
        "title": "Published Researcher",
        "subtitle": "Two ResearchGate papers with DOIs and science journal co-editor.",
    },
    {
        "icon": "ri-graduation-cap-line",
        "title": "Educator & Leader",
        "subtitle": "MBBS student teaching science, biology, math, and programming.",
    },
]

SKILL_PILLS = [
    {"label": "Python", "tone": "purple"},
    {"label": "Flask", "tone": "mint"},
    {"label": "HTML & CSS", "tone": "violet"},
    {"label": "JavaScript", "tone": "amber"},
    {"label": "MongoDB", "tone": "mint"},
    {"label": "REST APIs", "tone": "purple"},
    {"label": "Flutter", "tone": "rose"},
    {"label": "AI & Gemini API", "tone": "violet"},
    {"label": "Arduino", "tone": "amber"},
    {"label": "Raspberry Pi", "tone": "mint"},
    {"label": "Technical Writing", "tone": "purple"},
    {"label": "Research", "tone": "rose"},
    {"label": "Public Speaking", "tone": "violet"},
    {"label": "Project Management", "tone": "amber"},
]

SKILL_BARS = [
    {"name": "Python", "level": "Expert", "pct": 92},
    {"name": "Web Development", "level": "Expert", "pct": 90},
    {"name": "Leadership & Communication", "level": "Expert", "pct": 90},
    {"name": "Article Writing & Publishing", "level": "Expert", "pct": 88},
    {"name": "Research & Project Mgmt", "level": "Advanced", "pct": 84},
    {"name": "Flutter (Mobile)", "level": "Beginner", "pct": 42},
]

EXPERIENCE = [
    {
        "role": "Founder",
        "org": "GlobSoft Tech · Chitwan",
        "period": "Jun 2024 – Present",
        "summary": "Founded a technology startup overseeing product strategy, software engineering, and client delivery. Served 3 clients across web and digital solutions.",
        "kind": "experience",
    },
    {
        "role": "Regional Impact Leader & Executive Coordinator",
        "org": "Research to Empower (ReTE)",
        "period": "Aug 2024 – Sep 2025",
        "summary": "Directed regional initiatives promoting research literacy, methodology workshops, and student-led academic projects.",
        "kind": "experience",
    },
    {
        "role": "Sergeant-at-Arms",
        "org": "Interact Club of Ankuram (Rotary International) · Chitwan",
        "period": "Apr 2024 – Sep 2025",
        "summary": "Maintained meeting governance, organizational discipline, and coordination for Rotary-affiliated community service programs.",
        "kind": "experience",
    },
    {
        "role": "Internshala Student Partner",
        "org": "Internshala · India (Remote)",
        "period": "May 2024 – Jun 2024",
        "summary": "Connected students with internships and technical training while managing outreach campaigns and peer communication.",
        "kind": "experience",
    },
    {
        "role": "Python Intern",
        "org": "CodSoft · India (Remote)",
        "period": "May 2024 – Jun 2024",
        "summary": "Completed remote software engineering internship tasks, strengthening applied Python programming and problem-solving skills.",
        "kind": "experience",
    },
    {
        "role": "Co-Editor",
        "org": "Ankuram Academy · Chitwan",
        "period": "Apr 2024 – Jun 2024",
        "summary": "Co-edited the academic science journal Ank. Sci. High. (2024, Vol. 01, pp. 211–258), reviewing structure, clarity, and scientific rigor.",
        "kind": "experience",
    },
    {
        "role": "Communication Manager",
        "org": "TechDéfi · Chitwan",
        "period": "Mar 2024 – Apr 2024",
        "summary": "Led communications, participant coordination, and outreach for TechDéfi, a school-level hackathon in Nepal.",
        "kind": "experience",
    },
    {
        "role": "President, Tech & Robotics Club",
        "org": "Ankuram Academy · Chitwan",
        "period": "Apr 2023 – Apr 2024",
        "summary": "Led club operations, mentored student builders, and coordinated hardware/software exhibitions across the academic year.",
        "kind": "experience",
    },
    {
        "role": "Program Ambassador",
        "org": "IAAC, IYMC, ReTE, TheirWorld & IMUN",
        "period": "2023 – 2025",
        "summary": "Represented international science, mathematics, research, and youth policy programs through community outreach and peer engagement.",
        "kind": "experience",
    },
]

EDUCATION = [
    {
        "role": "Bachelor of Medicine & Bachelor of Surgery (MBBS)",
        "org": "Chitwan Medical College · Chitwan",
        "period": "Dec 2025 – Present",
        "summary": "First-year MBBS undergraduate focusing on foundational medical sciences and healthcare technology.",
        "kind": "education",
    },
    {
        "role": "+2 Science Stream (Higher Secondary)",
        "org": "Ankuram Academy · Chitwan",
        "period": "Apr 2023 – Apr 2025",
        "summary": "Completed higher secondary science education with a cumulative GPA of 3.70.",
        "kind": "education",
    },
    {
        "role": "Secondary Education Examination (SEE)",
        "org": "Ankuram Academy · Chitwan",
        "period": "Apr 2022 – Apr 2023",
        "summary": "Graduated with a GPA of 3.85.",
        "kind": "education",
    },
    {
        "role": "Basic Level Examination (BLE)",
        "org": "Ankuram Academy · Chitwan",
        "period": "Apr 2021 – Apr 2022",
        "summary": "Completed with a GPA of 3.96.",
        "kind": "education",
    },
]

PUBLICATIONS = [
    {
        "title": "Pythagorean Theorem Proof by Number Line Method",
        "doi": "10.13140/RG.2.2.23251.59685",
        "url": "https://doi.org/10.13140/RG.2.2.23251.59685",
        "summary": "A geometric-algebraic proof of the Pythagorean theorem formulated via number line analysis.",
    },
    {
        "title": "The Brittleness of Systematic Reasoning in Transformer LLMs",
        "doi": "10.13140/RG.2.2.32620.83840",
        "url": "https://doi.org/10.13140/RG.2.2.32620.83840",
        "summary": "An investigation into failure modes and reasoning consistency limitations in transformer-based large language models.",
    },
]

CERTIFICATIONS = [
    {"title": "CS50: Introduction to Computer Science", "issuer": "Harvard University", "year": "2024"},
    {"title": "Data Analysis with Python", "issuer": "freeCodeCamp", "year": "2024"},
    {"title": "MongoDB Developer's Toolkit: CRUD Mastery", "issuer": "GeeksforGeeks", "year": "2024"},
    {"title": "Applied Data Science with Python", "issuer": "IBM", "year": "2024"},
    {"title": "Industry 4.0", "issuer": "United Nations Industrial Development Organization (UNIDO)", "year": "2024"},
    {"title": "MongoDB with Python", "issuer": "Infosys", "year": "2024"},
    {"title": "Problem Solving (Intermediate)", "issuer": "HackerRank", "year": "2023"},
    {"title": "Programming Foundations", "issuer": "LinkedIn Learning", "year": "2023"},
    {"title": "Leadership Training", "issuer": "Ankuram Academy", "year": "2022"},
    {"title": "Python Essentials", "issuer": "Cisco", "year": "2022"},
    {"title": "How to Research Masterclass", "issuer": "Research to Empower (ReTE)", "year": "2021"},
    {"title": "Game Development Using Python", "issuer": "GUVI Geek Networks", "year": "2021"},
]

SERVICES = [
    {
        "icon": "ri-code-box-line",
        "tone": "purple",
        "title": "Web Development",
        "desc": "Responsive full-stack web applications using Python, Flask, JavaScript, HTML/CSS, and MongoDB.",
    },
    {
        "icon": "ri-smartphone-line",
        "tone": "mint",
        "title": "App Development",
        "desc": "Cross-platform mobile utilities built with Flutter, clean layouts, and reliable API integrations.",
    },
    {
        "icon": "ri-sparkling-2-line",
        "tone": "violet",
        "title": "AI & Automation",
        "desc": "LLM-powered assistants, Gemini API workflows, data processing, and custom Python automation.",
    },
    {
        "icon": "ri-book-open-line",
        "tone": "rose",
        "title": "Teaching & Tutoring",
        "desc": "Structured instruction in Python programming, web development, biology, science, and MBBS prep.",
    },
]

PROCESS_STEPS = [
    {"num": "01", "title": "Discover", "desc": "Clarify goals, constraints, target users, and concrete success criteria before writing code."},
    {"num": "02", "title": "Architect", "desc": "Map clean routes, data models, UI hierarchy, and maintainable technical structure."},
    {"num": "03", "title": "Build", "desc": "Implement responsive interfaces and reliable backend logic in focused, readable iterations."},
    {"num": "04", "title": "Verify", "desc": "Test edge cases, performance, accessibility, and cross-device behavior thoroughly."},
    {"num": "05", "title": "Deliver", "desc": "Deploy cleanly with documentation, SEO fundamentals, and clear handoff support."},
]

AWARDS = [
    {"title": "22nd Int'l Computer Olympiad", "meta": "Runner-up"},
    {"title": "IYMC & IAAC 2024", "meta": "Finalist"},
    {"title": "TechExpo 2080", "meta": "Title Champion"},
    {"title": "Tech Expo 2081", "meta": "Runner-up"},
    {"title": "Commitment Crusader", "meta": "Ankuram · 2023"},
    {"title": "Academic Excellence", "meta": "Little Star · 2020"},
]

LANGUAGES = [
    {"name": "Nepali", "level": "Full Professional Proficiency"},
    {"name": "English", "level": "Full Professional Proficiency"},
    {"name": "Hindi", "level": "Professional Working Proficiency"},
]

FAQS = [
    {
        "q": "Are you currently open to software roles or freelance projects?",
        "a": "Yes. I am actively open to web development, app development, software engineering internships, freelance projects, and remote technical roles.",
    },
    {
        "q": "Do you offer teaching or tutoring?",
        "a": "Yes. As a first-year MBBS student with a strong background in computer science and science education, I teach Python, web development fundamentals, biology, chemistry, physics, and exam preparation.",
    },
    {
        "q": "What technologies do you primarily work with?",
        "a": "My core stack centers on Python, Flask, HTML, CSS, JavaScript, MongoDB, REST APIs, and AI integrations (such as the Gemini API), alongside Flutter for mobile apps and Arduino/Raspberry Pi for hardware projects.",
    },
    {
        "q": "What is your academic background?",
        "a": "I am a first-year MBBS student at Chitwan Medical College (Dec 2025 – Present). Prior to medicine, I graduated in +2 Science from Ankuram Academy (GPA 3.70) and earned Harvard's CS50 certificate alongside 30+ courses.",
    },
    {
        "q": "How can someone leave a testimonial?",
        "a": "Colleagues, clients, students, and mentors can submit a testimonial anytime via the Testimonials section button or by scanning the shareable QR code linking directly to the submission form. Submissions are reviewed before publishing.",
    },
    {
        "q": "What is the best way to get in touch?",
        "a": "Use the contact form on this site or email info@rajan-poudel.com.np directly. I typically respond within 24 hours.",
    },
]
