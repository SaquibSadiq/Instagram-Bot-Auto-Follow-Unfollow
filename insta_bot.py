import glob
import json
import math
import os
import random
import time
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

try:
    import msvcrt
except ImportError:
    msvcrt = None

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# --- PATH-FREE DIRECTORY LAYOUT ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL_DATA_DIR = os.path.join(BASE_DIR, "universal data")
STATE_FILE = os.path.join(BASE_DIR, "bot_state.json")
DEFAULT_BATCH_SIZE = 30
ACTIVE_ACCOUNT = "default"

NON_PROFILE_SLUGS = {
    "p", "reel", "reels", "stories", "explore",
    "accounts", "direct", "tv", "legal", "about", "help",
}

MODES = {
    "follow": {
        "label": "Follow Bot",
        "result_dir": os.path.join(BASE_DIR, "result-follow"),
        "skip_file": "blacklist.txt",
        "skip_header": "# Paste usernames or URLs you NEVER want to follow below this line:\n",
        "skip_label": "Blacklisted (Ignored)",
        "skip_short": "Blacklisted Skipped",
    },
    "unfollow": {
        "label": "Unfollow Bot",
        "result_dir": os.path.join(BASE_DIR, "result-unfollow"),
        "skip_file": "whitelist.txt",
        "skip_header": "# Paste usernames or URLs you NEVER want to unfollow below this line:\n",
        "skip_label": "Whitelisted (Ignored)",
        "skip_short": "Whitelisted Skipped",
    },
}

ACTION_BUTTON_XPATH = (
    "//button[.//div[text()='Following']] | "
    "//button[text()='Following'] | "
    "//button[contains(., 'Following')] | "
    "//button[.//div[text()='Follow']] | "
    "//button[text()='Follow'] | "
    "//button[.//div[text()='Follow Back']] | "
    "//button[text()='Follow Back'] | "
    "//button[.//div[text()='Requested']] | "
    "//button[text()='Requested']"
)


class _InstaLinkParser(HTMLParser):
    """Extract Instagram profile URLs from Instagram export HTML files."""

    def __init__(self):
        super().__init__()
        self.urls = []
        self._seen = set()

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        for name, value in attrs:
            if name.lower() == "href" and value and "instagram.com" in value.lower():
                url = extract_profile_url(value)
                if url and url not in self._seen:
                    self._seen.add(url)
                    self.urls.append(url)


def extract_profile_url(raw):
    """Normalize a username or Instagram URL (including /_u/ export links)."""
    clean = raw.strip()
    if not clean or clean.startswith("#"):
        return ""
    if clean.startswith("http"):
        parsed = urlparse(clean)
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return ""
        if parts[0] == "_u" and len(parts) >= 2:
            username = parts[1]
        else:
            username = parts[0]
    else:
        username = clean.lstrip("@").strip().rstrip("/")

    username = username.strip()
    if not username or username.lower() in NON_PROFILE_SLUGS:
        return ""
    return f"https://www.instagram.com/{username}"


def extract_handle(url):
    """Return @username from an Instagram profile URL."""
    return "@" + url.rstrip("/").split("/")[-1]


def set_active_account(account_name):
    """Configure universal data, result folders, and Chrome profile for an account."""
    global ACTIVE_ACCOUNT, UNIVERSAL_DATA_DIR
    clean = "".join(c for c in account_name.strip() if c.isalnum() or c in ("-", "_")) or "default"
    ACTIVE_ACCOUNT = clean
    suffix = "" if clean == "default" else f"_{clean}"
    UNIVERSAL_DATA_DIR = os.path.join(BASE_DIR, f"universal data{suffix}")
    MODES["follow"]["result_dir"] = os.path.join(BASE_DIR, f"result-follow{suffix}")
    MODES["unfollow"]["result_dir"] = os.path.join(BASE_DIR, f"result-unfollow{suffix}")
    ensure_structure()


def get_profile_dir():
    """Locate or create Chrome's InstaBotProfile folder relative to the project."""
    suffix = "" if ACTIVE_ACCOUNT == "default" else f"_{ACTIVE_ACCOUNT}"
    folder_name = f"InstaBotProfile{suffix}"
    local_profile = os.path.join(BASE_DIR, folder_name)
    parent_profile = os.path.join(os.path.dirname(BASE_DIR), folder_name)
    if os.path.exists(local_profile):
        return local_profile
    return parent_profile if os.path.exists(parent_profile) else local_profile


def ensure_structure():
    """Create universal data and result folders with required files if missing."""
    os.makedirs(UNIVERSAL_DATA_DIR, exist_ok=True)
    for cfg in MODES.values():
        rdir = cfg["result_dir"]
        os.makedirs(rdir, exist_ok=True)
        for fname in ("success.txt", "failed.txt"):
            fpath = os.path.join(rdir, fname)
            if not os.path.exists(fpath):
                open(fpath, "w", encoding="utf-8").close()
        skip_path = os.path.join(rdir, cfg["skip_file"])
        if not os.path.exists(skip_path):
            with open(skip_path, "w", encoding="utf-8") as f:
                f.write(cfg["skip_header"])


def resolve_data_files(filename):
    """Find data file(s) in universal data/, merging followers.html and followers_*.html."""
    if filename == "followers.html":
        candidates = []
        exact = os.path.join(UNIVERSAL_DATA_DIR, "followers.html")
        if os.path.exists(exact):
            candidates.append(exact)
        numbered = sorted(glob.glob(os.path.join(UNIVERSAL_DATA_DIR, "followers_*.html")))
        for path in numbered:
            if path not in candidates:
                candidates.append(path)
        return candidates
    path = os.path.join(UNIVERSAL_DATA_DIR, filename)
    return [path] if os.path.exists(path) else []


def parse_instagram_html(filename):
    """Parse one or more HTML files inside universal data/ into unique canonical URLs."""
    filepaths = resolve_data_files(filename)
    if not filepaths:
        return None
    parser = _InstaLinkParser()
    for filepath in filepaths:
        with open(filepath, "r", encoding="utf-8-sig", errors="ignore") as f:
            parser.feed(f.read())
    return parser.urls


def load_skip_urls(cfg):
    """Load whitelist/blacklist URLs from the mode's result folder."""
    path = os.path.join(cfg["result_dir"], cfg["skip_file"])
    urls = set()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                url = extract_profile_url(line)
                if url:
                    urls.add(url)
    return urls


def load_logged_urls(cfg, filename):
    """Load processed URLs from success.txt or failed.txt."""
    path = os.path.join(cfg["result_dir"], filename)
    logged = set()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                if "] " in line:
                    url = extract_profile_url(line.split("] ", 1)[1])
                    if url:
                        logged.add(url)
    return logged


def update_success_log(cfg, profile, current_time):
    """Append profile to success.txt and remove it from failed.txt if present."""
    success_path = os.path.join(cfg["result_dir"], "success.txt")
    failed_path = os.path.join(cfg["result_dir"], "failed.txt")
    with open(success_path, "a", encoding="utf-8") as f:
        f.write(f"[{current_time}] {profile}\n")
    if os.path.exists(failed_path):
        with open(failed_path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
        with open(failed_path, "w", encoding="utf-8") as f:
            for line in lines:
                if f"] {profile}\n" not in line and f"] {profile}/\n" not in line:
                    f.write(line)


def update_failed_log(cfg, profile, current_time):
    """Record or update profile in failed.txt without duplicates."""
    failed_path = os.path.join(cfg["result_dir"], "failed.txt")
    lines = []
    if os.path.exists(failed_path):
        with open(failed_path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
    with open(failed_path, "w", encoding="utf-8") as f:
        for line in lines:
            if f"] {profile}\n" not in line and f"] {profile}/\n" not in line:
                f.write(line)
        f.write(f"[{current_time}] {profile}\n")


# --- PERSISTENT STATE MEMORY ---
def load_state():
    """Load saved session state from bot_state.json."""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
    return {"last_mode": None, "modes": {}}


def save_state(state):
    """Persist session state to bot_state.json."""
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def record_progress(state, mode_key, profile_url, status, batch_size, source_file=None):
    """Remember the last run mode, profile, status, batch size, and source."""
    state["last_mode"] = mode_key
    m_state = state.setdefault("modes", {}).setdefault(mode_key, {})
    m_state["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    m_state["last_profile"] = profile_url
    m_state["last_status"] = status
    m_state["batch_size"] = batch_size
    if source_file:
        m_state["source_file"] = source_file
    save_state(state)


# --- TARGET LOADING ---
def wait_for_html_files(required_files):
    """Prompt the user until all required HTML files exist and contain profiles."""
    while True:
        parsed = {}
        missing_or_empty = []
        for fname in required_files:
            urls = parse_instagram_html(fname)
            if not urls:
                missing_or_empty.append((fname, "missing" if urls is None else "empty / no links found"))
            else:
                parsed[fname] = urls

        if not missing_or_empty:
            return parsed

        print("\n" + "=" * 54)
        print("⚠️  ACTION REQUIRED: Missing or empty data in 'universal data'")
        for fname, reason in missing_or_empty:
            print(f"   - {fname}: {reason}")
        print("\n1. Open the 'universal data' folder.")
        display_files = [
            "followers.html / followers_1.html" if f == "followers.html" else f
            for f in required_files
        ]
        print("2. Paste your Instagram export file(s): " + ", ".join(display_files))
        print("=" * 54)

        ready = input("Have you pasted the file(s)? (y/n): ").strip().lower()
        if ready == "n":
            return None


def resolve_unfollow_targets(state):
    """Ask CLI user to unfollow non-followers only or everyone in following.html."""
    saved_opt = state.get("modes", {}).get("unfollow", {}).get("source_file")
    labels = {
        "non_followers": "Non-followers only",
        "everyone": "Everyone in following.html",
    }
    default_hint = f" [Enter = {labels[saved_opt]}]" if saved_opt in labels else ""

    while True:
        print("\n" + "-" * 54)
        print("📤 UNFOLLOW MODE SELECTION")
        print(" [1] Unfollow only non-followers (following - followers)")
        print(" [2] Unfollow EVERYONE (all of following.html)")
        print(" [B] Back to main menu")
        choice = input(f"Choose option (1 / 2 / B){default_hint}: ").strip().lower()

        if choice == "" and saved_opt in labels:
            chosen_opt = saved_opt
            break
        if choice == "1":
            chosen_opt = "non_followers"
            break
        if choice == "2":
            chosen_opt = "everyone"
            break
        if choice in ("b", "back"):
            return None, {}
        print("❌ Invalid choice. Enter 1, 2, or B.")

    if chosen_opt == "everyone":
        data = wait_for_html_files(["following.html"])
        if data is None:
            return None, {}
        following = data["following.html"]
        return following, {
            "source_desc": "following.html (Unfollow everyone)",
            "source_file": chosen_opt,
            "following_count": len(following),
        }

    data = wait_for_html_files(["followers.html", "following.html"])
    if data is None:
        return None, {}
    followers = set(data["followers.html"])
    following = data["following.html"]
    not_following_back = [u for u in following if u not in followers]
    meta = {
        "source_desc": "following.html - followers.html (Not following back)",
        "source_file": chosen_opt,
        "following_count": len(following),
        "followers_count": len(followers),
    }
    return not_following_back, meta


def resolve_follow_targets(state):
    """Ask CLI user whether to follow from followers.html or following.html."""
    saved_source = state.get("modes", {}).get("follow", {}).get("source_file")
    default_hint = f" [Enter = {saved_source}]" if saved_source else ""

    while True:
        print("\n" + "-" * 54)
        print("📥 FOLLOW SOURCE SELECTION")
        print(" [1] Follow everyone from followers.html")
        print(" [2] Follow everyone from following.html")
        print(" [B] Back to main menu")
        choice = input(f"Choose source (1 / 2 / B){default_hint}: ").strip().lower()

        if choice == "" and saved_source in ("followers.html", "following.html"):
            chosen_file = saved_source
            break
        if choice == "1":
            chosen_file = "followers.html"
            break
        if choice == "2":
            chosen_file = "following.html"
            break
        if choice in ("b", "back"):
            return None, {}
        print("❌ Invalid choice. Enter 1, 2, or B.")

    data = wait_for_html_files([chosen_file])
    if data is None:
        return None, {}
    return data[chosen_file], {"source_desc": chosen_file, "source_file": chosen_file}


def get_mode_overview(mode_key, state):
    """Compute quick stats for the hub menu without blocking on missing files."""
    cfg = MODES[mode_key]
    success_urls = load_logged_urls(cfg, "success.txt")
    failed_urls = load_logged_urls(cfg, "failed.txt")
    skip_urls = load_skip_urls(cfg)
    processed = success_urls.union(failed_urls)

    if mode_key == "unfollow":
        unfollow_opt = state.get("modes", {}).get("unfollow", {}).get("source_file", "non_followers")
        following = parse_instagram_html("following.html") or []
        if unfollow_opt == "everyone":
            targets = following
        else:
            followers = parse_instagram_html("followers.html") or []
            if followers and following:
                f_set = set(followers)
                targets = [u for u in following if u not in f_set]
            else:
                targets = []
    else:
        src = state.get("modes", {}).get("follow", {}).get("source_file", "followers.html")
        targets = parse_instagram_html(src) or []

    remaining = sum(1 for u in targets if u not in processed and u not in skip_urls) if targets else None
    return {
        "remaining": remaining,
        "success": len(success_urls),
        "failed": len(failed_urls),
    }


def select_mode_menu(state):
    """Display the hub menu showing progress and last-stopped info for both bots."""
    while True:
        follow_stats = get_mode_overview("follow", state)
        unfollow_stats = get_mode_overview("unfollow", state)
        last_mode = state.get("last_mode")

        print("\n" + "=" * 58)
        print(f"🤖 INSTAGRAM BOT HUB  [Account: {ACTIVE_ACCOUNT}]")
        print("=" * 58)

        if last_mode in MODES:
            m_state = state.get("modes", {}).get(last_mode, {})
            last_prof = m_state.get("last_profile")
            last_ts = m_state.get("last_run", "")
            if last_prof:
                print(
                    f"🕒 Last stopped: {MODES[last_mode]['label']} "
                    f"at {extract_handle(last_prof)} ({last_ts})"
                )
            else:
                print(f"🕒 Last used: {MODES[last_mode]['label']}")

        f_rem = str(follow_stats["remaining"]) if follow_stats["remaining"] is not None else "Needs HTML"
        u_rem = str(unfollow_stats["remaining"]) if unfollow_stats["remaining"] is not None else "Needs HTML"

        print("-" * 58)
        print(
            f" [1] Follow Bot   | Remaining: {f_rem:<10} | "
            f"Done: {follow_stats['success']:<4} | Failed: {follow_stats['failed']}"
        )
        print(
            f" [2] Unfollow Bot | Remaining: {u_rem:<10} | "
            f"Done: {unfollow_stats['success']:<4} | Failed: {unfollow_stats['failed']}"
        )
        print(" [3] Live Scrape Followers/Following (No ZIP needed)")
        print(" [A] Switch / Add Account")
        print(" [Q] Quit")
        print("=" * 58)

        default_hint = f" [Enter = {MODES[last_mode]['label']}]" if last_mode in MODES else ""
        choice = input(f"Choose mode (1 / 2 / 3 / A / Q){default_hint}: ").strip().lower()

        if choice == "" and last_mode in MODES:
            return last_mode
        if choice in ("1", "f", "follow"):
            return "follow"
        if choice in ("2", "u", "unfollow"):
            return "unfollow"
        if choice == "3":
            return "scrape"
        if choice == "a":
            return "account"
        if choice in ("q", "quit", "exit"):
            return None
        print("❌ Invalid choice. Enter 1, 2, 3, A, or Q.")


# --- SELENIUM PROFILE ACTIONS ---
def count_today_actions(cfg):
    """Return (today_success, today_fail) from the mode's log files."""
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_success = 0
    today_fail = 0
    success_path = os.path.join(cfg["result_dir"], "success.txt")
    failed_path = os.path.join(cfg["result_dir"], "failed.txt")
    if os.path.exists(success_path):
        with open(success_path, "r", encoding="utf-8-sig") as f:
            today_success = sum(1 for line in f if line.startswith(f"[{today_str}"))
    if os.path.exists(failed_path):
        with open(failed_path, "r", encoding="utf-8-sig") as f:
            today_fail = sum(1 for line in f if line.startswith(f"[{today_str}"))
    return today_success, today_fail


def export_preview_list(cfg, pending_profiles):
    """Write pending target URLs to preview_targets.txt for dry-run inspection."""
    preview_path = os.path.join(cfg["result_dir"], "preview_targets.txt")
    with open(preview_path, "w", encoding="utf-8") as f:
        f.write(f"# Preview of {len(pending_profiles)} pending targets ({cfg['label']})\n")
        for url in pending_profiles:
            f.write(f"{url}\n")
    return preview_path


def wait_for_login(driver, timeout_seconds=180):
    """Wait up to timeout_seconds for login, auto-skipping if logged in or Enter is pressed."""
    print("⏳ Checking login status... Log in to Chrome (or press Enter to start early).")
    for remaining_sec in range(timeout_seconds, 0, -1):
        if msvcrt and msvcrt.kbhit():
            key = msvcrt.getch()
            if key in (b"\r", b"\n"):
                print("\r✅ Early start requested! Starting batch...          ")
                return

        if remaining_sec % 3 == 0:
            try:
                logged_in = driver.find_elements(
                    By.XPATH,
                    "//a[contains(@href, '/direct/inbox/')] | //svg[@aria-label='Home']",
                )
                if logged_in:
                    print("\r✅ Logged-in session detected! Starting batch...     ")
                    return
            except Exception:
                pass

        mins, secs = divmod(remaining_sec, 60)
        print(f"\r⏳ Login timer: {mins:02d}:{secs:02d} remaining...", end="", flush=True)
        time.sleep(1)
    print("\r✅ Login timer finished! Starting batch...      ")


def is_action_blocked(driver):
    """Detect Instagram rate-limit or action-block notices on the current page."""
    try:
        page_text = driver.page_source.lower()
    except Exception:
        return False
    block_phrases = (
        "try again later",
        "action blocked",
        "we restrict certain activity",
    )
    return any(phrase in page_text for phrase in block_phrases)


def human_warmup(driver):
    """Scroll the Instagram home feed briefly to mimic natural browsing."""
    print("🌿 Running human warm-up on home feed...")
    try:
        driver.get("https://www.instagram.com/")
        time.sleep(random.uniform(2.5, 4.0))
        for _ in range(random.randint(2, 3)):
            driver.execute_script(f"window.scrollBy(0, {random.randint(300, 700)});")
            time.sleep(random.uniform(2.0, 4.0))
    except Exception:
        pass


def micro_scroll_profile(driver):
    """Slightly scroll down and pause on a profile before acting."""
    try:
        driver.execute_script(f"window.scrollBy(0, {random.randint(150, 380)});")
        time.sleep(random.uniform(1.0, 2.2))
        driver.execute_script("window.scrollTo(0, 0);")
    except Exception:
        pass


def is_ghost_account(driver):
    """Return True if the profile appears to have 0 posts."""
    try:
        text = driver.page_source.lower()
        return "0 posts" in text or "no posts yet" in text
    except Exception:
        return False


def log_ghost_account(cfg, profile):
    """Record detected ghost/inactive profiles in ghosts.txt."""
    ghost_path = os.path.join(cfg["result_dir"], "ghosts.txt")
    existing = set()
    if os.path.exists(ghost_path):
        with open(ghost_path, "r", encoding="utf-8-sig") as f:
            existing = {line.strip() for line in f}
    if profile not in existing:
        with open(ghost_path, "a", encoding="utf-8") as f:
            f.write(f"{profile}\n")


def is_private_account(driver):
    """Return True if the profile is private."""
    try:
        return "this account is private" in driver.page_source.lower()
    except Exception:
        return False


def print_progress_bar(current, total, start_time):
    """Display a live CLI progress bar with percentage and ETA."""
    pct = int((current / total) * 100) if total else 100
    filled = int(20 * current / total) if total else 20
    bar = "█" * filled + "░" * (20 - filled)
    elapsed = time.time() - start_time
    eta_sec = int((elapsed / current) * (total - current)) if current > 0 else 0
    mins, secs = divmod(eta_sec, 60)
    print(f"[{bar}] {pct:3d}% ({current}/{total}) | ETA: {mins:02d}:{secs:02d}")


def scrape_live_list():
    """Open Chrome to scrape your own followers or following list directly to HTML."""
    print("\n" + "-" * 54)
    print("🕷️ EXPORT-FREE LIVE SCRAPER")
    username = input("Enter your Instagram username (without @): ").strip().lstrip("@")
    if not username:
        return
    print(" [1] Scrape Followers -> followers.html")
    print(" [2] Scrape Following -> following.html")
    choice = input("Choose list to scrape (1 / 2): ").strip()
    if choice == "1":
        list_type, out_name = "followers", "followers.html"
    elif choice == "2":
        list_type, out_name = "following", "following.html"
    else:
        print("❌ Invalid choice.")
        return

    chrome_options = Options()
    chrome_options.add_argument(f"user-data-dir={get_profile_dir()}")
    driver = webdriver.Chrome(options=chrome_options)
    driver.maximize_window()
    collected = []
    seen = set()

    try:
        driver.get("https://www.instagram.com/")
        wait_for_login(driver, 180)
        driver.get(f"https://www.instagram.com/{username}/")
        time.sleep(4)

        link = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, f"//a[contains(@href, '/{list_type}')]"))
        )
        link.click()
        time.sleep(3)

        dialog = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, "//div[@role='dialog']"))
        )
        print("Scrolling modal to collect usernames (press Ctrl+C to stop early)...")
        stale_rounds = 0
        while stale_rounds < 5:
            prev_count = len(collected)
            anchors = dialog.find_elements(By.XPATH, ".//a[contains(@href, '/')]")
            for a in anchors:
                href = a.get_attribute("href") or ""
                url = extract_profile_url(href)
                if url and url not in seen and url.rstrip("/").split("/")[-1].lower() != username.lower():
                    seen.add(url)
                    collected.append(url)
            driver.execute_script(
                "arguments[0].scrollTop = arguments[0].scrollHeight;", dialog
            )
            time.sleep(random.uniform(1.5, 2.5))
            stale_rounds = stale_rounds + 1 if len(collected) == prev_count else 0
    except KeyboardInterrupt:
        print("\n⏹️ Scraping stopped early by user.")
    except Exception as exc:
        print(f"❌ Scraper error: {exc}")
    finally:
        driver.quit()

    if collected:
        out_path = os.path.join(UNIVERSAL_DATA_DIR, out_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("<html><body>\n")
            for url in collected:
                handle = url.rstrip("/").split("/")[-1]
                f.write(f'<a href="{url}">{handle}</a><br>\n')
            f.write("</body></html>\n")
        print(f"✅ Saved {len(collected)} profiles to {out_path}")
    else:
        print("⚠️ No profiles collected.")


def switch_account_menu(state):
    """Switch between or create named multi-account profiles."""
    accounts = state.setdefault("accounts", ["default"])
    if ACTIVE_ACCOUNT not in accounts:
        accounts.append(ACTIVE_ACCOUNT)
    print("\n" + "-" * 54)
    print("👥 MULTI-ACCOUNT MANAGER")
    for idx, acc in enumerate(accounts, start=1):
        marker = " (active)" if acc == ACTIVE_ACCOUNT else ""
        print(f" [{idx}] {acc}{marker}")
    print(" [N] Add new account")
    print(" [B] Back")
    choice = input("Choose account: ").strip().lower()
    if choice in ("b", "back", ""):
        return
    if choice == "n":
        new_name = input("Enter new account name (letters/numbers/-/_): ").strip()
        if new_name:
            set_active_account(new_name)
            if ACTIVE_ACCOUNT not in accounts:
                accounts.append(ACTIVE_ACCOUNT)
            state["active_account"] = ACTIVE_ACCOUNT
            save_state(state)
            print(f"✅ Switched to new account: {ACTIVE_ACCOUNT}")
    elif choice.isdigit() and 1 <= int(choice) <= len(accounts):
        chosen = accounts[int(choice) - 1]
        set_active_account(chosen)
        state["active_account"] = ACTIVE_ACCOUNT
        save_state(state)
        print(f"✅ Switched to account: {ACTIVE_ACCOUNT}")


def process_unfollow(driver):
    """Unfollow a profile on Instagram; returns 'unfollowed' or 'already_done'."""
    action_btn = WebDriverWait(driver, 10).until(
        EC.element_to_be_clickable((By.XPATH, ACTION_BUTTON_XPATH))
    )
    btn_text = action_btn.text.strip()

    if "Following" in btn_text or "Requested" in btn_text:
        print(f"Status is '{btn_text}'. Initiating unfollow...")
        action_btn.click()
        time.sleep(random.uniform(1.5, 3.0))

        confirm_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable(
                (
                    By.XPATH,
                    "//*[text()='Unfollow'] | //button[contains(., 'Unfollow')] | //div[contains(text(), 'Unfollow')]",
                )
            )
        )
        confirm_btn.click()
        return "unfollowed"

    if "Follow" in btn_text:
        print(f"⏩ Already unfollowed (Button says '{btn_text}'). Logging as success...")
        return "already_done"

    raise RuntimeError(f"Unrecognized button text found: '{btn_text}'")


def process_follow(driver):
    """Follow a profile on Instagram; returns 'followed' or 'already_done'."""
    action_btn = WebDriverWait(driver, 10).until(
        EC.element_to_be_clickable((By.XPATH, ACTION_BUTTON_XPATH))
    )
    btn_text = action_btn.text.strip()

    if "Following" in btn_text or "Requested" in btn_text:
        print(f"⏩ Already following / requested (Button says '{btn_text}'). Logging as success...")
        return "already_done"

    if "Follow" in btn_text:
        print(f"Status is '{btn_text}'. Clicking Follow...")
        action_btn.click()
        time.sleep(random.uniform(1.5, 3.0))
        return "followed"

    raise RuntimeError(f"Unrecognized button text found: '{btn_text}'")


def run_bot_mode(mode_key, state):
    """Run target resolution, dashboard, resume/retry prompts, and batch loop."""
    cfg = MODES[mode_key]

    if mode_key == "unfollow":
        all_profiles, meta = resolve_unfollow_targets(state)
    else:
        all_profiles, meta = resolve_follow_targets(state)

    if all_profiles is None:
        return

    source_file = meta.get("source_file")
    skip_urls = load_skip_urls(cfg)
    success_urls = load_logged_urls(cfg, "success.txt")
    failed_urls = load_logged_urls(cfg, "failed.txt")

    saved_mode_state = state.get("modes", {}).get(mode_key, {})
    batch_size = saved_mode_state.get("batch_size", DEFAULT_BATCH_SIZE)

    ignored_count = sum(1 for u in all_profiles if u in skip_urls)
    processed_urls = success_urls.union(failed_urls)
    remaining_count = sum(1 for u in all_profiles if u not in processed_urls and u not in skip_urls)
    estimated_days = math.ceil(remaining_count / batch_size) if remaining_count > 0 else 0

    print("\n" + "=" * 54)
    print(f"📈 {cfg['label'].upper()} PROGRESS DASHBOARD")
    print(f"   Source:                   {meta['source_desc']}")
    if mode_key == "unfollow":
        if "followers_count" in meta:
            print(f"   Following / Followers:    {meta['following_count']} / {meta['followers_count']}")
        else:
            print(f"   Total Following:          {meta['following_count']}")
    print(f"1. Total Targets Loaded:     {len(all_profiles)}")
    print(f"2. Passed till now:          {len(processed_urls)}")
    print(f"3. Remaining in active list: {remaining_count}")
    print(f"4. Total Successes:          {len(success_urls)}")
    print(f"5. Total Failures:           {len(failed_urls)}")
    print(f"6. {cfg['skip_label']:<25} {ignored_count}")
    print(f"7. Estimated time to finish: {estimated_days} days (at {batch_size}/day)")
    last_prof = saved_mode_state.get("last_profile")
    if last_prof:
        print(
            f"8. Last stopped after:       {extract_handle(last_prof)} "
            f"[{saved_mode_state.get('last_status', '')}]"
        )
    print("=" * 54)

    retry_choice = "n"
    has_logs = len(success_urls) > 0 or len(failed_urls) > 0
    if has_logs:
        reset_choice = input("Do you want to reset your logs and start fresh? (y/n): ").strip().lower()
        if reset_choice == "y":
            open(os.path.join(cfg["result_dir"], "success.txt"), "w", encoding="utf-8").close()
            open(os.path.join(cfg["result_dir"], "failed.txt"), "w", encoding="utf-8").close()
            print("🗑️ Logs cleared! Starting from scratch.")
            success_urls.clear()
            failed_urls.clear()
            state.setdefault("modes", {}).pop(mode_key, None)
            save_state(state)
        elif len(failed_urls) > 0:
            retry_choice = input(
                "Do you want to retry ONLY the previously unsuccessful profiles? (y/n): "
            ).strip().lower()
            print("=" * 54)
            if retry_choice == "y":
                print("🔄 Retry mode activated. Targeting failed profiles only.")
            else:
                print("📂 Resuming normal queue where we left off.")
        else:
            print("=" * 54)
            print("📂 Resuming normal queue. No failed profiles to retry.")
        print("=" * 54)
    else:
        print("🆕 No previous logs found. Starting a fresh run!")
        print("=" * 54)

    today_s, today_f = count_today_actions(cfg)
    today_total = today_s + today_f
    if today_total >= DEFAULT_BATCH_SIZE:
        print(
            f"⚠️  SAFETY WARNING: You have already processed {today_total} profiles today "
            f"(recommended limit: {DEFAULT_BATCH_SIZE}/day)."
        )
        if input("Continue anyway? (y/n): ").strip().lower() != "y":
            print("Returning to hub to keep your account safe...")
            return

    if input("Export a preview list of pending targets before starting? (y/n): ").strip().lower() == "y":
        preview_list = [
            u for u in all_profiles
            if (u in failed_urls and u not in success_urls and u not in skip_urls)
            or (retry_choice != "y" and u not in processed_urls and u not in skip_urls)
        ]
        preview_path = export_preview_list(cfg, preview_list)
        print(f"📄 Exported {len(preview_list)} targets to: {preview_path}")
        if input("Proceed with the live batch now? (y/n): ").strip().lower() != "y":
            print("Dry-run complete. Returning to hub...")
            return

    privacy_filter = "all"
    if mode_key == "follow":
        print("Account filter: [1] All  [2] Public only  [3] Private only [Enter = All]")
        pf_choice = input("Choose filter (1 / 2 / 3): ").strip()
        if pf_choice == "2":
            privacy_filter = "public"
        elif pf_choice == "3":
            privacy_filter = "private"

    print("Browser mode: [1] Normal  [2] Minimized  [3] Headless [Enter = Normal]")
    bm_choice = input("Choose browser mode (1 / 2 / 3): ").strip()

    batch_input = input(f"Batch size [Enter = {batch_size}]: ").strip()
    if batch_input.isdigit() and int(batch_input) > 0:
        batch_size = int(batch_input)

    state["last_mode"] = mode_key
    m_state = state.setdefault("modes", {}).setdefault(mode_key, {})
    m_state["batch_size"] = batch_size
    if source_file:
        m_state["source_file"] = source_file
    save_state(state)

    action_fn = process_follow if mode_key == "follow" else process_unfollow
    profile_dir = get_profile_dir()

    while True:
        success_urls = load_logged_urls(cfg, "success.txt")
        failed_urls = load_logged_urls(cfg, "failed.txt")
        skip_urls = load_skip_urls(cfg)
        ignored_count = sum(1 for u in all_profiles if u in skip_urls)
        processed_urls = success_urls.union(failed_urls)

        if retry_choice == "y":
            pending = [
                u for u in all_profiles if u in failed_urls and u not in success_urls and u not in skip_urls
            ]
            pending.extend(list(failed_urls - success_urls - skip_urls - set(all_profiles)))
        else:
            pending = [u for u in all_profiles if u not in processed_urls and u not in skip_urls]

        profiles_to_process = pending[:batch_size]
        if not profiles_to_process:
            print("\n🎉 All profiles in this queue have been processed! Nothing left to do.")
            break

        print(f"\nStarting {cfg['label']} batch of {len(profiles_to_process)} profiles...")
        print(f"Using Chrome profile: {profile_dir}\n")

        chrome_options = Options()
        chrome_options.add_argument(f"user-data-dir={profile_dir}")
        if bm_choice == "3":
            chrome_options.add_argument("--headless=new")
            chrome_options.add_argument("--window-size=1920,1080")

        print("Launching Sandboxed Chrome...")
        driver = webdriver.Chrome(options=chrome_options)
        if bm_choice == "2":
            driver.minimize_window()
        elif bm_choice != "3":
            driver.maximize_window()

        batch_success = 0
        batch_fail = 0
        rate_limited = False
        failed_in_batch = []
        batch_start = time.time()

        try:
            driver.get("https://www.instagram.com/")
            wait_for_login(driver, 180)
            human_warmup(driver)

            for idx, profile in enumerate(profiles_to_process, start=1):
                current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                try:
                    print_progress_bar(idx - 1, len(profiles_to_process), batch_start)
                    print(f"[{idx}/{len(profiles_to_process)}] Navigating to {profile}")
                    driver.get(profile)
                    time.sleep(random.uniform(4.5, 8.2))

                    if is_action_blocked(driver):
                        print("\n🛑 RATE LIMIT / ACTION BLOCK DETECTED! Stopping batch safely.")
                        rate_limited = True
                        break

                    micro_scroll_profile(driver)

                    if is_ghost_account(driver):
                        print(f"👻 Ghost/inactive account detected (0 posts): {profile}")
                        log_ghost_account(cfg, profile)

                    if mode_key == "follow" and privacy_filter != "all":
                        priv = is_private_account(driver)
                        if (privacy_filter == "public" and priv) or (privacy_filter == "private" and not priv):
                            print(f"⏩ Skipped ({privacy_filter} filter): {profile}")
                            continue

                    print("Checking follow status...")
                    outcome = action_fn(driver)

                    if is_action_blocked(driver):
                        print("\n🛑 RATE LIMIT / ACTION BLOCK DETECTED! Stopping batch safely.")
                        rate_limited = True
                        break

                    batch_success += 1
                    update_success_log(cfg, profile, current_time)
                    record_progress(state, mode_key, profile, "success", batch_size, source_file)

                    if outcome in ("followed", "unfollowed"):
                        verb = "followed" if mode_key == "follow" else "unfollowed"
                        print(f"✅ Successfully {verb} {profile}")
                        time.sleep(random.uniform(15.0, 25.0))
                    else:
                        time.sleep(random.uniform(3.0, 6.0))

                except Exception as exc:
                    print(f"❌ Failed on {profile} ({exc}). Logging error and skipping...")
                    batch_fail += 1
                    failed_in_batch.append(profile)
                    update_failed_log(cfg, profile, current_time)
                    record_progress(state, mode_key, profile, "failed", batch_size, source_file)

            if failed_in_batch and not rate_limited:
                print(f"\n🔄 Smart Retry (exponential backoff) for {len(failed_in_batch)} failed profile(s)...")
                backoff = 10
                for profile in failed_in_batch:
                    time.sleep(backoff)
                    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    try:
                        driver.get(profile)
                        time.sleep(random.uniform(4.5, 7.5))
                        if is_action_blocked(driver):
                            rate_limited = True
                            break
                        action_fn(driver)
                        batch_success += 1
                        batch_fail = max(0, batch_fail - 1)
                        update_success_log(cfg, profile, current_time)
                        record_progress(state, mode_key, profile, "success", batch_size, source_file)
                        print(f"✅ Smart Retry succeeded: {profile}")
                    except Exception:
                        print(f"❌ Smart Retry failed again: {profile}")
                        backoff = min(backoff * 2, 60)

        except KeyboardInterrupt:
            print("\n⏹️ Interrupted by user! Your progress up to this point is saved.")
        finally:
            print("Closing browser...")
            driver.quit()

        today_success, today_fail = count_today_actions(cfg)

        print("\n" + "=" * 54)
        print(f"📊 {cfg['label'].upper()} BATCH & DAILY SUMMARY")
        print("-" * 54)
        print(f"✅ Session Successes:        {batch_success}")
        print(f"❌ Session Failures:         {batch_fail}")
        print("-" * 54)
        print(f"📅 Total Passed TODAY:       {today_success + today_fail}")
        print(f"   ↳ Today's Successes:      {today_success}")
        print(f"   ↳ Today's Failures:       {today_fail}")
        print("-" * 54)
        print(f"🛡️ {cfg['skip_short']:<24} {ignored_count}")
        print("=" * 54)

        if rate_limited:
            print("🛑 Batch stopped early due to Instagram rate limit. Returning to hub...")
            break

        next_batch = input("\n➡️ Continue to next batch? (y/n): ").strip().lower()
        if next_batch != "y":
            print("Progress saved. Returning to hub...")
            break


def main():
    """Entry point for the unified Instagram Bot Hub."""
    state = load_state()
    set_active_account(state.get("active_account", "default"))

    while True:
        chosen_mode = select_mode_menu(state)
        if chosen_mode is None:
            print("Exiting program. See you next time!")
            break
        if chosen_mode == "scrape":
            scrape_live_list()
            continue
        if chosen_mode == "account":
            switch_account_menu(state)
            state = load_state()
            continue
        run_bot_mode(chosen_mode, state)
        state = load_state()


if __name__ == "__main__":
    main()
