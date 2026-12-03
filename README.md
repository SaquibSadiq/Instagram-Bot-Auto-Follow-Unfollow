# Instagram Bot Hub (Follow & Unfollow Automation)

A clean, **100% path-free** Selenium automation hub for Instagram. Place this folder anywhere on your PC and launch it with `Run_Bot.bat`—all paths, data folders, logs, and Chrome session data resolve relative to the project folder.

---

## 1. How to Request Your Followers & Following Data from Instagram

1. Open **Instagram** (web or mobile app) and go to **Settings** → **Accounts Center**.
2. Go to **Your information and permissions** → **Download your information** (or **Export your information**).
3. Click **Create export** / **Download or transfer information** and select your **Instagram account**.
4. Choose **Some of your information**.
5. Scroll to **Connections** and check **Followers and following**.
6. Choose **Download to device**.
7. Set the options:
   - **Date range:** `All time`
   - **Format:** `HTML` *(required—this bot parses `.html` export files)*
8. Submit the request. Instagram will email you (and notify you in-app) when your `.zip` file is ready to download.

---

## 2. How to Find `followers.html` / `followers_1.html` & `following.html` and Where to Paste Them

1. Download and **extract** the `.zip` file from Instagram.
2. Open the extracted folder and navigate to:
   ```text
   connections/followers_and_following/
   ```
3. Find these two files (no renaming needed—the bot accepts `followers.html`, `followers_1.html`, or multiple `followers_*.html` files):
   - `following.html`
   - `followers_1.html` (or `followers.html`)
4. Paste both files into the **`universal data/`** folder inside this project:
   ```text
   Insta Bot/
   ├── universal data/
   │   ├── followers_1.html   (or followers.html)
   │   └── following.html
   ├── result-follow/
   ├── result-unfollow/
   ├── InstaBotProfile/
   ├── insta_bot.py
   └── Run_Bot.bat
   ```

---

## 3. Setup & How to Use

### Prerequisites
- **Google Chrome** installed
- **Python 3** installed and added to PATH
- **Selenium** package installed (or let `Run_Bot.bat` install it automatically):
  ```bash
  pip install -r requirements.txt
  ```

### Running the Bot
1. Double-click **`Run_Bot.bat`** (or run `python insta_bot.py` from a terminal).
2. `Run_Bot.bat` automatically checks/installs dependencies and creates any missing folders/files (`universal data/`, `result-follow/`, `result-unfollow/`, and their `.txt` files) before starting.
3. On your first run, Chrome will open using the local **`InstaBotProfile/`** folder. Log into your Instagram account during the **3-minute Smart Login Timer** (it auto-starts as soon as your session is detected, or you can press `Enter` to start early).

---

### Features

- **Unified Hub Menu & Multi-Account Manager**
  - Choose between **`[1] Follow Bot`**, **`[2] Unfollow Bot`**, **`[3] Live Scrape Followers/Following`**, **`[A] Switch / Add Account`**, or **`[Q] Quit`**.
  - Manage multiple Instagram accounts (`default`, `work`, etc.), each with its own isolated `InstaBotProfile`, `universal data/`, and `result-*/` folders.
  - Displays live **Remaining / Done / Failed** counts and remembers where you last stopped. Pressing `Enter` defaults to your last-used bot.

- **Export-Free Live Scraper (`[3]`)**
  - Optionally scrape your own Followers or Following list directly in Chrome without waiting for Instagram's data export ZIP.

- **Unfollow Bot (Non-Followers Only or Everyone)**
  - `[1]` **Non-followers only:** Compares `following.html` against `followers.html` (`following - followers`) so it only unfollows accounts that do **not** follow you back.
  - `[2]` **Unfollow EVERYONE:** Unfollows everyone in `following.html`.
  - Remembers your last choice and always skips any usernames or URLs listed in `result-unfollow/whitelist.txt`.

- **Follow Bot (Flexible Source & Privacy Filter)**
  - Lets you choose in the CLI whether to follow accounts from **`followers.html`** (`[1]`) or **`following.html`** (`[2]`), and remembers your last choice.
  - Filter targets by **All**, **Public only**, or **Private only**.
  - Skips any usernames or URLs listed in `result-follow/blacklist.txt`.

- **Remembers Where You Stopped**
  - Saves your last-used mode, last processed `@username`, status, batch size, and Follow source in `bot_state.json`.
  - Every processed profile is logged immediately to `success.txt` or `failed.txt` inside `result-follow/` or `result-unfollow/`, so you can resume right where you left off—even after closing the browser or pressing `Ctrl+C`.

- **Stealth, Progress & Smart Retry**
  - **Human Warm-Up & Micro-Scrolling:** Scrolls the home feed after login and briefly scrolls each profile before acting.
  - **Browser Mode Toggle:** Run Chrome **Normal**, **Minimized**, or **Headless**.
  - **Ghost Account Detector:** Logs `0`-post inactive accounts to `ghosts.txt`.
  - **Live Progress Bar & ETA:** Shows completion percentage and estimated time remaining in the CLI.
  - **Smart Retry (Exponential Backoff):** Automatically retries failed profiles at the end of a batch with increasing cooldowns.

- **Batching, Safety Cap & Rate-Limit Protection**
  - Default batch size is **`30` profiles** per batch/day (customizable at each run and saved per mode).
  - **Daily Safety Cap Warning:** Warns you if you have already processed `30+` profiles today.
  - **Action-Block Detector:** Automatically stops the batch safely if Instagram shows `"Try Again Later"` or `"Action Blocked"`.
  - **Dry-Run Preview:** Optionally exports `preview_targets.txt` before running so you can review targets and update `whitelist.txt` / `blacklist.txt` first.

---

## ⚠️ Disclaimer: Why the Batch Size Is 30

Instagram actively monitors accounts for automated or unusually fast follow/unfollow activity. The default batch size of **`30` per day** is intentionally conservative so your account stays within safe, human-like limits.

**If you exceed 30 actions per day or run multiple batches back-to-back, you risk:**
- **Temporary Action Blocks** (`"Try Again Later"` pop-ups preventing you from following or unfollowing for hours or days).
- **Security Checkpoints** (forced logouts, phone/email verification prompts, or CAPTCHA challenges).
- **Reduced Account Reach / Shadowbanning**.
- **Account Suspension or Permanent Ban** for repeated or aggressive rate-limit violations.

> **Use at your own risk.** Automation violates Instagram's Terms of Use. Sticking to **1 batch of 30 per day** (especially on newer accounts) is strongly recommended.
