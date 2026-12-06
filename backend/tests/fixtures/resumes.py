"""Sample resume PDFs, built at test time with PyMuPDF (no binary files in git).

Three real-world layouts:
- classic:  LaTeX-style (bold headings, right-aligned dates, hidden links, wrapped bullets)
- plain:    Word-style with no bold at all, dash bullets, URLs written as text
- twoline:  company and role on separate lines, dates on their own line, no bullets
Plus broken inputs: scanned (image only), encrypted, too many pages.
All people and companies are made up.
"""

import pymupdf

CSS = """
body { font-family: sans-serif; font-size: 10pt; }
h2 { font-size: 11pt; margin: 8pt 0 2pt 0; }
p { margin: 0; }
ul { margin: 0 0 2pt 0; }
td { padding: 0; }
"""


def _pdf_from_html(pages: list[str], css: str = CSS) -> bytes:
    doc = pymupdf.open()
    for html in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_htmlbox(pymupdf.Rect(40, 36, 555, 810), html, css=css)
    data = doc.tobytes()
    doc.close()
    return data


def classic() -> bytes:
    return _pdf_from_html(
        [
            """
<p style="text-align:center;font-size:18pt"><b>ADA LOVELACE</b></p>
<p style="text-align:center">+91 98765 43210 | ada.lovelace@example.com |
 <a href="https://www.linkedin.com/in/ada-lovelace-dev/">LinkedIn</a> |
 <a href="https://github.com/adalove/heisenbug">GitHub</a></p>
<h2>EDUCATION</h2>
<table width="100%"><tr><td><b>Indian Institute of Information Technology, Nagpur</b></td>
<td style="text-align:right">Nov 2023 – May 2027</td></tr></table>
<p>B.Tech in Electronics and Communication Engineering; CGPA: 8.62/10</p>
<h2>EXPERIENCE</h2>
<table width="100%"><tr><td><b>Software Engineering Intern</b></td>
<td style="text-align:right">May 2025 – Jul 2025</td></tr></table>
<p><i>Acme Analytics, Bengaluru</i></p>
<ul><li>Built a retrieval pipeline over 40k support tickets that cut first-response time by 30% for the on-call team and their customers.</li>
<li>Tech Stack: Python, FastAPI, PostgreSQL</li></ul>
<h2>PROJECTS</h2>
<table width="100%"><tr><td><b>Heisenbug</b> | Python, LangGraph, Docker</td>
<td style="text-align:right">Jan 2025 – Present</td></tr></table>
<ul><li>Agent that reproduces flaky bugs and writes a minimal failing test for each one it finds in a repository.</li>
<li>Used by 3 student teams.</li></ul>
<p><b>Job Applier</b> | React, TypeScript</p>
<ul><li>Personal job tracker with Excel sync.</li></ul>
<h2>TECHNICAL SKILLS</h2>
<p><b>Languages:</b> Python, C++, JavaScript, SQL</p>
<p><b>Frameworks:</b> React, FastAPI, LangChain</p>
<p><b>Developer Tools:</b> Git, Docker, Linux</p>
<h2>ACHIEVEMENTS</h2>
<ul><li>Winner, Smart India Hackathon 2024 (team of 6)</li>
<li>Ranked in top 2% of JEE Main 2023</li></ul>
"""
        ]
    )


def plain() -> bytes:
    css = CSS + "b, h2 { font-weight: normal; }"
    return _pdf_from_html(
        [
            """
<p>Bob Builder</p>
<p>Pune, India | bob.builder@example.org | +1 (415) 555-0134</p>
<p>github.com/bobbuilds | linkedin.com/in/bob-b | leetcode.com/bobb | bobbuilds.dev</p>
<h2>Professional Summary</h2>
<p>Backend developer who enjoys making slow systems fast.</p>
<h2>Work Experience</h2>
<p>Backend Developer Intern at Globex, Pune (Jun 2024 - Aug 2024)</p>
<p>- Rewrote the billing export job in Go, 4x faster.</p>
<p>- Added integration tests for the payments service.</p>
<h2>Academic Projects</h2>
<p>Chat Server</p>
<p>- Real-time chat over WebSockets with Redis pub/sub.</p>
<p>- Technologies: Node.js, Redis, WebSockets</p>
<h2>Academic Details</h2>
<p>B.E. in Computer Science, 2020 - 2024</p>
<p>Pune Institute of Computer Technology</p>
<p>CGPA: 8.1/10</p>
<p>Class XII, 2020</p>
<p>Delhi Public School, Pune</p>
<p>Percentage: 92%</p>
<h2>Skills</h2>
<p>Go, Python (Advanced), PostgreSQL, Redis, Docker, Kubernetes</p>
<h2>Certifications</h2>
<p>- AWS Certified Cloud Practitioner, Mar 2023</p>
""",
        ],
        css=css,
    )


def twoline() -> bytes:
    return _pdf_from_html(
        [
            """
<p style="font-size:16pt"><b>Chandra Rao</b></p>
<p>chandra.rao@example.net</p>
<p>Hyderabad, Telangana</p>
<h2>Summary</h2>
<p>Final-year student focused on efficient machine learning systems.</p>
<h2>Internships</h2>
<p><b>Initech Labs</b></p>
<p>Machine Learning Intern</p>
<p>Jan 2024 – Apr 2024</p>
<ul><li>Trained a classifier for invoice fields with 94% accuracy.</li></ul>
<p><b>Hooli</b></p>
<p>Research Assistant</p>
<p>2023</p>
<ul><li>Benchmarked quantised models on edge devices.</li></ul>
<h2>Education</h2>
<p><b>National Institute of Technology, Warangal</b> — M.Tech (Computer Science), 2023 – 2025, CGPA 9.1</p>
<h2>Skills &amp; Tools</h2>
<ul><li>PyTorch, scikit-learn, Pandas</li><li>Git | Linux</li></ul>
<h2>Awards</h2>
<p>Best Paper Award, IEEE Student Conference 2024</p>
<p>Dean's List 2023</p>
"""
        ]
    )


def scanned() -> bytes:
    """An image of a page with no text layer, like a phone scan."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 280), False)
    pix.clear_with(200)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def encrypted() -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret resume")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    doc.close()
    return data


def many_pages(n: int = 11) -> bytes:
    doc = pymupdf.open()
    for i in range(n):
        doc.new_page().insert_text((72, 72), f"page {i}")
    data = doc.tobytes()
    doc.close()
    return data
