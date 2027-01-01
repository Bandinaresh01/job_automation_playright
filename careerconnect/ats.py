import re
from urllib.parse import urlsplit


class Review(Exception):
    def __init__(self, status="MANUAL_REVIEW", note="Check form"):
        self.status = status
        self.note = note


class BaseATSAdapter:
    selector = "form"
    aliases = {}

    def __init__(self, page):
        self.page = page
        self.initial_url = page.url
        self.uploaded = False
        self.audit = []

    def verify_job(self):
        if self.page.url != self.initial_url:
            raise Review()
        text = self.page.locator("body").inner_text(timeout=5000)
        if re.search(
            "no longer accepting|position has been filled|job (is )?closed|posting has expired",
            text,
            re.I,
        ):
            raise Review("EXPIRED")
        if re.search("already applied|already submitted an application", text, re.I):
            raise Review("ALREADY_APPLIED")
        if re.search(
            "automated applications (are )?(not|prohibited)|no bots", text, re.I
        ):
            raise Review()
        if (
            re.search(
                "captcha|one.time (code|password)|sign in to apply|verify you are human|create an account to apply",
                text,
                re.I,
            )
            or self.page.locator(
                'input[type=password]:visible,iframe[src*="captcha"],[autocomplete=one-time-code]'
            ).count()
        ):
            raise Review("AUTH_REQUIRED")

    def detect_application_form(self):
        self.verify_job()
        self.form = self.page.locator(self.selector).filter(visible=True)
        if not self.form.count():
            self.form = self.page.locator("form:visible")
        if self.form.count() != 1:
            raise Review()
        if self.form.evaluate(
            "f=> f.action && new URL(f.action,location.href).origin!==location.origin"
        ):
            raise Review()

    def extract_fields(self):
        self.fields = self.form.locator(
            "input:not([type=hidden],[type=submit],[type=button]):visible,select:visible,textarea:visible,input[type=file]"
        )
        return self.fields.evaluate_all(
            """xs=>xs.map(e=>({id:e.id||e.name,label:[e.closest('fieldset')?.querySelector('legend')?.innerText,...Array.from(e.labels||[],l=>l.innerText),e.getAttribute('aria-label')].filter(Boolean).join(' '),placeholder:e.placeholder||'',type:e.type,options:Array.from(e.options||[],o=>o.label),required:e.required||e.getAttribute('aria-required')==='true',value:['radio','checkbox'].includes(e.type)?e.value:''}))"""
        )

    def upload_resume(self, field, path):
        field.set_input_files(str(path))
        self.uploaded = True

    def fill_application(self, c, path, mapper=None, answers=None, cover=None):
        answers = answers or {}
        self.detect_application_form()
        metadata = self.extract_fields()
        for i, m in enumerate(metadata):
            field = self.fields.nth(i)
            if field.is_disabled():
                continue
            label = re.sub(
                "[^a-z0-9]+", " ", (m["label"] or m["placeholder"] or m["id"]).lower()
            ).strip()
            kind = m["type"]
            if kind == "file":
                if re.search(r"\b(resume|cv|r sum)\b", label):
                    self.upload_resume(field, path)
                elif "cover" in label and cover:
                    field.set_input_files(str(cover))
                elif m["required"]:
                    raise Review("MISSING_INFORMATION", "Attachment required")
                continue
            mapping = {
                "name": "full_name",
                "full name": "full_name",
                "email": "email",
                "email address": "email",
                "phone": "phone",
                "phone number": "phone",
                "location": "location",
                "city": "location",
                "current location": "location",
            }
            key = mapping.get(label) or self.aliases.get(m["id"])
            choice = answers.get(label)
            if kind in ("radio", "checkbox"):
                if choice is None:
                    raise Review("MANUAL_REVIEW", "Unapproved choice")
                if choice == m["value"]:
                    field.check()
                elif kind == "checkbox":
                    field.uncheck()
                continue
            if choice is not None:
                if choice not in c.__class__.model_fields:
                    raise Review(
                        "MANUAL_REVIEW", "Map this question to a profile field"
                    )
                key = choice
            if not key and mapper:
                key = mapper(m)
            if key in ("first_name", "last_name"):
                parts = c.full_name.split()
                if len(parts) != 2:
                    raise Review("MISSING_INFORMATION", "Check name")
                value = parts[0 if key == "first_name" else 1]
            else:
                value = getattr(c, key, "") if key else ""
            if not value:
                raise Review("MISSING_INFORMATION", "Unmapped or empty answer")
            if kind == "select-one":
                if value not in m["options"]:
                    raise Review()
                field.select_option(label=value)
            elif kind in ("text", "textarea", "tel", "email", "url", "number"):
                field.fill(value)
            else:
                raise Review()
            self.audit.append((field, value, kind))
        self.snapshot = self.extract_fields()
        if self.snapshot != metadata:
            raise Review()
        self.controls = self.fields.evaluate_all(
            "xs=>xs.map(e=>[e.checked,e.files?.[0]?.name,e.files?.[0]?.size])"
        )
        self.validate_application()

    def validate_application(self):
        self.verify_job()
        if self.extract_fields() != self.snapshot:
            raise Review()
        if (
            self.fields.evaluate_all(
                "xs=>xs.map(e=>[e.checked,e.files?.[0]?.name,e.files?.[0]?.size])"
            )
            != self.controls
        ):
            raise Review()
        if self.form.locator(":invalid,[aria-invalid=true],.error:visible").count():
            raise Review("MISSING_INFORMATION", "Validation failed")
        for field, value, kind in self.audit:
            if (
                field.locator("option:checked").inner_text()
                if kind == "select-one"
                else field.input_value()
            ) != value:
                raise Review()

    def prepare(self, *args, **kwargs):
        for _ in range(6):
            self.audit = []
            self.fill_application(*args, **kwargs)
            nxt = self.form.get_by_role(
                "button", name=re.compile("^(next|continue|review)$", re.I)
            )
            if not nxt.count():
                if not self.uploaded:
                    raise Review("MISSING_INFORMATION", "Resume input missing")
                return
            if nxt.count() != 1 or nxt.evaluate("b=>b.type!=='button'"):
                raise Review()
            old = self.form.inner_text()
            nxt.click()
            self.page.wait_for_function(
                "t=>!Array.from(document.forms).some(f=>f.innerText===t)",
                arg=old,
                timeout=5000,
            )
        raise Review()

    def submit_application(self):
        self.validate_application()
        button = self.form.get_by_role(
            "button", name=re.compile("^submit( application)?$", re.I)
        )
        if button.count() != 1:
            raise Review()
        if button.evaluate(
            "b=>new URL(b.getAttribute('formaction')||b.form.action||location.href,location.href).origin!==location.origin"
        ):
            raise Review()
        button.click(timeout=6000)

    def verify_submission(self):
        signal = self.page.get_by_text(
            re.compile(
                r"^(application submitted( successfully)?|thank you for applying|we have received your application|your application has been submitted)[.!]?$",
                re.I,
            )
        )
        signal.first.wait_for(state="visible", timeout=8000)
        code = self.page.locator(
            "#confirmation-id:visible,[data-confirmation-id]:visible"
        )
        return (
            signal.first.inner_text()
            + " "
            + (code.first.inner_text() if code.count() else "")
        )


class Greenhouse(BaseATSAdapter):
    selector = "#application_form,form#application-form"
    aliases = {
        "first_name": "first_name",
        "last_name": "last_name",
        "email": "email",
        "phone": "phone",
    }


class Lever(BaseATSAdapter):
    selector = "form#application-form,form.application-form"
    aliases = {"name": "full_name", "phone": "phone", "email": "email"}


class Ashby(BaseATSAdapter):
    selector = 'form[data-testid="application-form"]'
    aliases = {"_systemfield_name": "full_name", "_systemfield_email": "email"}


class Generic(BaseATSAdapter):
    pass


def adapter(url):
    host = urlsplit(url).hostname or ""
    for domain, cls in [
        ("greenhouse.io", Greenhouse),
        ("lever.co", Lever),
        ("ashbyhq.com", Ashby),
    ]:
        if host.endswith("." + domain):
            return cls
    return Generic
