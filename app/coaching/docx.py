"""简历 Word 导出。"""
import io
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from ..resumes.parser import PERSONAL_FIELDS, SECTION_FIELDS


def word_file(profile):
    lines = []
    def add(text,size,bold=False):
        for line in text.splitlines():
            safe = escape(re.sub(r"[\x00-\x08\x0b-\x1f]", "",line))
            lines.append(f'<w:p><w:pPr><w:spacing w:after="100"/></w:pPr><w:r><w:rPr>'
                         f'<w:rFonts w:eastAsia="微软雅黑"/><w:sz w:val="{size}"/>'
                         + ('<w:b/><w:color w:val="163D77"/>' if bold else '')
                         + f'</w:rPr><w:t xml:space="preserve">{safe}</w:t></w:r></w:p>')
    person = profile["personal"]
    add(person.get("name","个人简历"),36,True)
    add("    ".join(person[k] for k in PERSONAL_FIELDS if k!="name" and k in person),21)
    for key,labels in SECTION_FIELDS.items():
        if key in profile["sections"]:
            add(labels[0],26,True)
            for entry in profile["sections"][key]:
                add(entry,21)
    buf = io.BytesIO()
    with ZipFile(buf,"w",ZIP_DEFLATED) as doc:
        doc.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        doc.writestr("_rels/.rels",'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        doc.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                     + "".join(lines) + '</w:body></w:document>')
    buf.seek(0)
    return buf
