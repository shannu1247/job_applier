"""Site adapters: what is special about a job site. Everything else is generic.

An adapter knows: which URLs it handles, where the form is, exact field names, the
submit button and the signs of success. Picked by URL; `generic` is the fallback.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

GENERIC_SUBMIT = [
    "button[type=submit]",
    "input[type=submit]",
    "button:has-text('Submit application')",
    "button:has-text('Submit Application')",
    "button:has-text('Submit')",
    "button:has-text('Apply')",
]
GENERIC_SUCCESS_TEXT = re.compile(
    r"thank(s| you) for (applying|your application|your interest)|"
    r"application (has been |was )?(received|submitted|sent)|"
    r"we('ve| have) received your application|successfully (applied|submitted)",
    re.I,
)


@dataclass(frozen=True)
class Adapter:
    name: str
    hosts: tuple[str, ...] = ()
    known_names: dict[str, str] = field(default_factory=dict)  # input name/id -> profile key
    submit: tuple[str, ...] = ()
    success_url: re.Pattern[str] | None = None
    supported: bool = True
    unsupported_reason: str = ""

    def matches(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return any(host == h or host.endswith("." + h) for h in self.hosts)

    def form_url(self, url: str) -> str:
        return url

    def submit_selectors(self) -> list[str]:
        return [*self.submit, *GENERIC_SUBMIT]

    def is_success(self, url: str, text: str) -> str | None:
        """Evidence of success, or None."""
        if self.success_url and self.success_url.search(url):
            return f"Confirmation page: {url}"
        m = GENERIC_SUCCESS_TEXT.search(text)
        if m:
            return f"Page says: “{m.group(0)}”"
        return None


class Lever(Adapter):
    def form_url(self, url: str) -> str:
        # jobs.lever.co/<company>/<id>  ->  .../apply (the form lives there)
        p = urlsplit(url)
        parts = [x for x in p.path.split("/") if x]
        if len(parts) == 2 and not parts[-1].startswith("apply"):
            return urlunsplit((p.scheme, p.netloc, "/".join(["", *parts, "apply"]), "", ""))
        return url


GREENHOUSE = Adapter(
    name="greenhouse",
    hosts=("greenhouse.io",),
    known_names={
        "first_name": "first_name",
        "last_name": "last_name",
        "email": "email",
        "phone": "phone",
        "resume": "resume",
        "job_application[first_name]": "first_name",
        "job_application[last_name]": "last_name",
        "job_application[email]": "email",
        "job_application[phone]": "phone",
    },  # fmt: skip
    submit=("#submit_app", "button:has-text('Submit application')", "button[type=submit]"),
    success_url=re.compile(r"/confirmation|/thank", re.I),
)

LEVER = Lever(
    name="lever",
    hosts=("lever.co",),
    known_names={
        "name": "full_name",
        "email": "email",
        "phone": "phone",
        "org": "current_company",
        "location": "location",
        "resume": "resume",
        "urls[LinkedIn]": "linkedin",
        "urls[GitHub]": "github",
        "urls[Portfolio]": "portfolio",
        "urls[Other]": "portfolio",
    },  # fmt: skip
    submit=("#btn-submit", "button:has-text('Submit application')"),
    success_url=re.compile(r"/thanks", re.I),
)

WORKDAY = Adapter(
    name="workday",
    hosts=("myworkdayjobs.com", "myworkday.com", "workday.com"),
    supported=False,
    unsupported_reason=(
        "Workday sites need an account per company and several pages; filling them is not "
        "built yet. The page is open: apply there yourself, then tell the app."
    ),
)

LINKEDIN = Adapter(
    name="linkedin",
    hosts=("linkedin.com",),
    supported=False,
    unsupported_reason=(
        "LinkedIn does not allow automated applications, so the app never fills forms there. "
        "Apply on LinkedIn yourself, then tell the app."
    ),
)

GENERIC = Adapter(name="generic")

ADAPTERS = [LINKEDIN, WORKDAY, GREENHOUSE, LEVER]


def pick_adapter(url: str) -> Adapter:
    for a in ADAPTERS:
        if a.matches(url):
            return a
    return GENERIC
