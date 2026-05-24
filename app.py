from flask import Flask, request, jsonify, send_from_directory
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import requests
from bs4 import BeautifulSoup
import time
import re

app = Flask(__name__)

def create_driver():
    options = Options()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    service = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=options)

@app.route("/")
def home():
    return send_from_directory(".", "index.html")

@app.route("/test", methods=["POST"])
def test_url():
    data = request.json
    url = data.get("url", "").strip()
    checks = data.get("checks", [])

    if not url.startswith("http"):
        url = "https://" + url

    bugs = []
    summary = {"critical": 0, "warnings": 0, "passed": 0, "score": 100}

    driver = None
    try:
        driver = create_driver()
        driver.get(url)
        time.sleep(3)

        # ── VISUAL BUGS ──────────────────────────────
        if "visual" in checks:
            # Check page title
            if not driver.title or driver.title.strip() == "":
                bugs.append({"severity": "critical", "category": "visual",
                    "title": "Missing page title",
                    "description": "The page has no <title> tag. This hurts SEO and accessibility."})
            else:
                bugs.append({"severity": "pass", "category": "visual",
                    "title": "Page title present",
                    "description": f'Title found: "{driver.title}"'})

            # Check for images without alt text
            images = driver.find_elements(By.TAG_NAME, "img")
            bad_imgs = [img for img in images if not img.get_attribute("alt")]
            if bad_imgs:
                bugs.append({"severity": "warning", "category": "visual",
                    "title": f"{len(bad_imgs)} image(s) missing alt text",
                    "description": "Images without alt text break accessibility and hurt SEO."})
            else:
                bugs.append({"severity": "pass", "category": "visual",
                    "title": "All images have alt text",
                    "description": "Good! Every image has an alt attribute."})

            # Check viewport meta tag
            source = driver.page_source
            if "viewport" not in source:
                bugs.append({"severity": "warning", "category": "visual",
                    "title": "Missing viewport meta tag",
                    "description": "No viewport tag found. The site may look broken on mobile devices."})
            else:
                bugs.append({"severity": "pass", "category": "visual",
                    "title": "Viewport meta tag present",
                    "description": "Site is configured for mobile responsiveness."})

            # Check for console errors via JS
            logs = driver.get_log("browser")
            severe_logs = [l for l in logs if l["level"] == "SEVERE"]
            if severe_logs:
                bugs.append({"severity": "critical", "category": "visual",
                    "title": f"{len(severe_logs)} JavaScript console error(s)",
                    "description": "JS errors: " + " | ".join([l["message"][:100] for l in severe_logs[:3]])})
            else:
                bugs.append({"severity": "pass", "category": "visual",
                    "title": "No JavaScript console errors",
                    "description": "The browser console is clean."})

        # ── BROKEN LINKS ─────────────────────────────
        if "links" in checks:
            soup = BeautifulSoup(driver.page_source, "html.parser")
            anchors = soup.find_all("a", href=True)
            broken = []
            checked = 0
            for a in anchors[:20]:  # check up to 20 links
                href = a["href"]
                if href.startswith("http"):
                    try:
                        r = requests.head(href, timeout=5, allow_redirects=True)
                        if r.status_code == 404:
                            broken.append(href)
                        checked += 1
                    except:
                        broken.append(href)
                        checked += 1

            if broken:
                bugs.append({"severity": "critical", "category": "links",
                    "title": f"{len(broken)} broken link(s) found",
                    "description": "Broken URLs: " + ", ".join(broken[:5])})
            else:
                bugs.append({"severity": "pass", "category": "links",
                    "title": f"All {checked} links are working",
                    "description": "No 404 errors found in the checked links."})

            # Check for empty href links
            empty_links = soup.find_all("a", href=lambda h: h in ["#", "", None])
            if empty_links:
                bugs.append({"severity": "warning", "category": "links",
                    "title": f"{len(empty_links)} empty/placeholder link(s)",
                    "description": 'Links with href="#" or empty href found. These may be unfinished.'})
            else:
                bugs.append({"severity": "pass", "category": "links",
                    "title": "No empty links found",
                    "description": "All anchor tags have valid href values."})

        # ── FORM VALIDATION ───────────────────────────
        if "forms" in checks:
            forms = driver.find_elements(By.TAG_NAME, "form")
            if not forms:
                bugs.append({"severity": "info", "category": "forms",
                    "title": "No forms found on this page",
                    "description": "No <form> elements were detected to test."})
            else:
                bugs.append({"severity": "pass", "category": "forms",
                    "title": f"{len(forms)} form(s) found",
                    "description": "Forms are present on the page."})

                # Check inputs for labels
                inputs = driver.find_elements(By.CSS_SELECTOR, "input:not([type='hidden'])")
                unlabeled = []
                for inp in inputs:
                    inp_id = inp.get_attribute("id")
                    inp_placeholder = inp.get_attribute("placeholder")
                    inp_aria = inp.get_attribute("aria-label")
                    if not inp_id and not inp_placeholder and not inp_aria:
                        unlabeled.append(inp)
                if unlabeled:
                    bugs.append({"severity": "warning", "category": "forms",
                        "title": f"{len(unlabeled)} input(s) missing labels",
                        "description": "Form inputs without labels or placeholders hurt usability and accessibility."})
                else:
                    bugs.append({"severity": "pass", "category": "forms",
                        "title": "All inputs have labels or placeholders",
                        "description": "Good form accessibility."})

                # Check for password fields without autocomplete off
                pwd_fields = driver.find_elements(By.CSS_SELECTOR, "input[type='password']")
                for pwd in pwd_fields:
                    if pwd.get_attribute("autocomplete") != "off":
                        bugs.append({"severity": "warning", "category": "forms",
                            "title": "Password field missing autocomplete=off",
                            "description": "Password inputs should have autocomplete='off' for security."})

        # ── PERFORMANCE ───────────────────────────────
        if "perf" in checks:
            nav = driver.execute_script("""
                var t = window.performance.timing;
                return {
                    load: t.loadEventEnd - t.navigationStart,
                    dom: t.domContentLoadedEventEnd - t.navigationStart,
                    ttfb: t.responseStart - t.navigationStart
                }
            """)

            load_time = nav.get("load", 0)
            dom_time = nav.get("dom", 0)
            ttfb = nav.get("ttfb", 0)

            if load_time > 5000:
                bugs.append({"severity": "critical", "category": "performance",
                    "title": f"Very slow page load: {load_time}ms",
                    "description": "Page took over 5 seconds to load. Users will likely leave."})
            elif load_time > 3000:
                bugs.append({"severity": "warning", "category": "performance",
                    "title": f"Slow page load: {load_time}ms",
                    "description": "Page load is between 3-5 seconds. Consider optimizing images and scripts."})
            else:
                bugs.append({"severity": "pass", "category": "performance",
                    "title": f"Good page load time: {load_time}ms",
                    "description": "Page loaded in under 3 seconds."})

            if ttfb > 600:
                bugs.append({"severity": "warning", "category": "performance",
                    "title": f"Slow server response (TTFB): {ttfb}ms",
                    "description": "Time to First Byte is high. Your server may be slow."})
            else:
                bugs.append({"severity": "pass", "category": "performance",
                    "title": f"Good server response time: {ttfb}ms",
                    "description": "Server responded quickly."})

            # Check number of scripts
            scripts = driver.find_elements(By.TAG_NAME, "script")
            if len(scripts) > 20:
                bugs.append({"severity": "warning", "category": "performance",
                    "title": f"Too many script tags: {len(scripts)}",
                    "description": "Excessive scripts slow page load. Consider bundling them."})
            else:
                bugs.append({"severity": "pass", "category": "performance",
                    "title": f"Reasonable number of scripts: {len(scripts)}",
                    "description": "Script count looks fine."})

        # Calculate summary
        for bug in bugs:
            if bug["severity"] == "critical":
                summary["critical"] += 1
                summary["score"] -= 15
            elif bug["severity"] == "warning":
                summary["warnings"] += 1
                summary["score"] -= 5
            elif bug["severity"] == "pass":
                summary["passed"] += 1

        summary["score"] = max(0, min(100, summary["score"]))

    except Exception as e:
        bugs.append({"severity": "critical", "category": "visual",
            "title": "Could not load the page",
            "description": str(e)})
        summary["critical"] = 1
        summary["score"] = 0
    finally:
        if driver:
            driver.quit()

    return jsonify({"url": url, "bugs": bugs, "summary": summary})


if __name__ == "__main__":
    app.run(debug=True)