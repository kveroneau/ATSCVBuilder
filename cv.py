import io
import re
from docx import Document
from OFS.Folder import Folder
from OFS.SimpleItem import SimpleItem
from Products.PageTemplates.PageTemplateFile import PageTemplateFile
from zope.interface import implementer
from OFS.interfaces import IFolder, ISimpleItem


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
        {"label": "Parser Test", "action": "parser_report"},
        {"label": "Contents", "action": "manage_main"},
        {"label": "View", "action": "index_html"},
    )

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

    manage_editForm = PageTemplateFile("www/editCV.zpt", globals())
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
        skill_lines = [_normalize(line) for line in _split_lines(self.skills_text)]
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
        edu_lines = [_normalize(line) for line in _split_lines(self.education_text)]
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
