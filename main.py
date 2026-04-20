import time
import os
import random
from playwright.sync_api import sync_playwright
from filter import is_lead
from dotenv import load_dotenv

load_dotenv()

USERNAME = os.getenv("REDDIT_USERNAME")
PASSWORD = os.getenv("REDDIT_PASSWORD")

SUBREDDIT_URL = "https://www.reddit.com/r/startups/new/"
SESSION_FILE = "state.json"


def human_delay(min_s=2, max_s=5):
    time.sleep(random.uniform(min_s, max_s))


def login(page, context):
    print("🔐 Logging in via form...")
    page.goto("https://www.reddit.com/login")
    human_delay(3, 5)
    page.wait_for_load_state("networkidle")
    human_delay(1, 2)

    page.evaluate("""
        document.querySelector('faceplate-text-input#login-username')
            .shadowRoot.querySelector('input').value = '';
    """)
    page.evaluate("""
        document.querySelector('faceplate-text-input#login-username')
            .shadowRoot.querySelector('input').focus();
    """)
    human_delay(0.3, 0.7)
    page.keyboard.type(USERNAME, delay=80)
    human_delay(0.5, 1)

    page.evaluate("""
        document.querySelector('faceplate-text-input#login-password')
            .shadowRoot.querySelector('input').focus();
    """)
    human_delay(0.3, 0.7)
    page.keyboard.type(PASSWORD, delay=80)
    human_delay(1, 2)

    try:
        page.wait_for_function(
            """() => {
                const btn = document.querySelector('button.login');
                return btn && !btn.disabled;
            }""",
            timeout=15000
        )
    except Exception as e:
        print(f"⚠️ Button wait failed: {e}")

    human_delay(0.5, 1)
    page.evaluate("document.querySelector('button.login').click();")

    try:
        page.wait_for_url(lambda url: "login" not in url, timeout=30000)
    except:
        print("⚠️ Login redirect timed out.")
        return

    page.wait_for_load_state("networkidle")
    print("✅ Logged in")
    context.storage_state(path=SESSION_FILE)


def is_logged_in(page):
    page.goto("https://www.reddit.com/")
    human_delay(2, 3)
    try:
        page.wait_for_selector("a[href='/login/']", timeout=4000)
        return False
    except:
        return True


def get_post_title(post):
    # Try aria-label first (usually full title)
    try:
        title = post.locator("a[slot='full-post-link']").first.get_attribute("aria-label")
        if title and title.strip():
            return title.strip()
    except:
        pass

    # Try inner text of the link
    try:
        title = post.locator("a[slot='full-post-link']").first.inner_text()
        if title and title.strip():
            return title.strip()
    except:
        pass

    # Try shreddit-post title attribute
    try:
        title = post.get_attribute("post-title")
        if title and title.strip():
            return title.strip()
    except:
        pass

    # Try h1/h2/h3 inside the post card
    try:
        title = post.locator("h1, h2, h3").first.inner_text()
        if title and title.strip():
            return title.strip()
    except:
        pass

    # Last resort: URL slug (old truncated behavior)
    try:
        href = post.locator("a[slot='full-post-link']").first.get_attribute("href") or ""
        parts = [p for p in href.split("/") if p]
        if len(parts) >= 4:
            return parts[-1].replace("-", " ").strip()
    except:
        pass

    return "(no title)"

# 🔥 FIXED: robust activation
def activate_comment_box(page):
    print("🖱 Activating comment box...")

    # Ensure comments section is in view
    page.mouse.wheel(0, 1500)
    time.sleep(1.5)

    # Strategy 1: visible text click
    try:
        btn = page.locator("text=Join the conversation").first
        btn.wait_for(state="visible", timeout=5000)
        btn.click()
        time.sleep(1.5)
        print("✅ Activated via visible text")
        return
    except Exception as e:
        print(f"⚠️ Text click failed: {e}")

    # Strategy 2: visible faceplate only
    try:
        elems = page.locator("faceplate-textarea-input")
        count = elems.count()
        print(f"🔍 Found {count} textarea candidates")

        for i in range(count):
            el = elems.nth(i)
            try:
                if el.is_visible():
                    print(f"👉 Clicking visible textarea index {i}")
                    el.click()
                    time.sleep(1.5)
                    return
            except:
                continue
    except Exception as e:
        print(f"⚠️ faceplate fallback failed: {e}")

    # Strategy 3: JS fallback
    print("⚠️ Falling back to JS click")
    page.evaluate("""
        () => {
            const all = Array.from(document.querySelectorAll("faceplate-textarea-input"));
            for (const el of all) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {
                    el.click();
                    break;
                }
            }
        }
    """)
    time.sleep(2)


# 🔥 FIXED: wait for visible editor
def wait_for_visible_editor(page):
    print("⏳ Waiting for visible Lexical editor...")

    page.wait_for_function(
        """() => {
            const els = document.querySelectorAll(
                "div[data-lexical-editor='true'][contenteditable='true']"
            );

            for (const el of els) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {
                    return true;
                }
            }
            return false;
        }""",
        timeout=15000
    )

    print("✅ Editor is visible")


# 🔥 FIXED: safe editor selection
def get_visible_editor(page):
    editors = page.locator("div[data-lexical-editor='true'][contenteditable='true']")
    count = editors.count()

    for i in range(count):
        el = editors.nth(i)
        try:
            if el.is_visible():
                return el
        except:
            continue

    raise Exception("No visible editor found")


def post_comment(page, reply):
    page.wait_for_load_state("domcontentloaded")
    human_delay(2, 3)

    activate_comment_box(page)
    wait_for_visible_editor(page)

    editor = get_visible_editor(page)

    # click with retry
    for attempt in range(3):
        try:
            editor.click(timeout=3000)
            break
        except:
            print(f"⚠️ Click retry {attempt+1}")
            time.sleep(1)
    else:
        raise Exception("Could not click editor")

    time.sleep(0.5)

    # verify focus
    is_focused = page.evaluate("""
        () => {
            const editor = document.querySelector(
                "div[data-lexical-editor='true'][contenteditable='true']"
            );
            return document.activeElement === editor ||
                   editor.contains(document.activeElement);
        }
    """)
    print(f"🎯 Editor focused: {is_focused}")

    # type message
    for char in reply:
        page.keyboard.type(char)
        time.sleep(random.uniform(0.03, 0.07))

    human_delay(0.5, 1)

    # verify content
    content = page.evaluate("""
        () => {
            const els = document.querySelectorAll(
                "div[data-lexical-editor='true'][contenteditable='true']"
            );
            for (const el of els) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {
                    return el.innerText.trim();
                }
            }
            return '';
        }
    """)
    print(f"📝 Editor content: '{content}'")

    if not content:
        page.screenshot(path="debug_typing_fail.png")
        raise Exception("Text not entered — check debug_typing_fail.png")

    # submit
    human_delay(0.5, 1)
    submitted = page.evaluate("""
        () => {
            const btn = document.querySelector(
                "button[slot='submit-button'][type='submit']"
            );
            if (!btn) return 'not_found';
            if (btn.disabled) return 'disabled';
            btn.click();
            return 'clicked';
        }
    """)
    print(f"🚀 Submit: {submitted}")

    if submitted in ('disabled', 'not_found'):
        human_delay(1, 2)
        page.evaluate("""
            () => {
                const btn = document.querySelector(
                    "button[slot='submit-button'][type='submit']"
                );
                if (btn) btn.click();
            }
        """)

    print("✅ Comment posted")


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        if os.path.exists(SESSION_FILE):
            print("♻️ Using saved session")
            context = browser.new_context(storage_state=SESSION_FILE)
        else:
            context = browser.new_context()

        page = context.new_page()

        if os.path.exists(SESSION_FILE):
            if not is_logged_in(page):
                print("⚠️ Session expired, logging in again...")
                os.remove(SESSION_FILE)
                login(page, context)
        else:
            login(page, context)

        print("🌍 Opening subreddit...")
        page.goto(SUBREDDIT_URL)
        human_delay(3, 6)

        for _ in range(2):
            page.mouse.wheel(0, 2000)
            human_delay(2, 3)

        posts = page.locator("article")
        count = posts.count()
        print(f"📊 Found {count} posts")

        for i in range(min(count, 5)):
            try:
                post = posts.nth(i)
                title = get_post_title(post)
                print(f"\n📝 Post: {title}")

                if not is_lead(title):
                    print("⏭ Skipped (not a lead)")
                    continue

                print("🔥 Lead detected")
                post.locator("a[slot='full-post-link']").first.click()
                human_delay(3, 5)

                reply = "Wow! that's interesting!"
                print("💬 Reply:", reply)

                post_comment(page, reply)

                human_delay(10, 15)
                page.go_back()
                human_delay(3, 5)

            except Exception as e:
                print(f"❌ Error on post {i}: {e}")
                page.screenshot(path=f"debug_error_{i}.png")
                try:
                    page.go_back()
                except:
                    pass
                human_delay(3, 5)

        browser.close()


if __name__ == "__main__":
    run()