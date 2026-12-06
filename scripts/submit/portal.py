#!/usr/bin/env python3
"""Semi-automatic driver for the imphnen.dev Hackathon 303 submit page.

The driver does exactly three things, and refuses the rest on purpose:

  inspect_form        read the page structure and report it, values stripped
  prefill_submission  put the seed domain and the two files into the form
  wait_for_confirmation
                      hand control back to a *human*, then record what they got

It never types credentials, never solves a Cloudflare Turnstile challenge, and
never clicks Submit. The final click belongs to the operator in the visible
browser window; that is the human-in-the-loop contract this module is built
around, and `prefill_submission`'s docstring repeats it where a reader will be.

Selectors live in `selectors.json` next to this file so a portal markup change is
a config edit, not a code change. Gate G6 lives here too: the browser profile
defaults to `~/.cache/hackathon303/browser-profile`, never a repo path.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

if __package__ in (None, ""):  # allow `python3 scripts/submit/portal.py ...`
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.submit.cdp_client import (  # noqa: E402
    BrowserLauncher,
    CdpClient,
    CdpError,
    default_profile_dir,
)
from scripts.submit.contract import (  # noqa: E402
    FillResult,
    PortalDriver,
    SubmissionPayload,
    SubmitOutcome,
)

__all__ = [
    "AuthenticationRequired",
    "CdpPortalDriver",
    "DEFAULT_SELECTORS_PATH",
    "LOGIN_INSTRUCTIONS",
    "MAX_CLAIMS_BYTES",
    "MAX_DOSSIER_BYTES",
    "load_selectors",
    "save_selectors",
]

WIB = timezone(timedelta(hours=7), "WIB")

MAX_CLAIMS_BYTES = 65536
MAX_DOSSIER_BYTES = 25 * 1024 * 1024

DEFAULT_SELECTORS_PATH = Path(__file__).resolve().with_name("selectors.json")

ROLES: tuple[str, ...] = (
    "seed_domain_input",
    "claims_file_input",
    "claims_textarea",
    "dossier_file_input",
    "turnstile_markers",
    "submit_button",
    "confirmation_container",
)

LOGIN_INSTRUCTIONS = """
--------------------------------------------------------------------
ACTION NEEDED: log in by hand in the browser window that just opened.
  The portal redirected to its login page, and this driver will not
  type credentials or handle a login form for you.
  1. Sign in with the account the team registered with.
  2. Complete any Cloudflare Turnstile check yourself.
  3. Leave the window open; waiting for the redirect back...
--------------------------------------------------------------------
"""

HANDOFF_INSTRUCTIONS = """
====================================================================
HUMAN HANDOFF: the form is filled. Nothing has been submitted.
  1. Check the seed domain and both attached files in the browser.
  2. If a Turnstile / CAPTCHA box is shown, complete it yourself.
  3. Click Submit yourself. This driver never clicks it.
  4. Come back here and answer the prompt below.
====================================================================
"""

HANDOFF_PROMPT = (
    "After clicking Submit: type `ok` once the portal shows a submission id, "
    "paste the id to record it, or `cancel` if you did not submit: "
)

# The marker comment in each script lets an offline fake route a scripted reply
# without parsing JavaScript; a browser ignores it like any other comment.
_JS_LOCATION = "/*sc:url*/ window.location.href"

_JS_SET_VALUE = r"""/*sc:set_value*/
(() => {
  const el = document.querySelector(%(selector)s);
  if (!el) return "missing";
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
      : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
      : HTMLInputElement.prototype;
  const desc = Object.getOwnPropertyDescriptor(proto, "value");
  if (desc && desc.set) { desc.set.call(el, %(value)s); } else { el.value = %(value)s; }
  el.dispatchEvent(new Event("input", {bubbles: true}));
  el.dispatchEvent(new Event("change", {bubbles: true}));
  return "ok";
})()"""

_JS_INSPECT = r"""/*sc:inspect*/
(() => {
  const a = (el, name) => el.getAttribute(name);
  const fields = Array.from(document.querySelectorAll("input, textarea, select"))
    .map((el) => ({
      tag: (el.tagName || "").toLowerCase(),
      type: a(el, "type") || "",
      name: a(el, "name") || "",
      id: el.id || "",
      accept: a(el, "accept") || "",
      placeholder: a(el, "placeholder") || "",
      aria_label: a(el, "aria-label") || "",
      required: el.hasAttribute("required") || a(el, "aria-required") === "true"
    }));
  const forms = Array.from(document.querySelectorAll("form")).map((f) => ({
    action: a(f, "action") || "",
    method: (a(f, "method") || "get").toLowerCase(),
    enctype: a(f, "enctype") || "application/x-www-form-urlencoded",
    id: f.id || "",
    name: a(f, "name") || ""
  }));
  const markers = %(markers)s;
  const turnstile_detected = markers.some((s) => !!document.querySelector(s));
  return {
    page_url: window.location.href,
    title: document.title,
    forms: forms,
    fields: fields,
    turnstile_detected: turnstile_detected
  };
})()"""

_JS_CONFIRM_TEXT = r"""/*sc:confirm_text*/
(() => {
  const containers = %(containers)s;
  for (const s of containers) {
    const el = document.querySelector(s);
    if (el) {
      const t = (el.innerText || "").trim();
      if (t) return t.slice(0, 8000);
    }
  }
  return ((document.body && document.body.innerText) || "").slice(0, 20000);
})()"""

_FORBIDDEN_KEYS = frozenset(
    {
        "value",
        "values",
        "cookie",
        "cookies",
        "token",
        "tokens",
        "access_token",
        "refresh_token",
        "authorization",
        "auth",
        "password",
        "passwd",
        "secret",
        "session",
        "sessionid",
        "session_id",
        "localstorage",
        "sessionstorage",
        "storage",
        "csrf",
        "csrftoken",
        "csrf_token",
        "xsrf",
        "set-cookie",
        "cf_clearance",
        "cf-turnstile-response",
    }
)

_FORBIDDEN_SUFFIXES = ("_token", "_secret", "_cookie", "_password", "token")


class AuthenticationRequired(RuntimeError):
    """The portal kept the browser on its login page past the auth window."""


# --------------------------------------------------------------------------- #
# selector profile
# --------------------------------------------------------------------------- #


def load_selectors(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Load and minimally validate a selector profile."""
    target = Path(path) if path else DEFAULT_SELECTORS_PATH
    with target.open(encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise ValueError(f"selector profile {target} must be a JSON object")

    config.setdefault("submit_url", "https://imphnen.dev/hackaton-anti-judol/submit")
    config.setdefault("login_path_fragment", "/hackaton-anti-judol/masuk")
    config.setdefault("update_url_template", "")
    config.setdefault("confirmation_id_patterns", [])
    config.setdefault("confirmation_url_patterns", [])

    selectors = config.get("selectors")
    if not isinstance(selectors, dict):
        raise ValueError(f"selector profile {target} has no 'selectors' object")
    for role in ROLES:
        candidates = selectors.get(role)
        if candidates is None:
            selectors[role] = []
        elif isinstance(candidates, str):
            selectors[role] = [candidates]
        elif not isinstance(candidates, list):
            raise ValueError(f"selector role {role!r} must be a list of CSS selectors")
    config["selectors"] = selectors
    return config


def save_selectors(path: str | os.PathLike[str], cfg: dict[str, Any]) -> Path:
    """Write a selector profile back to disk (operator tuning helper)."""
    target = Path(path)
    target.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


# --------------------------------------------------------------------------- #
# sanitisation
# --------------------------------------------------------------------------- #


def _is_forbidden_key(name: str) -> bool:
    lowered = str(name).strip().lower()
    if lowered in _FORBIDDEN_KEYS:
        return True
    return any(lowered.endswith(suffix) for suffix in _FORBIDDEN_SUFFIXES)


def sanitize_metadata(value: Any) -> tuple[Any, int]:
    """Recursively drop values, secrets, and storage dumps from DOM metadata.

    Returns the cleaned structure and how many keys were removed, so a caller can
    report "I dropped something" without ever echoing what it dropped.
    """
    removed = 0
    if isinstance(value, dict):
        clean: dict[Any, Any] = {}
        for key, item in value.items():
            if _is_forbidden_key(str(key)):
                removed += 1
                continue
            cleaned, inner = sanitize_metadata(item)
            clean[key] = cleaned
            removed += inner
        return clean, removed
    if isinstance(value, (list, tuple)):
        items = []
        for item in value:
            cleaned, inner = sanitize_metadata(item)
            items.append(cleaned)
            removed += inner
        return items, removed
    return value, removed


# --------------------------------------------------------------------------- #
# extraction helpers
# --------------------------------------------------------------------------- #


def extract_submission_id(text: str, patterns: Sequence[str]) -> tuple[str, str]:
    """Return (id, pattern-that-matched) from confirmation text, or ("", "")."""
    if not text:
        return "", ""
    for pattern in patterns:
        try:
            match = re.search(pattern, text, flags=re.IGNORECASE)
        except re.error:
            continue
        if not match:
            continue
        if match.groups():
            for group in match.groups():
                if group:
                    return group.strip(), pattern
        return match.group(0).strip(), pattern
    return "", ""


def match_confirmation_url(url: str, patterns: Sequence[str]) -> str:
    """Return the pattern that recognises `url` as a post-submit URL, else ""."""
    if not url:
        return ""
    for pattern in patterns:
        try:
            if re.search(pattern, url, flags=re.IGNORECASE):
                return pattern
        except re.error:
            continue
    return ""


def now_wib() -> str:
    """ISO 8601 timestamp with the +07:00 offset the portal's clocks use."""
    return datetime.now(WIB).isoformat(timespec="seconds")


def _js_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _js_list(values: Iterable[str]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


class _OperatorChannel:
    """Reads one operator answer in a daemon thread so polling never blocks."""

    def __init__(self, input_fn: Callable[[str], str]) -> None:
        self.input_fn = input_fn
        self._queue: queue.Queue[str] = queue.Queue(maxsize=1)
        self._thread: threading.Thread | None = None

    def start(self, prompt: str) -> None:
        if self._thread is not None:
            return

        def read() -> None:
            try:
                answer = self.input_fn(prompt)
            except EOFError:
                answer = "cancel"
            except Exception as exc:  # a broken input hook must not hang the wait
                answer = f"__error__{exc}"
            try:
                self._queue.put_nowait(str(answer or "").strip())
            except queue.Full:
                pass

        self._thread = threading.Thread(target=read, name="submit-cdp-operator", daemon=True)
        self._thread.start()

    def poll(self) -> str | None:
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #


class CdpPortalDriver(PortalDriver):
    """PortalDriver over a headed browser reached through CDP.

    `cdp_client` is injectable: pass a fake and every method here runs offline,
    which is how `scripts/tests/test_submit_cdp.py` proves the fill logic without
    launching a browser.
    """

    def __init__(
        self,
        selectors_path: str | os.PathLike[str] | None = None,
        profile_dir: str | os.PathLike[str] | None = None,
        browser_bin: str | None = None,
        cdp_port: int | None = None,
        cdp_client: Any | None = None,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], Any] = print,
    ) -> None:
        self.selectors_path = Path(selectors_path) if selectors_path else DEFAULT_SELECTORS_PATH
        self.selectors = load_selectors(self.selectors_path)
        self.selectors["_path"] = str(self.selectors_path)
        self.profile_dir = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
        self.browser_bin = browser_bin
        self.cdp_port = cdp_port
        self.input_fn = input_fn
        self.output_fn = output_fn

        self._client = cdp_client
        self._client_is_injected = cdp_client is not None
        self._launcher: BrowserLauncher | None = None
        self._last_url = ""
        self._closed = False

        # Intervals are instance state so tests can shorten them.
        self.form_wait_s = 20.0
        self.poll_interval_s = 1.0
        self.navigate_settle_s = 10.0
        self.auth_timeout_s = 300.0

    # -- wiring ------------------------------------------------------------ #

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        launcher = BrowserLauncher(
            profile_dir=self.profile_dir,
            browser_bin=self.browser_bin,
            cdp_port=self.cdp_port,
        )
        launcher.start()
        self._launcher = launcher
        self._client = launcher.client()
        self._client.enable_domains()
        return self._client

    def _cfg(self, role: str) -> list[str]:
        candidates = self.selectors.get("selectors", {}).get(role, [])
        return list(candidates) if isinstance(candidates, list) else [candidates]

    # -- url helpers ------------------------------------------------------- #

    def _current_url(self) -> str:
        try:
            url = self._ensure_client().eval_js(_JS_LOCATION, await_promise=False)
        except (CdpError, OSError, RuntimeError):
            return ""
        self._last_url = str(url or "")
        return self._last_url

    def _wait_for_url(self, timeout_s: float | None = None) -> str:
        deadline = time.monotonic() + (timeout_s if timeout_s is not None else self.navigate_settle_s)
        while True:
            url = self._current_url()
            if url or time.monotonic() >= deadline:
                return url
            time.sleep(min(self.poll_interval_s, 0.25))

    def resolve_target_url(
        self, payload: SubmissionPayload | None = None, submit_url: str | None = None
    ) -> str:
        """`submit_url`, else the update URL for a re-submission, else the profile default."""
        if submit_url:
            return submit_url
        if payload is not None and payload.is_update and payload.portal_submission_id:
            template = str(self.selectors.get("update_url_template") or "")
            if template:
                return template.replace(
                    "{portal_submission_id}", payload.portal_submission_id
                )
        return str(self.selectors.get("submit_url") or "")

    # -- authentication ---------------------------------------------------- #

    def ensure_authenticated(self, target_url: str, auth_timeout_s: float | None = None) -> bool:
        """Navigate, and wait for the operator to log in if the portal asks them to.

        Never types credentials and never touches a challenge: it prints what the
        operator must do and polls `window.location.href` until the login path is
        left behind.
        """
        window = self.auth_timeout_s if auth_timeout_s is None else auth_timeout_s
        client = self._ensure_client()
        client.navigate(target_url)
        url = self._wait_for_url(self.navigate_settle_s)

        fragment = str(self.selectors.get("login_path_fragment") or "")
        if not fragment or fragment not in url:
            return True

        self.output_fn(LOGIN_INSTRUCTIONS.strip())
        deadline = time.monotonic() + window
        announced = 0
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval_s)
            url = self._current_url()
            if not url:
                continue
            if fragment not in url:
                self.output_fn(f"Logged in; continuing at {url}")
                return True
            announced += 1
            if announced % 30 == 0:
                remaining = int(deadline - time.monotonic())
                self.output_fn(f"Still on the login page; {remaining}s left to log in.")
        raise AuthenticationRequired(
            f"still on the login page after {window:g}s; nothing was filled in"
        )

    # -- inspect_form ------------------------------------------------------ #

    def inspect_form(self, url: str | None = None) -> dict[str, Any]:
        """Return structural DOM metadata for the submit page. Values never leave the page."""
        client = self._ensure_client()
        target = url or str(self.selectors.get("submit_url") or "")
        if url:
            self.ensure_authenticated(url)
        elif target:
            client.navigate(target)
            self._wait_for_url(self.navigate_settle_s)

        raw = client.eval_js(
            _JS_INSPECT % {"markers": _js_list(self._cfg("turnstile_markers"))},
            await_promise=False,
        )
        if not isinstance(raw, dict):
            raw = {}

        clean, removed = sanitize_metadata(raw)
        fields = clean.get("fields") or []
        forms = clean.get("forms") or []
        page_url = str(clean.get("page_url") or self._current_url())

        matched: dict[str, str | None] = {}
        for role in ROLES:
            try:
                matched[role] = client.matching_selector(self._cfg(role))
            except (CdpError, RuntimeError):
                matched[role] = None

        suggested = self._suggest_selectors(fields)
        turnstile = bool(clean.get("turnstile_detected")) or bool(matched.get("turnstile_markers"))

        result: dict[str, Any] = {
            "page_url": page_url,
            "title": clean.get("title", ""),
            "forms": forms,
            "fields": fields,
            "turnstile_detected": turnstile,
            "matched_selectors": matched,
            "suggested_selectors": suggested,
            "primary_form": forms[0] if forms else {},
            "redacted_keys": removed,
            "warnings": [],
        }
        if not forms:
            result["warnings"].append("no <form> element found on this page")
        if not matched.get("seed_domain_input"):
            result["warnings"].append("seed_domain input did not match any candidate selector")
        if not matched.get("submit_button"):
            result["warnings"].append("submit button did not match any candidate selector")
        return result

    @staticmethod
    def _suggest_selectors(fields: Any) -> dict[str, list[str]]:
        """Build candidate selectors from the fields actually observed in the DOM."""
        suggestions: dict[str, list[str]] = {role: [] for role in ROLES}
        if not isinstance(fields, list):
            return suggestions

        for field in fields:
            if not isinstance(field, dict):
                continue
            tag = str(field.get("tag") or "").lower()
            ftype = str(field.get("type") or "").lower()
            name = str(field.get("name") or "")
            elem_id = str(field.get("id") or "")
            accept = str(field.get("accept") or "").lower()
            if not tag:
                continue

            precise: list[str] = []
            if tag == "input" and ftype and name:
                precise.append(f"input[type='{ftype}'][name='{name}']")
            if name:
                precise.append(f"{tag}[name='{name}']")
            if elem_id:
                precise.append(f"#{elem_id}")
            if tag == "input" and ftype:
                precise.append(f"input[type='{ftype}']")
            precise.append(tag)

            for role in _roles_for_field(tag, ftype, name, elem_id, accept):
                bucket = suggestions[role]
                for candidate in precise:
                    if candidate not in bucket:
                        bucket.append(candidate)
        return suggestions

    # -- prefill_submission ------------------------------------------------ #

    def prefill_submission(
        self, payload: SubmissionPayload, submit_url: str | None = None
    ) -> FillResult:
        """Fill the form and attach both files. **This never clicks Submit.**

        The operator reviews the pre-filled form, completes any Turnstile
        challenge, and clicks Submit in the visible window themselves; see
        `wait_for_confirmation`.
        """
        problem = self._check_local_files(payload)
        if problem:
            return FillResult(
                ok=False,
                page_url="",
                filled_fields=(),
                turnstile_detected=False,
                error=problem,
            )

        target = self.resolve_target_url(payload, submit_url)
        if not target:
            return FillResult(
                ok=False,
                page_url="",
                filled_fields=(),
                turnstile_detected=False,
                error="no submit URL: pass submit_url or set 'submit_url' in selectors.json",
            )

        try:
            self.ensure_authenticated(target)
        except AuthenticationRequired as exc:
            return FillResult(
                ok=False,
                page_url=self._last_url,
                filled_fields=(),
                turnstile_detected=False,
                error=f"authentication required: {exc}",
            )

        client = self._ensure_client()
        warnings: list[str] = []
        filled: list[str] = []

        seed_selector = self._wait_for_selector("seed_domain_input", why="seed domain input")
        if not seed_selector:
            return FillResult(
                ok=False,
                page_url=self._last_url,
                filled_fields=(),
                turnstile_detected=self._turnstile_present(client),
                error=(
                    "seed domain input not found; run inspect_form() and update "
                    "selectors.json 'seed_domain_input'"
                ),
            )

        status = self._set_value(client, seed_selector, payload.seed_domain)
        if status != "ok":
            warnings.append(f"seed domain input {seed_selector!r} rejected the value ({status})")
        else:
            filled.append("seed_domain")

        claims_selector = self._wait_for_selector(
            "claims_file_input", why="claims.json file input", timeout_s=3.0
        )
        if claims_selector:
            client.set_file_input_files(claims_selector, [payload.claims_path])
            filled.append("claims_file")
        else:
            textarea = self._wait_for_selector(
                "claims_textarea", why="claims.json textarea", timeout_s=3.0
            )
            if textarea:
                contents = Path(payload.claims_path).read_text(encoding="utf-8")
                status = self._set_value(client, textarea, contents)
                if status != "ok":
                    warnings.append(f"claims textarea {textarea!r} rejected the paste ({status})")
                else:
                    filled.append("claims_textarea")
                    warnings.append(
                        "no claims.json file input matched; the JSON was pasted into "
                        "textarea instead -- re-check it in the browser before submitting"
                    )
            else:
                warnings.append(
                    "no claims.json input or textarea matched; attach claims.json by hand"
                )

        dossier_selector = self._wait_for_selector(
            "dossier_file_input", why="dossier PDF file input", timeout_s=3.0
        )
        if dossier_selector:
            client.set_file_input_files(dossier_selector, [payload.dossier_path])
            filled.append("dossier_file")
        else:
            warnings.append(
                "no dossier PDF file input matched; attach dossier.pdf by hand and "
                "update selectors.json 'dossier_file_input'"
            )

        turnstile = self._turnstile_present(client)
        if turnstile:
            warnings.append(
                "Turnstile challenge detected: complete it yourself in the browser "
                "(the driver never solves challenges)"
            )

        page_url = self._current_url()
        missing: set[str] = set()
        if "seed_domain" not in filled:
            missing.add("seed_domain")
        if not ({"claims_file", "claims_textarea"} & set(filled)):
            missing.add("claims")
        if "dossier_file" not in filled:
            missing.add("dossier")

        return FillResult(
            ok=not missing,
            page_url=page_url,
            filled_fields=tuple(filled),
            turnstile_detected=turnstile,
            warnings=tuple(warnings),
            error="" if not missing else f"could not fill: {', '.join(sorted(missing))}",
        )

    @staticmethod
    def _check_local_files(payload: SubmissionPayload) -> str:
        """Guardrails that must fail before the browser is touched at all."""
        claims = Path(payload.claims_path)
        if not claims.exists():
            return f"claims file not found: {claims}"
        claims_size = claims.stat().st_size
        if claims_size > MAX_CLAIMS_BYTES:
            return (
                f"claims.json is {claims_size} bytes, over the {MAX_CLAIMS_BYTES} byte "
                "portal limit"
            )

        dossier = Path(payload.dossier_path)
        if not dossier.exists():
            return f"dossier PDF not found: {dossier}"
        dossier_size = dossier.stat().st_size
        if dossier_size > MAX_DOSSIER_BYTES:
            return (
                f"dossier PDF is {dossier_size} bytes, over the "
                f"{MAX_DOSSIER_BYTES} byte (25 MB) limit"
            )
        return ""

    def _set_value(self, client: Any, selector: str, value: str) -> str:
        script = _JS_SET_VALUE % {
            "selector": _js_string(selector),
            "value": _js_string(value),
        }
        try:
            result = client.eval_js(script, await_promise=False)
        except (CdpError, RuntimeError) as exc:
            return f"error: {exc}"
        if result is None:
            return "ok"  # a page that returns nothing still accepted the assignment
        return str(result)

    def _wait_for_selector(
        self,
        role: str,
        *,
        why: str = "",
        timeout_s: float | None = None,
    ) -> str | None:
        client = self._ensure_client()
        candidates = self._cfg(role)
        if not candidates:
            return None
        deadline = time.monotonic() + (timeout_s if timeout_s is not None else self.form_wait_s)
        while True:
            try:
                found = client.matching_selector(candidates)
            except (CdpError, RuntimeError):
                found = None
            if found:
                return found
            if time.monotonic() >= deadline:
                if why:
                    self.output_fn(f"note: {why} did not appear within {timeout_s or self.form_wait_s:g}s")
                return None
            time.sleep(min(self.poll_interval_s, 0.5))

    def _turnstile_present(self, client: Any) -> bool:
        markers = self._cfg("turnstile_markers")
        if not markers:
            return False
        try:
            return bool(client.matching_selector(markers))
        except (CdpError, RuntimeError):
            return False

    # -- wait_for_confirmation --------------------------------------------- #

    def wait_for_confirmation(self, timeout_s: float = 300.0) -> SubmitOutcome:
        """Wait for the human's Submit, then read the result from the browser.

        Two independent signals, either is enough: the browser settling on a
        confirmation URL/DOM text, or the operator answering the prompt with `ok`,
        an id, or `cancel`.
        """
        client = self._ensure_client()
        self.output_fn(HANDOFF_INSTRUCTIONS.strip())

        channel = _OperatorChannel(self.input_fn)
        channel.start(HANDOFF_PROMPT)

        id_patterns = [str(p) for p in self.selectors.get("confirmation_id_patterns", [])]
        url_patterns = [str(p) for p in self.selectors.get("confirmation_url_patterns", [])]
        containers = self._cfg("confirmation_container")

        deadline = time.monotonic() + timeout_s
        last_text = ""
        while True:
            # 1. the browser says it happened
            url = self._current_url()
            matched_url = match_confirmation_url(url, url_patterns)
            text = ""
            if url:
                try:
                    raw_text = client.eval_js(
                        _JS_CONFIRM_TEXT % {"containers": _js_list(containers)},
                        await_promise=False,
                    )
                    text = str(raw_text or "")
                except (CdpError, RuntimeError):
                    text = ""
                last_text = text or last_text

            found_id, _pattern = extract_submission_id(text, id_patterns)
            if not found_id and matched_url:
                found_id, _pattern = extract_submission_id(url, id_patterns)
            if matched_url or found_id:
                return SubmitOutcome(
                    confirmed=True,
                    portal_submission_id=found_id,
                    confirmation_url=url,
                    confirmation_text=_clip(text),
                    submitted_at=now_wib(),
                    notes=(
                        "auto-detected in the browser after the operator submitted"
                        if found_id
                        else "confirmation URL reached; no submission id in the DOM yet"
                    ),
                )

            # 2. the operator says it happened
            answer = channel.poll()
            if answer is not None:
                return self._outcome_from_operator(answer, url, text, id_patterns)

            if time.monotonic() >= deadline:
                return SubmitOutcome(
                    confirmed=False,
                    portal_submission_id="",
                    confirmation_url=url,
                    confirmation_text=_clip(last_text),
                    submitted_at=now_wib(),
                    notes=(
                        f"no confirmation within {timeout_s:g}s; nothing was submitted by "
                        "this driver -- verify in the browser and record the id by hand"
                    ),
                )
            time.sleep(min(self.poll_interval_s, 0.25))

    def _outcome_from_operator(
        self, answer: str, url: str, text: str, id_patterns: Sequence[str]
    ) -> SubmitOutcome:
        lowered = answer.strip().lower()
        if lowered in {"cancel", "no", "n", "abort", "quit", "q"}:
            return SubmitOutcome(
                confirmed=False,
                portal_submission_id="",
                confirmation_url=url,
                confirmation_text=_clip(text),
                submitted_at=now_wib(),
                notes="operator cancelled: no submission recorded",
            )
        if lowered.startswith("__error__"):
            return SubmitOutcome(
                confirmed=False,
                portal_submission_id="",
                confirmation_url=url,
                confirmation_text=_clip(text),
                submitted_at=now_wib(),
                notes=f"operator prompt failed ({lowered[9:]}); nothing recorded",
            )

        found_auto, _ = extract_submission_id(text, id_patterns)
        if lowered in {"ok", "yes", "y", "done", "submitted", ""}:
            return SubmitOutcome(
                confirmed=True,
                portal_submission_id=found_auto,
                confirmation_url=url,
                confirmation_text=_clip(text),
                submitted_at=now_wib(),
                notes=(
                    "operator confirmed the submission"
                    if found_auto
                    else "operator confirmed the submission but no id was readable; "
                    "copy the id from the portal and record it by hand"
                ),
            )

        explicit, _ = extract_submission_id(answer, id_patterns)
        return SubmitOutcome(
            confirmed=True,
            portal_submission_id=explicit or answer.strip(),
            confirmation_url=url,
            confirmation_text=_clip(text),
            submitted_at=now_wib(),
            notes="operator supplied the submission id",
        )

    # -- teardown ---------------------------------------------------------- #

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._launcher is not None:
            try:
                self._launcher.close()
            finally:
                self._launcher = None
                self._client = None
            return
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None


def _clip(text: str, limit: int = 500) -> str:
    clean = " ".join(str(text).split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


def _roles_for_field(
    tag: str, ftype: str, name: str, elem_id: str, accept: str
) -> list[str]:
    """Which portal role(s) an observed DOM field could serve."""
    haystack = f"{name} {elem_id}".lower()
    roles: list[str] = []

    if tag == "textarea":
        if "claim" in haystack or "json" in haystack:
            roles.append("claims_textarea")
        return roles
    if tag == "input" and ftype in {"submit", "button"}:
        return []
    if tag == "input" and ftype == "file":
        if "pdf" in accept or "dossier" in haystack:
            roles.append("dossier_file_input")
        elif "json" in accept or "claim" in haystack:
            roles.append("claims_file_input")
        else:
            roles.append("claims_file_input")
        return roles
    if tag == "input" and ftype in {"text", "url", "search", ""}:
        if "domain" in haystack or "seed" in haystack:
            roles.append("seed_domain_input")
        return roles
    return roles


def main(argv: Sequence[str] | None = None) -> int:
    """`python3 -m scripts.submit.portal [inspect|prefill]` -- operator entry point."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect", "prefill"], nargs="?", default="inspect")
    parser.add_argument("--selectors", default=None)
    parser.add_argument("--profile-dir", default=None)
    parser.add_argument("--browser", default=None)
    parser.add_argument("--cdp-port", type=int, default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument("--submission-id", default=None)
    args = parser.parse_args(argv)

    driver = CdpPortalDriver(
        selectors_path=args.selectors,
        profile_dir=args.profile_dir,
        browser_bin=args.browser,
        cdp_port=args.cdp_port,
    )
    try:
        if args.command == "inspect":
            print(json.dumps(driver.inspect_form(args.url), indent=2, ensure_ascii=False))
            return 0
        if not args.submission_id:
            parser.error("prefill needs --submission-id (see scripts/submit/runner.py)")
        print("prefill is driven by scripts/submit/runner.py; use that for a real submission")
        return 2
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
