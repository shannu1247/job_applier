# ruff: noqa: E501  (embedded JavaScript and user-facing messages)
"""Work on one open page: find fields, spot blockers, fill, submit, read the result.

Fields are tagged in the page with `data-ja-field="fN"`, so filling later finds exactly
the element that was shown to you, whatever the site's ids look like.
"""

import asyncio
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PWTimeout

from browser_worker.adapters import Adapter
from browser_worker.field_mapper import (
    SOURCE_NEEDS_YOU,
    SOURCE_PROFILE,
    SOURCE_RESUME,
    SOURCE_YOU,
    FieldInfo,
    map_field,
    pick_option,
)

SCAN_JS = r"""
() => {
  const out = [];
  const text = (el) => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const labelFor = (el) => {
    if (el.labels && el.labels.length) return text(el.labels[0]);
    const al = el.getAttribute('aria-label'); if (al) return al;
    const lb = el.getAttribute('aria-labelledby');
    if (lb) return lb.split(/\s+/).map((id) => text(document.getElementById(id))).join(' ');
    const fs = el.closest('fieldset');
    if (fs && fs.querySelector('legend')) return text(fs.querySelector('legend'));
    let p = el.parentElement;
    for (let i = 0; i < 3 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, legend, .label, .application-label, .field-label');
      if (l && !l.contains(el)) return text(l);
    }
    return el.getAttribute('placeholder') || el.name || '';
  };
  const groups = new Map();
  let n = 0;
  for (const el of document.querySelectorAll('input, select, textarea')) {
    if (el.closest('[data-ja-ignore]')) continue;
    const tag = el.tagName.toLowerCase();
    const type = tag === 'select' ? 'select' : tag === 'textarea' ? 'textarea' : (el.type || 'text').toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'password', 'search'].includes(type)) continue;
    if (type !== 'file' && !visible(el)) continue;   // file inputs are often hidden behind a button
    if (el.disabled) continue;
    if (type === 'radio') {
      const key = el.name || ('radio' + n);
      let g = groups.get(key);
      if (!g) {
        g = { id: 'f' + (n++), type: 'radio', name: el.name || '', html_id: '', label: '',
              required: false, autocomplete: '', options: [], value: '' };
        const fs = el.closest('fieldset');
        g.label = (fs && fs.querySelector('legend')) ? text(fs.querySelector('legend')) : labelFor(el);
        groups.set(key, g); out.push(g);
      }
      el.setAttribute('data-ja-field', g.id);
      g.options.push((el.labels && el.labels.length ? text(el.labels[0]) : el.value) || el.value);
      g.required = g.required || el.required;
      if (el.checked) g.value = g.options[g.options.length - 1];
      continue;
    }
    const id = 'f' + (n++);
    el.setAttribute('data-ja-field', id);
    out.push({
      id, type, name: el.name || '', html_id: el.id || '', label: labelFor(el).slice(0, 300),
      required: el.required || el.getAttribute('aria-required') === 'true',
      autocomplete: (el.getAttribute('autocomplete') || '').toLowerCase(),
      options: tag === 'select' ? Array.from(el.options).map((o) => text(o)).filter(Boolean).slice(0, 300) : [],
      value: type === 'checkbox' ? (el.checked ? 'yes' : '') : (type === 'file' ? '' : (el.value || '')),
    });
  }
  return out;
}
"""

BLOCKER_JS = r"""
() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 30 && r.height > 30 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  for (const f of document.querySelectorAll('iframe')) {
    const src = (f.src || '').toLowerCase();
    if (!visible(f) || src.includes('size=invisible')) continue;
    if (/recaptcha|hcaptcha|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha/.test(src)) return 'captcha';
  }
  for (const el of document.querySelectorAll('.h-captcha, .cf-turnstile, .g-recaptcha:not([data-size=invisible])')) {
    if (visible(el)) return 'captcha';
  }
  const shown = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  if (Array.from(document.querySelectorAll('input[type=password]')).some(shown)) return 'login';
  const t = (document.body ? document.body.innerText : '').slice(0, 4000).toLowerCase();
  if (/verify (that )?you are (a )?human|are you a robot|unusual traffic|checking your browser/.test(t)) return 'bot';
  return null;
}
"""

ERRORS_JS = r"""
() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const out = [];
  for (const el of document.querySelectorAll('[aria-invalid=true], .error, .field-error, .error-message, [role=alert]')) {
    if (!visible(el)) continue;
    const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (t && t.length < 200 && !out.includes(t)) out.push(t);
  }
  for (const el of document.querySelectorAll('input, select, textarea')) {
    if (el.willValidate && !el.checkValidity() && visible(el)) {
      const msg = (el.labels && el.labels[0] ? el.labels[0].innerText.trim() + ': ' : '') + el.validationMessage;
      if (!out.includes(msg)) out.push(msg);
    }
  }
  return out.slice(0, 10);
}
"""

APPLY_BUTTON = re.compile(
    r"^\s*(apply( now| for this (job|position|role))?|i'?m interested)\s*$", re.I
)


@dataclass
class Field:
    id: str
    type: str
    label: str
    name: str = ""
    html_id: str = ""
    required: bool = False
    autocomplete: str = ""
    options: list[str] = field(default_factory=list)
    value: str = ""
    profile_key: str | None = None
    source: str = SOURCE_NEEDS_YOU
    note: str = ""
    filled: bool = False

    def out(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("autocomplete")
        return d


async def blocker(page: Page) -> str | None:
    try:
        return await page.evaluate(BLOCKER_JS)
    except Exception:  # noqa: BLE001 (page navigating)
        return None


async def scan(page: Page) -> list[Field]:
    raw = await page.evaluate(SCAN_JS)
    return [Field(**r) for r in raw]


async def find_form(page: Page) -> list[Field]:
    """Fields on the page; if there are none, press one obvious 'Apply' button and look again."""
    fields = await scan(page)
    if any(f.type != "file" for f in fields):
        return fields
    for role in ("button", "link"):
        target = page.get_by_role(role, name=APPLY_BUTTON).first
        try:
            if await target.count() and await target.is_visible():
                await target.click(timeout=5000)
                await settle(page)
                return await scan(page)
        except PWTimeout:
            continue
    return fields


FRAMES_JS = r"""
() => Array.from(document.querySelectorAll('iframe')).map((f) => f.src).filter(Boolean)
"""


async def frame_urls(page: Page) -> list[str]:
    """Addresses of frames inside the page (a careers site often embeds the real form)."""
    urls: list[str] = []
    try:
        urls += await page.evaluate(FRAMES_JS)  # includes lazy frames not loaded yet
    except Exception:  # noqa: BLE001, S110 (page navigating)
        pass
    urls += [f.url for f in page.frames if f is not page.main_frame]
    seen: list[str] = []
    for u in urls:
        if u.startswith(("http://", "https://")) and u not in seen:
            seen.append(u)
    return seen


async def settle(page: Page, ms: int = 5000) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=ms)
    except PWTimeout:
        pass


def plan_values(fields: list[Field], adapter: Adapter, profile: dict[str, str | None],
                has_resume: bool) -> None:  # fmt: skip
    """Choose a value for each field from the profile (rules in field_mapper)."""
    for f in fields:
        m = map_field(FieldInfo(f.type, f.label, f.name, f.html_id, f.autocomplete),
                      adapter.known_names)  # fmt: skip
        f.profile_key, f.source, f.note = m.key, m.source, m.note
        if m.key == "resume":
            if has_resume:
                f.value = "(your resume)"
            else:
                f.source, f.note = SOURCE_NEEDS_YOU, "No resume chosen: attach one yourself."
            continue
        if m.key is None:
            continue
        value = (profile.get(m.key) or "").strip()
        if not value:
            f.source, f.note = SOURCE_NEEDS_YOU, "Not in your profile: fill it in."
            f.profile_key = None
            continue
        if f.type == "select":
            option = pick_option(f.options, value)
            if option is None:
                f.source, f.note = SOURCE_NEEDS_YOU, f"No option matches “{value}”: choose one."
                continue
            value = option
        f.value = value


async def fill(page: Page, fields: list[Field], resume_path: Path | None) -> None:
    """Type the planned values into the page. Never presses submit."""
    for f in fields:
        f.filled = False
        if f.source not in (SOURCE_PROFILE, SOURCE_RESUME, SOURCE_YOU):
            continue
        loc = page.locator(f'[data-ja-field="{f.id}"]')
        try:
            if f.type == "file":
                if f.source == SOURCE_RESUME and resume_path:
                    await loc.first.set_input_files(str(resume_path), timeout=5000)
                    f.filled = True
            elif f.type == "select":
                await loc.first.select_option(label=f.value, timeout=5000)
                f.filled = True
            elif f.type == "radio":
                count = await loc.count()
                for i in range(count):
                    item = loc.nth(i)
                    label = await item.evaluate(
                        "el => ((el.labels && el.labels[0] ? el.labels[0].innerText : el.value) || '').trim()"
                    )
                    if pick_option([label], f.value):
                        await item.check(timeout=5000)
                        f.filled = True
                        break
            elif f.type == "checkbox":
                want = f.value.strip().lower() in ("yes", "true", "1", "checked", "y")
                await loc.first.set_checked(want, timeout=5000)
                f.filled = True
            elif f.value:
                await loc.first.fill(f.value, timeout=5000)
                f.filled = True
        except Exception as e:  # noqa: BLE001 (one stubborn field must not stop the rest)
            f.filled = False
            f.note = f"Could not fill this field ({type(e).__name__}); fill it in the browser."
        await asyncio.sleep(0)


async def screenshot(page: Page) -> bytes:
    try:
        return await page.screenshot(full_page=True, timeout=10_000)
    except Exception:  # noqa: BLE001, S110, S112 (page busy; try the next one)
        return await page.screenshot(timeout=10_000)


async def submit(page: Page, adapter: Adapter, wait_s: float = 15.0) -> dict[str, Any]:
    """Press submit once and read the result. Returns {result, evidence, errors}."""
    before = page.url
    button = None
    for sel in adapter.submit_selectors():
        loc = page.locator(sel)
        try:
            if await loc.count() and await loc.first.is_visible():
                button = loc.first
                break
        except Exception:  # noqa: BLE001, S110, S112 (page busy; try the next one)
            continue
    if button is None:
        return {"result": "failed", "evidence": None,
                "errors": ["No submit button found. Submit in the browser yourself."]}  # fmt: skip
    await button.click(timeout=10_000)

    deadline = asyncio.get_running_loop().time() + wait_s
    while asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.5)
        try:
            text = await page.evaluate(
                "() => document.body ? document.body.innerText.slice(0, 20000) : ''"
            )
        except Exception:  # noqa: BLE001, S112 (navigation in progress)
            continue
        evidence = adapter.is_success(page.url, text)
        if evidence:
            return {"result": "submitted", "evidence": evidence, "errors": []}
        kind = await blocker(page)
        if kind == "captcha":
            return {"result": "blocked_captcha", "evidence": None,
                    "errors": ["The site asked for a CAPTCHA. Solve it in the browser window."]}  # fmt: skip
    errors: list[str] = []
    try:
        errors = await page.evaluate(ERRORS_JS)
    except Exception:  # noqa: BLE001, S110, S112 (page busy; try the next one)
        pass
    if errors and page.url == before:
        return {"result": "failed", "evidence": None, "errors": errors}
    return {"result": "unconfirmed", "evidence": None, "errors": errors}
