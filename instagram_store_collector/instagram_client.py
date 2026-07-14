from __future__ import annotations

import random
import re
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from playwright.sync_api import (
    BrowserContext,
    Error as PlaywrightError,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from .config import INSTAGRAM_BASE_URL
from .models import ProfileData


LogCallback = Callable[[str], None]


class InstagramError(RuntimeError):
    pass


class InstagramLoginRequired(InstagramError):
    pass


class InstagramChallenge(InstagramError):
    pass


USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")

EXCLUDED_ROUTES = {
    "accounts", "about", "developer", "direct", "emails", "explore", "legal",
    "press", "privacy", "reels", "stories", "terms", "web", "api", "p",
}


def clean_username(value: str) -> str:
    """Return one exact Instagram handle; reject display names/free text."""
    raw = str(value or "").strip()
    if "instagram.com" in raw.lower():
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        parts = [part for part in parsed.path.split("/") if part]
        raw = parts[0] if parts else ""
    else:
        raw = raw.lstrip("@").strip().strip("/")
        raw = raw.split("?", 1)[0].split("#", 1)[0].strip("/")
    clean = raw.lower()
    return clean if USERNAME_RE.fullmatch(clean) else ""


def parse_compact_number(text: str) -> tuple[int | None, bool]:
    """Parse Instagram numbers. The bool says whether the value was exact."""
    if not text:
        return None, False
    original = text.strip().replace("\u00a0", " ")
    cleaned = original.lower().replace("followers", "").replace("posts", "").strip()
    cleaned = cleaned.replace(" ", "")

    # Exact title/aria values generally contain only grouped digits.
    if re.fullmatch(r"[\d,\.]+", cleaned):
        separators = [index for index, char in enumerate(cleaned) if char in ",."]
        if not separators:
            return int(cleaned), True
        # Instagram's exact counters use thousands separators. Remove both safely.
        return int(cleaned.replace(",", "").replace(".", "")), True

    match = re.search(r"([\d.,]+)\s*([kmb])", cleaned, re.IGNORECASE)
    if not match:
        digits = re.sub(r"\D", "", cleaned)
        return (int(digits), True) if digits else (None, False)

    raw, suffix = match.groups()
    # For compact values, the final separator is a decimal separator.
    raw = raw.replace(",", ".")
    if raw.count(".") > 1:
        parts = raw.split(".")
        raw = "".join(parts[:-1]) + "." + parts[-1]
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[suffix.lower()]
    return int(float(raw) * multiplier), False


class InstagramClient:
    def __init__(self, browser_profile_dir: Path, log: LogCallback) -> None:
        self.browser_profile_dir = browser_profile_dir
        self.log = log

    def _launch(self):
        playwright = sync_playwright().start()
        try:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.browser_profile_dir),
                headless=False,
                viewport={"width": 1280, "height": 900},
                locale="en-US",
                args=["--start-maximized"],
            )
        except Exception:
            playwright.stop()
            raise
        context.set_default_timeout(12_000)
        page = context.pages[0] if context.pages else context.new_page()
        return playwright, context, page

    @staticmethod
    def _close(playwright, context: BrowserContext) -> None:
        try:
            context.close()
        finally:
            playwright.stop()

    def open_login(self, stop_event) -> None:
        """Open the persistent login browser and return once login is detected.

        Playwright events are pumped with page.wait_for_timeout rather than
        time.sleep. This makes browser-window closure detectable and lets the
        Stop button cancel the action immediately.
        """
        playwright, context, page = self._launch()
        try:
            page.goto(INSTAGRAM_BASE_URL, wait_until="domcontentloaded")
            self.log(
                "Instagram opened. Log in manually. The browser will close "
                "automatically when login is detected."
            )

            deadline = time.monotonic() + (15 * 60)
            while not stop_event.is_set():
                try:
                    cookies = context.cookies(INSTAGRAM_BASE_URL)
                    logged_in = any(
                        cookie.get("name") == "sessionid" and cookie.get("value")
                        for cookie in cookies
                    )
                    if logged_in:
                        self.log("Instagram login detected. Saving the session…")
                        page.wait_for_timeout(1_500)
                        return

                    if page.is_closed():
                        self.log("Instagram browser was closed.")
                        return

                    if time.monotonic() >= deadline:
                        raise InstagramError(
                            "Login window timed out after 15 minutes. Open it again when ready."
                        )

                    # This Playwright wait pumps browser events. A plain
                    # time.sleep here can leave the app stuck after the user
                    # closes the Chromium window.
                    page.wait_for_timeout(500)
                except PlaywrightError as exc:
                    message = str(exc).lower()
                    if "closed" in message or "target page" in message:
                        self.log("Instagram browser was closed.")
                        return
                    raise

            self.log("Login action stopped by user.")
        finally:
            try:
                self._close(playwright, context)
            except Exception:
                pass

    @staticmethod
    def _check_page(page: Page) -> None:
        current = page.url.lower()
        if "/accounts/login" in current:
            raise InstagramLoginRequired("Instagram login is required. Use Open Instagram / Login first.")
        challenge_terms = (
            "challenge", "checkpoint", "confirm it's you", "suspicious login",
            "we restrict certain activity", "try again later",
        )
        body = ""
        try:
            body = page.locator("body").inner_text(timeout=3_000).lower()
        except Exception:
            pass
        if any(term in current or term in body for term in challenge_terms):
            raise InstagramChallenge(
                "Instagram displayed a verification or activity restriction. Stop the run and complete it manually."
            )

    @staticmethod
    def _extract_following_handles_from_container(container) -> set[str]:
        """Extract only account rows whose action says exactly “Following”.

        The older implementation collected every profile-looking link in the
        dialog, which could include Instagram suggestions. This version binds
        each handle to its own Following button and deliberately has no broad
        name/search fallback.
        """
        hrefs = container.evaluate(
            """
            root => {
              const normalize = value => (value || '').replace(/\\s+/g, ' ').trim();
              const validHref = href => new RegExp('^/[A-Za-z0-9._]+/$').test(href || '');
              const result = [];
              const controls = [...root.querySelectorAll('button,[role="button"]')]
                .filter(el => normalize(el.textContent).toLowerCase() === 'following');

              for (const control of controls) {
                let node = control.parentElement;
                let selected = null;
                for (let depth = 0; node && node !== root && depth < 7; depth++, node = node.parentElement) {
                  const links = [...node.querySelectorAll('a[href^="/"]')]
                    .map(a => a.getAttribute('href'))
                    .filter(validHref);
                  const unique = [...new Set(links)];
                  if (unique.length === 1) {
                    selected = unique[0];
                    break;
                  }
                }
                if (selected) result.push(selected);
              }
              return [...new Set(result)];
            }
            """
        )
        handles: set[str] = set()
        for href in hrefs or []:
            match = re.fullmatch(r"/([A-Za-z0-9._]+)/", str(href))
            if not match:
                continue
            username = match.group(1).lower()
            if username not in EXCLUDED_ROUTES:
                handles.add(username)
        return handles

    def scan_following(self, account_username: str, stop_event) -> list[str]:
        owner = clean_username(account_username)
        if not owner:
            raise InstagramError("Enter the dedicated Instagram account username.")

        playwright, context, page = self._launch()
        try:
            page.goto(f"{INSTAGRAM_BASE_URL}/{owner}/", wait_until="domcontentloaded")
            page.wait_for_timeout(2_000)
            self._check_page(page)

            following_link = page.locator(f'a[href="/{owner}/following/"]').first
            if following_link.count() == 0:
                following_link = page.locator('a[href$="/following/"]').first
            if following_link.count() == 0:
                following_link = page.get_by_text(re.compile(r"following", re.IGNORECASE)).first
            if following_link.count() == 0:
                raise InstagramError("The Following link could not be found on the profile page.")

            following_link.click()
            dialog = page.locator('div[role="dialog"]').last
            dialog.wait_for(state="visible", timeout=12_000)

            handles: set[str] = set()
            unchanged_rounds = 0
            previous_count = -1
            self.log("Following window opened. Loading accounts…")

            while not stop_event.is_set() and unchanged_rounds < 8:
                handles.update(self._extract_following_handles_from_container(dialog))
                if len(handles) == previous_count:
                    unchanged_rounds += 1
                else:
                    unchanged_rounds = 0
                    previous_count = len(handles)
                    self.log(f"Following accounts found: {len(handles)}")

                dialog.evaluate(
                    """
                    root => {
                      const all = [root, ...root.querySelectorAll('div')];
                      const scrollable = all
                        .filter(el => el.scrollHeight > el.clientHeight + 20)
                        .sort((a,b) => b.scrollHeight - a.scrollHeight)[0];
                      if (scrollable) scrollable.scrollTop = scrollable.scrollHeight;
                    }
                    """
                )
                page.wait_for_timeout(1_200)

            if stop_event.is_set():
                self.log("Following scan stopped by user.")
            if not handles and not stop_event.is_set():
                raise InstagramError(
                    "No exact Following rows were detected. Instagram may have changed the Following dialog; "
                    "the program refused to collect suggested or name-matched accounts."
                )
            return sorted(handles)
        finally:
            self._close(playwright, context)

    @staticmethod
    def _meta_content(page: Page, selector: str) -> str:
        locator = page.locator(selector).first
        if locator.count() == 0:
            return ""
        return locator.get_attribute("content") or ""

    def _extract_profile_counts(self, page: Page) -> tuple[int | None, bool, int | None, bool]:
        data = page.evaluate(
            """
            () => {
              const text = el => (el?.getAttribute('title') || el?.getAttribute('aria-label') || el?.textContent || '').trim();
              const followersLink = [...document.querySelectorAll('a')]
                .find(a => (a.getAttribute('href') || '').endsWith('/followers/'));
              const header = document.querySelector('header');
              const listItems = header ? [...header.querySelectorAll('ul li')] : [];
              const postsItem = listItems.find(li => /post/i.test(li.textContent || '')) || listItems[0];
              const followerCandidates = followersLink ? [followersLink, ...followersLink.querySelectorAll('[title],[aria-label],span')] : [];
              const postCandidates = postsItem ? [postsItem, ...postsItem.querySelectorAll('[title],[aria-label],span')] : [];
              return {
                followers: followerCandidates.map(text).filter(Boolean),
                posts: postCandidates.map(text).filter(Boolean)
              };
            }
            """
        )

        followers: int | None = None
        followers_exact = False
        for candidate in data.get("followers", []):
            value, exact = parse_compact_number(candidate)
            if value is not None:
                followers, followers_exact = value, exact
                if exact:
                    break

        posts: int | None = None
        posts_exact = False
        for candidate in data.get("posts", []):
            value, exact = parse_compact_number(candidate)
            if value is not None:
                posts, posts_exact = value, exact
                if exact:
                    break

        if followers is None or posts is None:
            description = self._meta_content(page, 'meta[property="og:description"]') or self._meta_content(
                page, 'meta[name="description"]'
            )
            match = re.search(
                r"([\d.,]+\s*[KMB]?)\s+Followers?.*?([\d.,]+\s*[KMB]?)\s+Posts?",
                description,
                re.IGNORECASE,
            )
            if match:
                if followers is None:
                    followers, followers_exact = parse_compact_number(match.group(1))
                if posts is None:
                    posts, posts_exact = parse_compact_number(match.group(2))

        return followers, followers_exact, posts, posts_exact

    def _extract_display_name(self, page: Page, username: str) -> str:
        title = self._meta_content(page, 'meta[property="og:title"]')
        if title:
            title = re.sub(r"\s*\(@[^)]+\).*", "", title).strip()
            title = re.sub(r"\s*[•|-]\s*Instagram.*", "", title, flags=re.IGNORECASE).strip()
            if title and title.lower() != username.lower():
                return title
        candidates = page.locator("header h1, header h2").all_inner_texts()
        for candidate in candidates:
            candidate = candidate.strip()
            if candidate and candidate.lower() != username.lower():
                return candidate
        return username

    @staticmethod
    def _parse_joined_year(text: str) -> int | None:
        """Return the year shown in Instagram's About this account dialog."""
        if not text:
            return None
        match = re.search(
            r"Date joined\s*[:\n]?\s*.*?\b((?:19|20)\d{2})\b",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        return int(match.group(1)) if match else None

    @staticmethod
    def _wait_for_about_dialog(page: Page, timeout_ms: int = 6_000):
        """Wait for the About this account dialog opened from the username."""
        deadline = time.monotonic() + (timeout_ms / 1_000)
        while time.monotonic() < deadline:
            dialogs = page.locator('div[role="dialog"]')
            try:
                count = dialogs.count()
            except PlaywrightError:
                return None
            for index in range(count - 1, -1, -1):
                dialog = dialogs.nth(index)
                try:
                    if not dialog.is_visible():
                        continue
                    text = dialog.inner_text(timeout=800)
                except Exception:
                    continue
                if re.search(r"About this account|Date joined", text, re.IGNORECASE):
                    return dialog
            page.wait_for_timeout(250)
        return None

    @staticmethod
    def _dialog_matches_username(dialog_text: str, username: str) -> bool:
        lines = [line.strip().lower() for line in (dialog_text or "").splitlines() if line.strip()]
        return username.lower() in lines

    def _open_about_by_clicking_username(self, page: Page, username: str):
        """Click only the exact username on the already-open profile page."""
        exact_username = re.compile(rf"^{re.escape(username)}$", re.IGNORECASE)
        candidates = [
            page.locator("main header h1, main header h2").filter(has_text=exact_username),
            page.locator('main [role="button"] h1, main [role="button"] h2').filter(has_text=exact_username),
            page.locator("main h1, main h2").filter(has_text=exact_username),
        ]

        for group in candidates:
            try:
                count = min(group.count(), 3)
            except PlaywrightError:
                continue
            for index in range(count):
                target = group.nth(index)
                try:
                    if not target.is_visible():
                        continue
                    target.scroll_into_view_if_needed()
                    clickable = target.locator("xpath=ancestor-or-self::*[@role='button' or self::button][1]")
                    if clickable.count() and clickable.first.is_visible():
                        clickable.first.click(timeout=4_000)
                    else:
                        target.click(timeout=4_000)
                    dialog = self._wait_for_about_dialog(page)
                    if dialog is not None:
                        return dialog
                except (PlaywrightTimeoutError, PlaywrightError):
                    pass

        # Narrow DOM fallback: exact text inside the profile's main heading area.
        try:
            clicked = page.evaluate(
                """
                username => {
                  const wanted = username.toLowerCase();
                  const roots = [...document.querySelectorAll('main header h1, main header h2, main h1, main h2')];
                  const node = roots.find(el => (el.textContent || '').trim().toLowerCase() === wanted);
                  if (!node) return false;
                  const clickable = node.closest('button,[role="button"]') || node;
                  clickable.dispatchEvent(new MouseEvent('click', {
                    bubbles: true, cancelable: true, view: window
                  }));
                  return true;
                }
                """,
                username,
            )
            if clicked:
                return self._wait_for_about_dialog(page)
        except PlaywrightError:
            pass
        return None

    def _collect_joined_year(self, page: Page, username: str) -> int | None:
        dialog = None
        try:
            self.log(f"Clicking the exact profile username @{username}…")
            dialog = self._open_about_by_clicking_username(page, username)
            if dialog is None:
                self.log(f"About this account did not open for the exact username @{username}.")
                return None

            text = dialog.inner_text(timeout=3_000)
            if not self._dialog_matches_username(text, username):
                raise InstagramError(
                    f"Instagram opened About this account for a different profile instead of @{username}. "
                    "Nothing was written for this row."
                )
            return self._parse_joined_year(text)
        except PlaywrightTimeoutError:
            return None
        finally:
            try:
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                page.keyboard.press("Escape")
            except Exception:
                pass

    def _verify_exact_profile_page(self, page: Page, expected_username: str) -> None:
        """Refuse redirects, searches, or similarly named accounts."""
        current_path = urlparse(page.url).path.strip("/")
        current_username = current_path.split("/", 1)[0].lower() if current_path else ""
        if current_username != expected_username.lower():
            raise InstagramError(
                f"Instagram opened @{current_username or 'unknown'} instead of the exact username "
                f"@{expected_username}. Nothing was written."
            )

        og_url = self._meta_content(page, 'meta[property="og:url"]')
        if og_url:
            og_path = urlparse(og_url).path.strip("/")
            og_username = og_path.split("/", 1)[0].lower() if og_path else ""
            if og_username and og_username != expected_username.lower():
                raise InstagramError(
                    f"The loaded profile identifies itself as @{og_username}, not @{expected_username}. "
                    "Nothing was written."
                )

    def collect_profile(self, username: str, include_join_year: bool = False) -> ProfileData:
        clean = clean_username(username)
        if not clean:
            raise InstagramError(
                "The Excel social cell is not an exact Instagram username or profile URL."
            )
        playwright, context, page = self._launch()
        try:
            page.goto(f"{INSTAGRAM_BASE_URL}/{clean}/", wait_until="domcontentloaded")
            page.wait_for_timeout(1_800)
            self._check_page(page)
            self._verify_exact_profile_page(page, clean)

            body_text = page.locator("body").inner_text(timeout=5_000).lower()
            if "sorry, this page isn't available" in body_text or "page isn't available" in body_text:
                raise InstagramError("Profile is unavailable.")

            followers, followers_exact, posts, posts_exact = self._extract_profile_counts(page)
            display_name = self._extract_display_name(page, clean)
            joined_year = self._collect_joined_year(page, clean) if include_join_year else None

            return ProfileData(
                username=clean,
                display_name=display_name,
                followers_count=followers,
                posts_count=posts,
                joined_year=joined_year,
                followers_exact=followers_exact,
                posts_exact=posts_exact,
            )
        finally:
            self._close(playwright, context)

    @staticmethod
    def polite_delay(min_seconds: float, max_seconds: float, stop_event) -> None:
        duration = random.uniform(min_seconds, max_seconds)
        end = time.monotonic() + duration
        while time.monotonic() < end and not stop_event.is_set():
            time.sleep(0.2)
