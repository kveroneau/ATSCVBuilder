import io
import re
from Acquisition import aq_inner, aq_parent
from docx import Document
from OFS.Folder import Folder
from OFS.SimpleItem import SimpleItem
from Products.PageTemplates.PageTemplateFile import PageTemplateFile
from zope.interface import implementer
from OFS.interfaces import IFolder, ISimpleItem
from OFS.role import RoleManager
from AccessControl import ClassSecurityInfo
from AccessControl.Permissions import view_management_screens

_TAG_PREFIX_RE = re.compile(r"^\[([^\]]+)\]\s*(.+)$")

# Common English stopwords ignored during job description keyword diffing
_STOPWORDS = frozenset(
    {
        "about", "above", "across", "after", "against", "along", "also", "among",
        "and", "any", "are", "around", "because", "been", "before", "being",
        "below", "between", "both", "but", "can", "could", "daily", "degree",
        "demonstrated", "ability", "including", "knowledge", "experience",
        "working", "strong", "skills", "team", "work", "with", "will", "you",
        "your", "our", "the", "for", "from", "have", "has", "had", "into",
        "more", "most", "must", "need", "other", "over", "role", "such", "than",
        "that", "their", "them", "then", "there", "these", "they", "this",
        "those", "through", "under", "using", "very", "well", "what", "when",
        "where", "which", "while", "who", "within", "without", "years", "year",
    }
)


def _parse_tagged_line(raw_line: str) -> tuple[set[str], str]:
    """
    Parse '[tag1, tag2] Actual text' -> ({'tag1', 'tag2'}, 'Actual text').
    Lines without a bracket prefix return (set(), cleaned_line).
    """
    line = _normalize(raw_line)
    m = _TAG_PREFIX_RE.match(line)
    if not m:
        return set(), line
    tags = {t.strip().lower() for t in m.group(1).split(",") if t.strip()}
    text = _normalize(m.group(2))
    return tags, text


def _filter_and_rank_lines(
    raw_lines: list[str],
    include_tags: set[str],
    exclude_tags: set[str],
) -> list[str]:
    """
    Filter lines by tag rules and rank tag-matched lines ahead of untagged lines.
    - Lines matching any exclude_tag are dropped.
    - If include_tags is non-empty, tagged lines must match at least one include_tag;
      untagged lines are kept as baseline items below matched items.
    """
    matched: list[str] = []
    baseline: list[str] = []

    for raw in raw_lines:
        tags, text = _parse_tagged_line(raw)
        if not text:
            continue
        if exclude_tags and (tags & exclude_tags):
            continue
        if tags:
            if not include_tags or (tags & include_tags):
                matched.append(text)
        else:
            baseline.append(text)

    return matched + baseline


def _extract_jd_keywords(job_description: str, resume_text: str) -> dict[str, list[str]]:
    """
    Compare significant tokens & bigrams from a pasted job description against
    the generated .docx linear text stream.
    """
    jd_clean = (job_description or "").strip()
    if not jd_clean:
        return {"matched": [], "missing": []}

    resume_lower = (resume_text or "").lower()

    # Capture technical terms (including C++, C#, .NET, CI/CD, systemd-nspawn, etc.)
    raw_tokens = re.findall(r"[A-Za-z][A-Za-z0-9.+#/_-]{2,}", jd_clean)
    seen: set[str] = set()
    candidates: list[str] = []
    for tok in raw_tokens:
        norm = tok.strip(".,;:()[]{}\"'").lower()
        if len(norm) < 3 or norm in _STOPWORDS or norm in seen:
            continue
        seen.add(norm)
        candidates.append(tok.strip(".,;:()[]{}\"'"))

    matched: list[str] = []
    missing: list[str] = []
    for term in candidates:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term.lower()) + r"(?![A-Za-z0-9])"
        if re.search(pattern, resume_lower):
            matched.append(term)
        else:
            missing.append(term)

    return {
        "matched": matched[:40],
        "missing": missing[:40],
    }

def _find_ancestor_cv(context):
    """Walk acquisition parents until an 'ATS CV Builder' folder is found."""
    obj = aq_inner(context)
    while obj is not None:
        if getattr(obj, "meta_type", "") == "ATS CV Builder":
            return obj
        obj = aq_parent(obj)
    return None

APPLICATION_STAGES = (
    "Wishlist",
    "Applied",
    "Screening",
    "Interview",
    "Offer",
    "Rejected",
    "Withdrawn",
)


@implementer(ISimpleItem)
class JobApplication(SimpleItem):
    """
    Tracks a single job application, recruiter/hiring contact, job URL,
    progression stage, and reference to the submitted TailoredCV object.
    """

    meta_type = "Job Application"

    manage_options = (
        {"label": "Edit Application", "action": "manage_editForm"},
        {"label": "Undo", "action": "manage_UndoForm"},
        {"label": "View", "action": "index_html"},
    )

    security = ClassSecurityInfo()

    def __init__(
        self,
        id,
        title="",
        company="",
        role_title="",
        job_url="",
        contact_name="",
        contact_info="",
        status="Applied",
        applied_date="",
        tailored_cv_id="",
        notes="",
    ):
        self.id = id
        self.company = _normalize(company)
        self.role_title = _normalize(role_title)
        self.title = (
            _normalize(title)
            or f"{self.company} - {self.role_title}".strip(" -")
            or id
        )
        self.job_url = _normalize(job_url)
        self.contact_name = _normalize(contact_name)
        self.contact_info = _normalize(contact_info)
        self.status = status if status in APPLICATION_STAGES else "Applied"
        self.applied_date = _normalize(applied_date)
        self.tailored_cv_id = _normalize(tailored_cv_id)
        self.notes = (notes or "").strip()

    security.declareProtected(view_management_screens, 'manage_editForm')
    manage_editForm = PageTemplateFile("www/editApplication.zpt", globals())

    def available_stages(self) -> tuple[str, ...]:
        return APPLICATION_STAGES

    def available_tailored_cvs(self) -> list["TailoredCV"]:
        cv_root = _find_ancestor_cv(self)
        if cv_root is None:
            return []
        return cv_root.tailored_cv_variants()

    def get_submitted_cv(self):
        """Resolve the linked TailoredCV object anywhere under the ancestor CV folder."""
        if not self.tailored_cv_id:
            return None
        cv_root = _find_ancestor_cv(self)
        if cv_root is None:
            return None
        for variant in cv_root.tailored_cv_variants():
            if variant.getId() == self.tailored_cv_id:
                return variant
        return None

    security.declareProtected(view_management_screens, 'manage_edit')
    def manage_edit(
        self,
        title="",
        company="",
        role_title="",
        job_url="",
        contact_name="",
        contact_info="",
        status="Applied",
        applied_date="",
        tailored_cv_id="",
        notes="",
        REQUEST=None,
    ):
        """Update job application details and progression status."""
        self.company = _normalize(company)
        self.role_title = _normalize(role_title)
        self.job_url = _normalize(job_url)
        self.contact_name = _normalize(contact_name)
        self.contact_info = _normalize(contact_info)
        self.status = status if status in APPLICATION_STAGES else self.status
        self.applied_date = _normalize(applied_date)
        self.tailored_cv_id = _normalize(tailored_cv_id)
        self.notes = (notes or "").strip()
        self.title = (
            _normalize(title)
            or f"{self.company} - {self.role_title}".strip(" -")
            or self.id
        )
        if REQUEST is not None:
            REQUEST.RESPONSE.redirect(
                self.absolute_url() + "/manage_editForm?manage_tabs_message=Saved"
            )

    security.declareProtected(view_management_screens, 'set_status')
    def set_status(self, status: str, REQUEST=None):
        """Quick-update progression status directly from the Applications overview table."""
        if status in APPLICATION_STAGES:
            self.status = status
        if REQUEST is not None:
            parent = aq_parent(aq_inner(self))
            target = parent.absolute_url() + "/applications_view" if parent else self.absolute_url()
            REQUEST.RESPONSE.redirect(target)

    def index_html(self, REQUEST=None):
        return self.manage_editForm(REQUEST=REQUEST)


manage_addJobApplicationForm = PageTemplateFile("www/addApplication.zpt", globals())


def manage_addJobApplication(
    self,
    id,
    title="",
    company="",
    role_title="",
    job_url="",
    contact_name="",
    contact_info="",
    status="Applied",
    applied_date="",
    tailored_cv_id="",
    notes="",
    REQUEST=None,
):
    """Create a new JobApplication inside a CV folder or sub-folder."""
    cv_root = _find_ancestor_cv(self)
    if cv_root is None:
        raise ValueError("Job Application must be added inside an ATS CV Builder folder.")
    obj_id = _normalize(id)
    if not obj_id:
        raise ValueError("An object ID is required.")
    obj = JobApplication(
        obj_id,
        title=title,
        company=company,
        role_title=role_title,
        job_url=job_url,
        contact_name=contact_name,
        contact_info=contact_info,
        status=status,
        applied_date=applied_date,
        tailored_cv_id=tailored_cv_id,
        notes=notes,
    )
    self._setObject(obj_id, obj)
    if REQUEST is not None:
        REQUEST.RESPONSE.redirect(cv_root.absolute_url() + "/applications_view")

@implementer(ISimpleItem)
class TailoredCV(SimpleItem):
    """
    Job-specific CV variant placed inside a parent CV folder.
    Inherits contact info, education, and experience from aq_parent while
    allowing targeted headline, summary, tag filtering, and JD gap checks.
    """

    meta_type = "Tailored CV Variant"

    manage_options = (
        {"label": "Edit Variant", "action": "manage_editForm"},
        {"label": "Parser & JD Check", "action": "parser_report"},
        {"label": "Undo", "action": "manage_UndoForm"},
        {"label": "View", "action": "index_html"},
    )

    security = ClassSecurityInfo()

    def __init__(
        self,
        id,
        title="",
        target_role="",
        target_company="",
        headline_override="",
        summary_override="",
        include_tags="",
        exclude_tags="",
        extra_skills_text="",
        job_description="",
    ):
        self.id = id
        self.target_role = target_role
        self.target_company = target_company
        self.title = title or f"{target_role} - {target_company}".strip(" -") or id
        self.headline_override = headline_override
        self.summary_override = summary_override
        self.include_tags = include_tags
        self.exclude_tags = exclude_tags
        self.extra_skills_text = extra_skills_text
        self.job_description = job_description

    security.declareProtected(view_management_screens, 'manage_editForm')
    manage_editForm = PageTemplateFile("www/editTailoredCV.zpt", globals())
    security.declareProtected(view_management_screens, 'parser_report')
    parser_report = PageTemplateFile("www/viewTailoredReport.zpt", globals())

    security.declareProtected(view_management_screens, 'manage_edit')
    def manage_edit(
        self,
        title="",
        target_role="",
        target_company="",
        headline_override="",
        summary_override="",
        include_tags="",
        exclude_tags="",
        extra_skills_text="",
        job_description="",
        REQUEST=None,
    ):
        """Update tailored CV variant settings."""
        self.target_role = _normalize(target_role)
        self.target_company = _normalize(target_company)
        self.headline_override = _normalize(headline_override)
        self.summary_override = (summary_override or "").strip()
        self.include_tags = _normalize(include_tags)
        self.exclude_tags = _normalize(exclude_tags)
        self.extra_skills_text = (extra_skills_text or "").strip()
        self.job_description = (job_description or "").strip()
        self.title = (
            _normalize(title)
            or f"{self.target_role} - {self.target_company}".strip(" -")
            or self.id
        )
        if REQUEST is not None:
            REQUEST.RESPONSE.redirect(
                self.absolute_url() + "/manage_editForm?manage_tabs_message=Saved"
            )

    def _parent_cv(self):
        parent = aq_parent(aq_inner(self))
        if parent is None or getattr(parent, "meta_type", "") != "ATS CV Builder":
            raise ValueError("TailoredCV must be placed inside an ATS CV Builder folder.")
        return parent

    def _tag_sets(self) -> tuple[set[str], set[str]]:
        inc = {t.strip().lower() for t in (self.include_tags or "").split(",") if t.strip()}
        exc = {t.strip().lower() for t in (self.exclude_tags or "").split(",") if t.strip()}
        return inc, exc

    def build_docx_bytes(self) -> bytes:
        """Generate a tailored .docx using parent CV data plus variant overrides."""
        master = self._parent_cv()
        inc_tags, exc_tags = self._tag_sets()

        doc = Document()
        for section in doc.sections:
            section.top_margin = 685800
            section.bottom_margin = 685800
            section.left_margin = 685800
            section.right_margin = 685800

        # 1. Name & Optional Target Headline
        if master.full_name:
            p_name = doc.add_heading(_normalize(master.full_name), level=1)
            p_name.paragraph_format.space_after = 20000

        headline = _normalize(self.headline_override) or _normalize(self.target_role)
        if headline:
            p_head = doc.add_paragraph(headline)
            p_head.paragraph_format.space_after = 30000
            if p_head.runs:
                p_head.runs[0].bold = True

        # 2. Contact Block (in body)
        contact_parts = [
            part
            for part in (
                [
                    _normalize(master.location),
                    _normalize(master.phone),
                    _normalize(master.email),
                ]
                + [_normalize(u) for u in _split_lines(master.links_text)]
            )
            if part
        ]
        if contact_parts:
            p_contact = doc.add_paragraph(" | ".join(contact_parts))
            p_contact.paragraph_format.space_after = 100000

        # 3. Summary (override or master)
        summary_text = _normalize(self.summary_override) or _normalize(master.summary)
        if summary_text:
            doc.add_heading("Summary", level=2)
            p_sum = doc.add_paragraph(summary_text)
            p_sum.paragraph_format.space_after = 100000

        # 4. Technical Skills (extra tailored skills first, then filtered/ranked master skills)
        extra_skills = [_normalize(line) for line in _split_lines(self.extra_skills_text)]
        master_skills = _filter_and_rank_lines(
            _split_lines(master.skills_text), inc_tags, exc_tags
        )
        all_skills = extra_skills + [s for s in master_skills if s not in extra_skills]
        if all_skills:
            doc.add_heading("Technical Skills", level=2)
            for line in all_skills:
                p_skill = doc.add_paragraph(line)
                p_skill.paragraph_format.space_after = 30000

        # 5. Experience Entries (filtered/ranked bullets per entry)
        entries = master.experience_entries()
        if entries:
            doc.add_heading("Experience", level=2)
            for entry in entries:
                bullets = _filter_and_rank_lines(
                    _split_lines(entry.bullets_text), inc_tags, exc_tags
                )
                bullets = [_normalize(b.lstrip("-*• ")) for b in bullets]
                if not bullets:
                    continue

                header_bits = [
                    _normalize(entry.role),
                    _normalize(entry.company),
                    _normalize(entry.location),
                    _normalize(entry.dates),
                ]
                header_line = " | ".join([b for b in header_bits if b])
                if header_line:
                    p_role = doc.add_paragraph(header_line)
                    p_role.paragraph_format.space_before = 60000
                    p_role.paragraph_format.space_after = 20000
                    if p_role.runs:
                        p_role.runs[0].bold = True

                for bullet in bullets:
                    p_bul = doc.add_paragraph(bullet, style="List Bullet")
                    p_bul.paragraph_format.space_after = 20000

        # 6. Education
        edu_lines = [_normalize(line) for line in _split_lines(master.education_text)]
        if edu_lines:
            doc.add_heading("Education", level=2)
            for line in edu_lines:
                p_edu = doc.add_paragraph(line)
                p_edu.paragraph_format.space_after = 30000

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    def analyze_docx_bytes(self) -> dict:
        """Run ATS parser extraction + Job Description keyword comparison."""
        master = self._parent_cv()
        payload = self.build_docx_bytes()
        report = master.analyze_docx_bytes(raw_bytes=payload)
        kw = _extract_jd_keywords(self.job_description, report["flat_text"])
        report["jd_matched"] = kw["matched"]
        report["jd_missing"] = kw["missing"]
        return report

    def download_docx(self, REQUEST=None, RESPONSE=None):
        """Stream the tailored .docx file to the browser."""
        resp = RESPONSE or (REQUEST.RESPONSE if REQUEST is not None else None)
        payload = self.build_docx_bytes()
        filename = f"{self.getId() or 'tailored-resume'}.docx"
        if resp is not None:
            resp.setHeader(
                "Content-Type",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            resp.setHeader("Content-Disposition", f'attachment; filename="{filename}"')
            resp.setHeader("Content-Length", str(len(payload)))
        return payload

    def index_html(self, REQUEST=None):
        return self.parser_report(REQUEST=REQUEST)


manage_addTailoredCVForm = PageTemplateFile("www/addTailoredCV.zpt", globals())


def manage_addTailoredCV(
    self,
    id,
    title="",
    target_role="",
    target_company="",
    headline_override="",
    summary_override="",
    include_tags="",
    exclude_tags="",
    extra_skills_text="",
    job_description="",
    REQUEST=None,
):
    """Create a new TailoredCV inside a parent CV folder."""
    if getattr(self, "meta_type", "") != "ATS CV Builder":
        raise ValueError("Tailored CV Variant must be added inside an ATS CV Builder folder.")
    obj_id = _normalize(id)
    if not obj_id:
        raise ValueError("An object ID is required.")
    obj = TailoredCV(
        obj_id,
        title=title,
        target_role=target_role,
        target_company=target_company,
        headline_override=headline_override,
        summary_override=summary_override,
        include_tags=include_tags,
        exclude_tags=exclude_tags,
        extra_skills_text=extra_skills_text,
        job_description=job_description,
    )
    self._setObject(obj_id, obj)
    if REQUEST is not None:
        REQUEST.RESPONSE.redirect(self.absolute_url() + "/manage_main")

def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _split_lines(raw: str) -> list[str]:
    return [line.strip() for line in (raw or "").splitlines() if line.strip()]


@implementer(ISimpleItem)
class ExperienceEntry(SimpleItem):
    meta_type = "CV Experience Entry"

    manage_options = (
        {"label": "Edit", "action": "manage_editForm"},
        {"label": "Undo", "action": "manage_UndoForm"},
    )

    def __init__(
        self,
        id,
        title="",
        role="",
        company="",
        location="",
        dates="",
        bullets_text="",
    ):
        self.id = id
        self.title = title or role
        self.role = role
        self.company = company
        self.location = location
        self.dates = dates
        self.bullets_text = bullets_text

    manage_editForm = PageTemplateFile("www/editEntry.zpt", globals())

    def manage_edit(
        self,
        role="",
        company="",
        location="",
        dates="",
        bullets_text="",
        title="",
        REQUEST=None,
    ):
        """Update experience entry fields."""
        self.role = _normalize(role)
        self.company = _normalize(company)
        self.location = _normalize(location)
        self.dates = _normalize(dates)
        self.bullets_text = (bullets_text or "").strip()
        self.title = _normalize(title) or f"{self.role} - {self.company}".strip(" -")
        if REQUEST is not None:
            REQUEST.RESPONSE.redirect(self.absolute_url() + "/manage_editForm?manage_tabs_message=Saved")

    def bullet_list(self) -> list[str]:
        return [_normalize(b.lstrip("-*• ")) for b in _split_lines(self.bullets_text)]

manage_addExperienceEntryForm = PageTemplateFile("www/addEntry.zpt", globals())

def manage_addExperienceEntry(
    self,
    id,
    role="",
    company="",
    location="",
    dates="",
    bullets_text="",
    title="",
    REQUEST=None,
):
    """Add a new ExperienceEntry inside a CV folder."""
    entry_id = _normalize(id)
    if not entry_id:
        raise ValueError("An object ID is required.")
    obj = ExperienceEntry(
        entry_id,
        title=title,
        role=role,
        company=company,
        location=location,
        dates=dates,
        bullets_text=bullets_text,
    )
    self._setObject(entry_id, obj)
    if REQUEST is not None:
        REQUEST.RESPONSE.redirect(self.absolute_url() + "/manage_main")


@implementer(IFolder)
class CV(Folder):
    meta_type = "ATS CV Builder"

    manage_options = (
        {"label": "Edit CV", "action": "manage_editForm"},
        {"label": "Applications", "action": "applications_view"},
        {"label": "Parser Test", "action": "parser_report"},
        {"label": "Contents", "action": "manage_main"},
        {"label": "View", "action": "index_html"},
    )+RoleManager.manage_options

    security = ClassSecurityInfo()

    def __init__(
        self,
        id,
        title="",
        full_name="",
        location="",
        phone="",
        email="",
        links_text="",
        summary="",
        skills_text="",
        education_text="",
    ):
        super().__init__(id)
        self.title = title or (f"{full_name} - CV".strip(" -"))
        self.full_name = full_name
        self.location = location
        self.phone = phone
        self.email = email
        self.links_text = links_text
        self.summary = summary
        self.skills_text = skills_text
        self.education_text = education_text

    security.declareProtected(view_management_screens, 'manage_editForm')
    manage_editForm = PageTemplateFile("www/editCV.zpt", globals())
    security.declareProtected(view_management_screens, 'parser_report')
    parser_report = PageTemplateFile("www/viewReport.zpt", globals())

    def manage_edit(
        self,
        title="",
        full_name="",
        location="",
        phone="",
        email="",
        links_text="",
        summary="",
        skills_text="",
        education_text="",
        REQUEST=None,
    ):
        """Update top-level CV metadata and sections."""
        self.full_name = _normalize(full_name)
        self.location = _normalize(location)
        self.phone = _normalize(phone)
        self.email = _normalize(email)
        self.links_text = (links_text or "").strip()
        self.summary = (summary or "").strip()
        self.skills_text = (skills_text or "").strip()
        self.education_text = (education_text or "").strip()
        self.title = _normalize(title) or (f"{self.full_name} - CV".strip(" -"))
        if REQUEST is not None:
            REQUEST.RESPONSE.redirect(self.absolute_url() + "/manage_editForm?manage_tabs_message=Saved")

    def experience_entries(self) -> list[ExperienceEntry]:
        return [
            obj
            for _, obj in self.objectItems()
            if isinstance(obj, ExperienceEntry)
        ]

    def build_docx_bytes(self) -> bytes:
        """Build a clean, single-column ATS-friendly .docx in memory."""
        doc = Document()

        # Keep margins clean and predictable (0.75 in)
        for section in doc.sections:
            section.top_margin = 685800     # 0.75 in in EMUs (914400 EMU/in)
            section.bottom_margin = 685800
            section.left_margin = 685800
            section.right_margin = 685800

        # 1. Header block in body (never in page header)
        if self.full_name:
            p_name = doc.add_heading(_normalize(self.full_name), level=1)
            p_name.paragraph_format.space_after = 40000

        contact_parts = [
            part
            for part in (
                [
                    _normalize(self.location),
                    _normalize(self.phone),
                    _normalize(self.email),
                ]
                + [_normalize(u) for u in _split_lines(self.links_text)]
            )
            if part
        ]
        if contact_parts:
            p_contact = doc.add_paragraph(" | ".join(contact_parts))
            p_contact.paragraph_format.space_after = 100000

        # 2. Summary
        summary_clean = _normalize(self.summary)
        if summary_clean:
            doc.add_heading("Summary", level=2)
            p_sum = doc.add_paragraph(summary_clean)
            p_sum.paragraph_format.space_after = 100000

        # 3. Technical Skills (one line per category)
        skill_lines = [_parse_tagged_line(line)[1] for line in _split_lines(self.skills_text)]
        if skill_lines:
            doc.add_heading("Technical Skills", level=2)
            for line in skill_lines:
                p_skill = doc.add_paragraph(line)
                p_skill.paragraph_format.space_after = 30000

        # 4. Experience entries in folder order
        entries = self.experience_entries()
        if entries:
            doc.add_heading("Experience", level=2)
            for entry in entries:
                header_bits = [
                    _normalize(entry.role),
                    _normalize(entry.company),
                    _normalize(entry.location),
                    _normalize(entry.dates),
                ]
                header_line = " | ".join([b for b in header_bits if b])
                if header_line:
                    p_role = doc.add_paragraph(header_line)
                    p_role.paragraph_format.space_before = 60000
                    p_role.paragraph_format.space_after = 20000
                    if p_role.runs:
                        p_role.runs[0].bold = True

                for bullet in entry.bullet_list():
                    p_bul = doc.add_paragraph(bullet, style="List Bullet")
                    p_bul.paragraph_format.space_after = 20000

        # 5. Education
        edu_lines = [_parse_tagged_line(line)[1] for line in _split_lines(self.education_text)]
        if edu_lines:
            doc.add_heading("Education", level=2)
            for line in edu_lines:
                p_edu = doc.add_paragraph(line)
                p_edu.paragraph_format.space_after = 30000

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    def analyze_docx_bytes(self, raw_bytes: bytes | None = None) -> dict:
        """Parse generated .docx bytes and report linear text and ATS risk signals."""
        data = raw_bytes if raw_bytes is not None else self.build_docx_bytes()
        doc = Document(io.BytesIO(data))

        hf_lines = []
        for idx, section in enumerate(doc.sections, start=1):
            for kind, container in (("HEADER", section.header), ("FOOTER", section.footer)):
                for p in container.paragraphs:
                    txt = _normalize(p.text)
                    if txt:
                        hf_lines.append(f"[S{idx} {kind}] {txt}")


        w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        body_lines = []
        table_count = 0
        body = doc.element.body
        for child in body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                run_texts = [t.text for t in child.findall(f".//{w_ns}t") if t.text]
                txt = _normalize("".join(run_texts))
                if txt:
                    body_lines.append(txt)
            elif tag == "tbl":
                table_count += 1
                row_texts = []
                for tr in child.findall(f".//{w_ns}tr"):
                    cells = [
                        _normalize("".join(t.text for t in tc.findall(f".//{w_ns}t") if t.text))
                        for tc in tr.findall(f"./{w_ns}tc")
                    ]
                    if any(cells):
                        row_texts.append(" | ".join(cells))
                if row_texts:
                    body_lines.append("[TABLE] " + " // ".join(row_texts))

        flat_text = "\n".join(hf_lines + body_lines)
        emails = sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", flat_text)))
        phones = sorted(set(re.findall(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}", flat_text)))
        urls = sorted(set(re.findall(r"https?://[^\s|]+|www\.[^\s|]+", flat_text)))

        warnings = []
        if hf_lines:
            warnings.append("Header or footer text detected; parsers sometimes skip headers/footers.")
        if table_count > 0:
            warnings.append(f"Found {table_count} table(s); multi-column tables can scramble reading order.")
        if not emails:
            warnings.append("No email address detected in extracted text.")
        if not phones:
            warnings.append("No phone number detected in extracted text.")
        if not body_lines:
            warnings.append("Body text stream is empty.")

        return {
            "byte_length": len(data),
            "char_count": len(flat_text),
            "hf_lines": hf_lines,
            "body_lines": body_lines,
            "flat_text": flat_text,
            "emails": emails,
            "phones": phones,
            "urls": urls,
            "table_count": table_count,
            "warnings": warnings,
        }

    def download_docx(self, REQUEST=None, RESPONSE=None):
        """Stream the generated .docx file to the browser."""
        resp = RESPONSE or (REQUEST.RESPONSE if REQUEST is not None else None)
        payload = self.build_docx_bytes()
        filename = f"{self.getId() or 'resume'}.docx"
        if resp is not None:
            resp.setHeader("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            resp.setHeader("Content-Disposition", f'attachment; filename="{filename}"')
            resp.setHeader("Content-Length", str(len(payload)))
        return payload

    def index_html(self, REQUEST=None):
        """Default public/ZMI view redirects to the parser verification report."""
        return self.parser_report(REQUEST=REQUEST)

    applications_view = PageTemplateFile("www/viewApplications.zpt", globals())

    def tailored_cv_variants(self) -> list["TailoredCV"]:
        """Return all TailoredCV variants inside this CV folder (and sub-folders)."""
        found = []
        for _, obj in self.objectItems():
            if getattr(obj, "meta_type", "") == "Tailored CV Variant":
                found.append(obj)
            elif getattr(obj, "isPrincipiaFolderish", False) and hasattr(obj, "objectItems"):
                for _, sub in obj.objectItems():
                    if getattr(sub, "meta_type", "") == "Tailored CV Variant":
                        found.append(sub)
        return found

    def job_applications(self, status_filter: str = "") -> list["JobApplication"]:
        """
        Return JobApplication objects inside this CV folder, optionally filtered
        by status ('ACTIVE' for open pipeline stages, or an exact stage name).
        """
        apps = [
            obj
            for _, obj in self.objectItems()
            if getattr(obj, "meta_type", "") == "Job Application"
        ]
        filt = _normalize(status_filter)
        if not filt or filt.upper() == "ALL":
            return apps
        if filt.upper() == "ACTIVE":
            closed = {"Rejected", "Withdrawn"}
            return [a for a in apps if a.status not in closed]
        return [a for a in apps if a.status.lower() == filt.lower()]

    def application_status_counts(self) -> dict[str, int]:
        """Return counts per progression stage for quick summary badges."""
        counts = {stage: 0 for stage in APPLICATION_STAGES}
        for app in self.job_applications():
            if app.status in counts:
                counts[app.status] += 1
        return counts


manage_addCVForm = PageTemplateFile("www/addCV.zpt", globals())

def manage_addCV(
    self,
    id,
    title="",
    full_name="",
    location="",
    phone="",
    email="",
    links_text="",
    summary="",
    skills_text="",
    education_text="",
    REQUEST=None,
):
    """Create a new ATS CV Builder folder."""
    obj_id = _normalize(id)
    if not obj_id:
        raise ValueError("An object ID is required.")
    obj = CV(
        obj_id,
        title=title,
        full_name=full_name,
        location=location,
        phone=phone,
        email=email,
        links_text=links_text,
        summary=summary,
        skills_text=skills_text,
        education_text=education_text,
    )
    self._setObject(obj_id, obj)
    if REQUEST is not None:
        REQUEST.RESPONSE.redirect(self.absolute_url() + "/manage_main")
