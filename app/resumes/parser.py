import re
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from pypdf import PdfReader
from pypdf.errors import PyPdfError


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 30_000
MAX_PDF_PAGES = 15

PERSONAL_FIELDS = {
    "name": ("姓名", "名字", "Name", "Full Name"),
    "email": ("电子邮箱", "邮箱", "电子邮件", "联系邮箱", "Email", "E-mail"),
    "phone": ("联系电话", "电话", "手机号", "手机号码", "手机", "联系方式", "Phone", "Mobile", "Tel"),
    "location": ("所在地", "现居地", "现居城市", "所在城市", "居住地", "Location", "City"),
    "target_role": ("求职意向", "意向岗位", "求职目标", "应聘岗位", "Career Objective", "Target Role"),
}
SECTION_FIELDS = {
    "internships": ("实习经历", "实习经验", "实习实践", "实习", "Internships", "Internship Experience", "Internship"),
    "projects": ("项目经历", "项目经验", "项目实践", "主要项目", "项目", "Projects", "Project Experience"),
    "work": ("工作经历", "工作经验", "职业经历", "任职经历", "工作", "Work Experience", "Employment", "Professional Experience", "Experience"),
    "strengths": ("个人优势", "自我评价", "自我介绍", "个人总结", "个人简介", "Strengths", "Profile", "Summary", "About Me"),
    "skills": ("专业技能", "技能特长", "技能清单", "技能证书", "技术栈", "专业能力", "个人技能", "技能", "Skills", "Technical Skills"),
    "education": ("教育经历", "教育背景", "教育经验", "学习经历", "教育", "Education", "Education Background"),
    "other": ("其他信息", "其他", "校园经历", "社会实践", "志愿经历", "荣誉奖项", "获奖经历", "证书", "Awards", "Certifications", "Activities"),
}

WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~+-]+@[\w-]+(?:\.[\w-]+)+", re.ASCII)
PHONE = re.compile(r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)")
NAME = re.compile(r"[\u3400-\u9fff·]{2,5}|[A-Z][a-zA-Z'’-]+(?: [A-Z][a-zA-Z'’-]+){1,3}")
RESUME_TITLE = re.compile(r"(?:个人|求职|中文)?简历|curriculum\s+vitae|r[eé]sum[eé]|cv", re.IGNORECASE)
PERSONAL_HEADING = re.compile(r"基本信息|个人信息|联系方式|personal\s+(?:information|details)|contact", re.IGNORECASE)
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")
HEADING_PREFIX = re.compile(r"^(?:[-#•●◆■*]+\s*|[0-9一二三四五六七八九十]+[.、．)）]\s*)")


class ResumeParseError(ValueError):
    pass


def extract_pdf(stream):
    reader = PdfReader(stream)
    if reader.is_encrypted:
        raise ResumeParseError("PDF 已加密，请上传解除密码保护的版本。")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ResumeParseError(f"PDF 最多支持 {MAX_PDF_PAGES} 页。")

    pages = []
    text_length = 0
    for page in reader.pages:
        text = page.extract_text() or ""
        text_length += len(text)
        if text_length > MAX_TEXT_CHARS:
            raise ResumeParseError("简历文字超过 30,000 字符，请精简后重试。")
        pages.append(text)
    return "\n\n".join(pages)


def extract_docx(stream):
    with ZipFile(stream) as archive:
        document = archive.getinfo("word/document.xml")
        headers = [entry for entry in archive.infolist()
                   if re.fullmatch(r"word/header\d+\.xml", entry.filename)]
        parts = [*headers, document]
        if sum(part.file_size for part in parts) > 2 * 1024 * 1024:
            raise ResumeParseError("DOCX 文档内容过大，请精简后重试。")

        lines = []
        for part in parts:
            root = ElementTree.fromstring(archive.read(part), forbid_dtd=True)
            for paragraph in root.iter(f"{WORD_NS}p"):
                lines.append("".join(word_text(paragraph)))
    return "\n".join(lines)


def word_text(element):
    for node in element:
        if node.tag == f"{WORD_NS}t":
            yield node.text or ""
        elif node.tag in (f"{WORD_NS}br", f"{WORD_NS}cr", f"{WORD_NS}tab"):
            yield "\t" if node.tag.endswith("}tab") else "\n"
        elif node.tag != f"{WORD_NS}p":
            yield from word_text(node)


def extract_txt(data):
    encodings = ("utf-16",) if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not re.search(r"[\x00-\x08\x0b\x0e-\x1f]", text):
            return text
    raise ResumeParseError("无法读取 TXT 编码，请保存为 UTF-8 后重试。")


def extract_resume(upload):
    suffix = Path(upload.filename or "").suffix.casefold()
    if suffix not in {".pdf", ".docx", ".txt"}:
        raise ResumeParseError("请选择 PDF、DOCX 或 TXT 文件。")
    stream = upload.stream
    stream.seek(0, 2)
    if stream.tell() > MAX_UPLOAD_BYTES:
        raise ResumeParseError("文件超过 5 MB，请压缩后重试。")
    stream.seek(0)

    try:
        if suffix == ".pdf":
            return extract_pdf(stream)
        if suffix == ".docx":
            return extract_docx(stream)
        return extract_txt(stream.read())
    except (PyPdfError, BadZipFile, KeyError, OSError, ParseError, DefusedXmlException,
            RuntimeError, OverflowError, EOFError, ValueError) as error:
        if isinstance(error, ResumeParseError):
            raise
        raise ResumeParseError("无法读取该文件，请检查文件格式，或粘贴简历文字。") from error


def heading_key(text):
    return re.sub(r"\s+", "", HEADING_PREFIX.sub("", text.strip())).strip("【】[]<>《》").casefold()


HEADINGS = {heading_key(label): key for key, labels in SECTION_FIELDS.items() for label in labels}
PERSONAL_KEYS = {label.casefold(): key for key, labels in PERSONAL_FIELDS.items() for label in labels}
LABEL_PATTERN = re.compile(
    r"(?<![a-z])(" + "|".join(re.escape(label) for label in PERSONAL_KEYS) + r")\s*[:：]\s*",
    re.IGNORECASE,
)


def parse_personal(lines):
    personal = {}
    remaining = []
    pending_key = None
    for line in lines:
        if RESUME_TITLE.fullmatch(line) or PERSONAL_HEADING.fullmatch(line.rstrip(":：")):
            continue
        labels = list(LABEL_PATTERN.finditer(line))
        if not line:
            remaining.append(line)
            continue
        if pending_key is not None and not labels:
            personal[pending_key] = line
            pending_key = None
            continue
        pending_key = None
        remaining.append(line[:labels[0].start()] if labels else line)
        for index, label in enumerate(labels):
            end = labels[index + 1].start() if index + 1 < len(labels) else len(line)
            value = line[label.end():end].strip(" \t|｜,，;；/·")
            key = PERSONAL_KEYS[label.group(1).casefold()]
            if value and key not in personal:
                parts = re.split(r"[|｜\t]", value, maxsplit=1)
                personal[key] = parts[0].strip()
                if len(parts) > 1:
                    remaining.append(parts[1])
            elif value:
                remaining.append(line[label.start():end].strip())
            elif key not in personal and end == len(line):
                pending_key = key

    details = []
    for line in remaining:
        for key, pattern in (("email", EMAIL), ("phone", PHONE)):
            if key not in personal and (match := pattern.search(line)):
                personal[key] = match.group()
                line = line[:match.start()] + " " + line[match.end():]
        details.append(line.strip(" \t|｜,，;；/·"))

    first = next((index for index, line in enumerate(details) if line), None)
    if first is not None and personal and "name" not in personal and NAME.fullmatch(details[first]):
        personal["name"] = details.pop(first)
    return personal, details


def parse_resume(text):
    text = text.strip()
    if not text:
        raise ResumeParseError("没有提取到可用文字。扫描版 PDF 可先转成文字，再粘贴解析。")
    if len(text) > MAX_TEXT_CHARS:
        raise ResumeParseError("简历文字超过 30,000 字符，请精简后重试。")

    preamble = []
    sections = {}
    active = preamble
    for raw_line in text.splitlines():
        line = raw_line.strip()
        title, *inline = re.split(r"[:：]", line, maxsplit=1)
        key = heading_key(title)
        section = HEADINGS.get(key)
        if section is not None:
            active = sections.setdefault(section, [])
            if active:
                active.append("")
            if section == "other" and key not in {"其他", "其他信息"}:
                active.append(title.strip())
            if inline and inline[0].strip():
                active.append(inline[0].strip())
        else:
            active.append(line)

    personal, details = parse_personal(preamble)
    sections["other"] = [*details, "", *sections.get("other", [])]
    fields = {**personal, **{key: "\n".join(lines).strip() for key, lines in sections.items()}}
    if not any(fields.values()):
        raise ResumeParseError("没有提取到可用的简历内容，请粘贴完整文字后重试。")
    return fields


def group_entries(text):
    return [entry.strip() for entry in PARAGRAPH_BREAK.split(text) if entry.strip()]
