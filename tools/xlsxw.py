"""xlsxw: 表 1 枚の .xlsx を書く最小限の道具（openpyxl なし。kicad-plus bom export・fab --jlcpcb が使う）

  write(path, rows, sheet="部品表", widths=None, bold_rows=(0,), number_formats=None)
    rows: [[値, ...], ...]。値は str / int / float / None、または {"f": "式", "v": 計算済みの値}（式のセル）
    number_formats: {列番号: "#,##0.##"} 数の書式
文字列はすべて inlineStr（共有文字列表を作らない）。1 行目を固定し、自動フィルターを付ける。
"""
import zipfile
from xml.sax.saxutils import escape


def col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref, v, style):
    st = f' s="{style}"' if style else ""
    if v is None or v == "":
        return f'<c r="{ref}"{st}/>' if style else ""
    if isinstance(v, dict):
        val = v.get("v")
        vv = f"<v>{val}</v>" if isinstance(val, (int, float)) and not isinstance(val, bool) else ""
        return f'<c r="{ref}"{st}><f>{escape(v["f"])}</f>{vv}</c>'
    if isinstance(v, bool):
        return f'<c r="{ref}" t="b"{st}><v>{int(v)}</v></c>'
    if isinstance(v, (int, float)):
        return f'<c r="{ref}"{st}><v>{v}</v></c>'
    text = escape(str(v)).replace("\n", "&#10;")
    sp = ' xml:space="preserve"' if text != text.strip() else ""
    return f'<c r="{ref}" t="inlineStr"{st}><is><t{sp}>{text}</t></is></c>'


def write(path, rows, sheet="Sheet1", widths=None, bold_rows=(0,), number_formats=None):
    number_formats = number_formats or {}
    fmts = sorted(set(number_formats.values()))
    fmt_id = {f: 164 + i for i, f in enumerate(fmts)}
    # 書式: 0 = 既定、1 = 太字、2.. = 数の書式（列ごと）
    xfs = ['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>',
           '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>']
    style_of_fmt = {}
    for f in fmts:
        style_of_fmt[f] = len(xfs)
        xfs.append(f'<xf numFmtId="{fmt_id[f]}" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>')
    numfmts = "".join(f'<numFmt numFmtId="{fmt_id[f]}" formatCode="{escape(f, {chr(34): "&quot;"})}"/>' for f in fmts)
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              + (f'<numFmts count="{len(fmts)}">{numfmts}</numFmts>' if fmts else "")
              + '<fonts count="2"><font><sz val="11"/><name val="Yu Gothic"/><family val="2"/></font>'
              '<font><b/><sz val="11"/><name val="Yu Gothic"/><family val="2"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF7"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              f'<cellXfs count="{len(xfs)}">{"".join(xfs)}</cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              '</styleSheet>')
    ncol = max((len(r) for r in rows), default=1)
    body = []
    for i, r in enumerate(rows):
        cells = []
        for j, v in enumerate(r):
            style = 1 if i in bold_rows else style_of_fmt.get(number_formats.get(j), 0)
            cells.append(_cell(f"{col_name(j)}{i + 1}", v, style))
        body.append(f'<row r="{i + 1}">{"".join(cells)}</row>')
    cols = ""
    if widths:
        cols = "<cols>" + "".join(f'<col min="{j + 1}" max="{j + 1}" width="{w}" customWidth="1"/>' for j, w in enumerate(widths)) + "</cols>"
    last = f"{col_name(ncol - 1)}{max(len(rows), 1)}"
    sheet_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                 f'<dimension ref="A1:{last}"/>'
                 '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                 f'{cols}<sheetData>{"".join(body)}</sheetData>'
                 f'<autoFilter ref="A1:{last}"/></worksheet>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          f'<sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets>'
          f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">\'{escape(sheet)}\'!$A$1:${col_name(ncol - 1)}${max(len(rows), 1)}</definedName></definedNames>'
          '</workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 '</Relationships>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
              '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
              '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
              '</Types>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/styles.xml", styles)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
