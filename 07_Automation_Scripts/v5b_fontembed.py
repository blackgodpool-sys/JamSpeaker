# -*- coding: utf-8 -*-
"""Embed the deck's typeface in the .pptx so it travels with the file.

PowerPoint stores embedded fonts as EOT v2.2 with the raw TTF appended
(Flags = 0, no compression) — the same layout the mentor's own deck uses.
Without this the committee's machine would fall back to a default Thai font
and the layout would shift.
"""
import os
import shutil
import struct
import zipfile
from fontTools.ttLib import TTFont

PANOSE_FIELDS = ("bFamilyType", "bSerifStyle", "bWeight", "bProportion", "bContrast",
                 "bStrokeVariation", "bArmStyle", "bLetterForm", "bMidline", "bXHeight")
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
FONT_REL = NS_R + "/font"


def _pascal(value):
    data = value.encode("utf-16-le")
    return struct.pack("<HH", 0, len(data)) + data


def ttf_to_eot(path):
    font = TTFont(path)
    os2, head, name = font["OS/2"], font["head"], font["name"]
    data = open(path, "rb").read()

    panose = bytes(getattr(os2.panose, f) for f in PANOSE_FIELDS)
    family = name.getDebugName(1) or ""
    style = name.getDebugName(2) or "Regular"
    version = name.getDebugName(5) or ""
    full = name.getDebugName(4) or family
    italic = 1 if (head.macStyle & 0x02) else 0

    body = b""
    body += struct.pack("<I", 0x00020002)           # Version 2.2
    body += struct.pack("<I", 0)                    # Flags: raw, uncompressed
    body += panose
    body += struct.pack("<BB", 1, italic)           # Charset DEFAULT_CHARSET, Italic
    body += struct.pack("<I", os2.usWeightClass)
    body += struct.pack("<HH", os2.fsType, 0x504C)  # fsType, MagicNumber
    body += struct.pack("<IIII", os2.ulUnicodeRange1, os2.ulUnicodeRange2,
                        os2.ulUnicodeRange3, os2.ulUnicodeRange4)
    body += struct.pack("<II", os2.ulCodePageRange1, os2.ulCodePageRange2)
    body += struct.pack("<I", head.checkSumAdjustment)
    body += struct.pack("<IIII", 0, 0, 0, 0)        # Reserved1-4
    body += _pascal(family) + _pascal(style) + _pascal(version) + _pascal(full)
    body += struct.pack("<HH", 0, 0)                # RootString (empty)
    body += struct.pack("<II", 0, 0)                # RootStringCheckSum, EUDCCodePage
    body += struct.pack("<HH", 0, 0)                # Signature (empty)
    body += struct.pack("<II", 0, 0)                # EUDCFlags, EUDCFontSize

    total = 8 + len(body) + len(data)
    return struct.pack("<II", total, len(data)) + body + data


def embed(pptx_path, typeface, regular_ttf, bold_ttf=None, out_path=None):
    out_path = out_path or pptx_path
    work = pptx_path + ".unz"
    if os.path.isdir(work):
        shutil.rmtree(work)
    with zipfile.ZipFile(pptx_path) as z:
        z.extractall(work)

    os.makedirs(os.path.join(work, "ppt", "fonts"), exist_ok=True)
    faces = [("regular", regular_ttf)]
    if bold_ttf:
        faces.append(("bold", bold_ttf))

    rels_path = os.path.join(work, "ppt", "_rels", "presentation.xml.rels")
    rels = open(rels_path, encoding="utf-8").read()
    used = set(int(n) for n in __import__("re").findall(r'Id="rId(\d+)"', rels))
    next_id = max(used) + 1 if used else 1

    entries = []
    for i, (kind, ttf) in enumerate(faces, 1):
        fname = "font%d.fntdata" % i
        with open(os.path.join(work, "ppt", "fonts", fname), "wb") as fh:
            fh.write(ttf_to_eot(ttf))
        rid = "rId%d" % next_id
        next_id += 1
        rels = rels.replace(
            "</Relationships>",
            '<Relationship Id="%s" Type="%s" Target="fonts/%s"/></Relationships>'
            % (rid, FONT_REL, fname))
        entries.append('<p:%s r:id="%s"/>' % (kind, rid))
    open(rels_path, "w", encoding="utf-8").write(rels)

    panose = TTFont(regular_ttf)["OS/2"].panose
    pan_hex = bytes(getattr(panose, f) for f in PANOSE_FIELDS).hex().upper()
    block = ('<p:embeddedFontLst><p:embeddedFont>'
             '<p:font typeface="%s" charset="1" panose="%s"/>'
             '%s</p:embeddedFont></p:embeddedFontLst>'
             % (typeface, pan_hex, "".join(entries)))

    pres_path = os.path.join(work, "ppt", "presentation.xml")
    pres = open(pres_path, encoding="utf-8").read()
    assert "<p:embeddedFontLst>" not in pres, "already embedded"
    # without this flag consumers ignore ppt/fonts entirely
    if 'embedTrueTypeFonts=' not in pres:
        pres = pres.replace("<p:presentation ",
                            '<p:presentation embedTrueTypeFonts="true" ', 1)
    # the schema puts embeddedFontLst after notesSz, before defaultTextStyle
    for anchor in ("<p:defaultTextStyle>", "</p:presentation>"):
        if anchor in pres:
            pres = pres.replace(anchor, block + anchor, 1)
            break
    open(pres_path, "w", encoding="utf-8").write(pres)

    ct_path = os.path.join(work, "[Content_Types].xml")
    ct = open(ct_path, encoding="utf-8").read()
    if 'Extension="fntdata"' not in ct:
        m = __import__("re").search(r"<Types\b[^>]*>", ct)
        assert m, "no <Types> element in [Content_Types].xml"
        ct = (ct[:m.end()]
              + '<Default Extension="fntdata" ContentType="application/x-fontdata"/>'
              + ct[m.end():])
    open(ct_path, "w", encoding="utf-8").write(ct)

    if os.path.exists(out_path):
        os.remove(out_path)
    zf = zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED)
    for root, _, files in os.walk(work):
        for f in files:
            full = os.path.join(root, f)
            zf.write(full, os.path.relpath(full, work).replace("\\", "/"))
    zf.close()
    shutil.rmtree(work)
    print("embedded %s into %s (%.1f MB)" % (typeface, out_path,
                                             os.path.getsize(out_path) / 1e6))


if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__))
    embed(os.path.join(HERE, "v5b_deck.pptx"), "IBM Plex Sans Thai",
          os.path.join(HERE, "fonts", "IBMPlexSansThai-400.ttf"),
          os.path.join(HERE, "fonts", "IBMPlexSansThai-700.ttf"))
