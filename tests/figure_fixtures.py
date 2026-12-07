"""Synthetic PowerPoint decks with native charts, for the Figures tests and the locked evaluation. Content is invented.

A chart is described by a plain spec (its kind, categories, series and values, how its data is stored, and any
deliberate problem); make_deck writes the XML from it by hand. The spec is the ground truth: nothing here reads a
chart back, and nothing uses summarease.figures, so expectations stay independent of the parser.

Spec keys: kind ("column", "bar", "line"), cats [str], series [(name, [value or None])], title, axis (value-axis
title), data ("cache+workbook" default, "literal", "cache", "workbook", "external"), fmt (number format), and
problem keys: group (raw chart-group tag, e.g. "pieChart"), grouping, combo, secondary, log, date_axis, disp_units,
pivot, filtered, unknown_ext, multi_level, conflict {cell: value}, hidden_row, formula, raw_pts {series: pts xml},
cat_mismatch, chart_xml (raw), no_chart_part, dtd, deep, big, big_book, broken_book_rel, chartex.
Frame keys: x, y, cx, cy, rot, flip, in_group (inside a group shape), reuse (index of an earlier chart on the deck).
"""
import io
import zipfile

_NS = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
       'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')
_RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
SLIDE = (12192000, 6858000)
HIDDEN = ' hidden="1"'


def _rels(*rels):
    body = "".join(f'<Relationship Id="{i}" Type="{_RT}{t}" Target="{target}"'
                   + (' TargetMode="External"' if ext else "") + "/>" for i, t, target, ext in rels)
    return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _pts(values):
    return "".join(f'<c:pt idx="{i}"><c:v>{_esc(v)}</c:v></c:pt>' for i, v in enumerate(values) if v is not None)


def _rich(text):
    return f'<c:tx><c:rich><a:bodyPr/><a:p><a:r><a:t>{_esc(text)}</a:t></a:r></a:p></c:rich></c:tx>'


def _series(spec, j, name, values):
    data, n = spec.get("data", "cache+workbook"), len(values)
    c, fmt = col(j + 2), spec.get("fmt", "General")
    cats = spec["cats"] if not spec.get("cat_mismatch") or j == 0 else [x + " (b)" for x in spec["cats"]]
    pts = spec.get("raw_pts", {}).get(j, _pts(values))
    if data == "literal":
        tx = f"<c:tx><c:v>{_esc(name)}</c:v></c:tx>"
        cat = f'<c:cat><c:strLit><c:ptCount val="{len(cats)}"/>{_pts(cats)}</c:strLit></c:cat>'
        val = f'<c:val><c:numLit><c:formatCode>{_esc(fmt)}</c:formatCode><c:ptCount val="{n}"/>{pts}</c:numLit></c:val>'
    else:
        cache = data != "workbook"
        sc = lambda vals: f'<c:strCache><c:ptCount val="{len(vals)}"/>{_pts(vals)}</c:strCache>' if cache else ""
        tx = f"<c:tx><c:strRef><c:f>Sheet1!${c}$1</c:f>{sc([name])}</c:strRef></c:tx>"
        if spec.get("multi_level"):
            cat = f'<c:cat><c:multiLvlStrRef><c:f>Sheet1!$A$2:$A${n + 1}</c:f></c:multiLvlStrRef></c:cat>'
        else:
            cat = f'<c:cat><c:strRef><c:f>Sheet1!$A$2:$A${len(cats) + 1}</c:f>{sc(cats)}</c:strRef></c:cat>'
        num = (f'<c:numCache><c:formatCode>{_esc(fmt)}</c:formatCode><c:ptCount val="{n}"/>{pts}</c:numCache>'
               if cache else "")
        val = f'<c:val><c:numRef><c:f>Sheet1!${c}$2:${c}${n + 1}</c:f>{num}</c:numRef></c:val>'
    ext = ""
    if spec.get("unknown_ext"):
        ext = '<c:extLst><c:ext uri="{11111111-2222-3333-4444-555555555555}"/></c:extLst>'
    elif spec.get("harmless_ext"):
        ext = ('<c:extLst><c:ext uri="{C3380CC4-5D6E-409C-BE32-E72D297353CC}" '
               'xmlns:c16="http://schemas.microsoft.com/office/drawing/2014/chart"><c16:uniqueId val="{0001}"/>'
               '</c:ext></c:extLst>')
    return f'<c:ser><c:idx val="{j}"/><c:order val="{j}"/>{tx}{cat}{val}{ext}</c:ser>'


def chart_xml(spec):
    if "chart_xml" in spec:
        return spec["chart_xml"]
    kind = spec.get("kind", "column")
    group = spec.get("group") or ("lineChart" if kind == "line" else "barChart")
    head = ""
    if group == "barChart":
        head = (f'<c:barDir val="{"bar" if kind == "bar" else "col"}"/>'
                f'<c:grouping val="{spec.get("grouping", "clustered")}"/>')
    elif group == "lineChart":
        head = f'<c:grouping val="{spec.get("grouping", "standard")}"/>'
    series = "".join(_series(spec, j, name, vals) for j, (name, vals) in enumerate(spec["series"]))
    if spec.get("filtered"):
        series += ('<c:extLst><c:ext uri="{02D57815-91ED-43cb-92C2-25804820EDAC}" '
                   'xmlns:c15="http://schemas.microsoft.com/office/drawing/2012/chart"><c15:filteredBarSeries>'
                   '<c15:ser><c:idx val="9"/><c:order val="9"/></c15:ser></c15:filteredBarSeries></c:ext></c:extLst>')
    groups = f'<c:{group}>{head}<c:varyColors val="0"/>{series}<c:axId val="111"/><c:axId val="222"/></c:{group}>'
    if spec.get("combo"):
        groups += ('<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
                   + _series(spec, 0, spec["series"][0][0], spec["series"][0][1])
                   + '<c:axId val="111"/><c:axId val="222"/></c:lineChart>')
    log = '<c:logBase val="10"/>' if spec.get("log") else ""
    cat_tag = "c:dateAx" if spec.get("date_axis") else "c:catAx"
    axis_title = f'<c:title>{_rich(spec["axis"])}</c:title>' if spec.get("axis") else ""
    disp = '<c:dispUnits><c:builtInUnit val="thousands"/></c:dispUnits>' if spec.get("disp_units") else ""
    axes = (f'<{cat_tag}><c:axId val="111"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
            f'<c:axPos val="b"/><c:crossAx val="222"/></{cat_tag}>'
            f'<c:valAx><c:axId val="222"/><c:scaling>{log}<c:orientation val="minMax"/></c:scaling>'
            f'<c:delete val="0"/><c:axPos val="l"/>{axis_title}<c:crossAx val="111"/>{disp}</c:valAx>')
    if spec.get("secondary"):
        axes += ('<c:valAx><c:axId val="333"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
                 '<c:axPos val="r"/><c:crossAx val="111"/></c:valAx>')
    title = f"<c:title>{_rich(spec['title'])}</c:title>" if spec.get("title") else ""
    pivot = '<c:pivotSource><c:name>[x]Pivot</c:name><c:fmtId val="0"/></c:pivotSource>' if spec.get("pivot") else ""
    external = "" if spec.get("data") in ("literal", "cache") else '<c:externalData r:id="rId1"/>'
    body = (f'<c:chartSpace {_NS}>{pivot}<c:chart>{title}<c:autoTitleDeleted val="{0 if title else 1}"/>'
            f'<c:plotArea><c:layout/>{groups}{axes}</c:plotArea></c:chart>{external}</c:chartSpace>')
    if spec.get("deep"):
        body = body.replace("<c:layout/>", "<c:layout>" + "<c:x>" * 200 + "</c:x>" * 200 + "</c:layout>")
    if spec.get("dtd"):
        body = '<!DOCTYPE x [<!ENTITY e "boom">]>' + body
    if spec.get("big"):
        body = body.replace("<c:layout/>", "<c:layout/><!--" + "x" * (9 * 2**20) + "-->")
    return body


def workbook(spec):
    """An embedded .xlsx with the chart's data at A1: names in row 1, categories in column A, shared strings."""
    names = [n for n, _ in spec["series"]]
    strings = list(dict.fromkeys(names + list(spec["cats"])))
    sidx = {s: i for i, s in enumerate(strings)}
    cells = {f"{col(j + 2)}1": ("s", sidx[n]) for j, n in enumerate(names)}
    for i, c in enumerate(spec["cats"]):
        cells[f"A{i + 2}"] = ("s", sidx[c])
    for j, (_, vals) in enumerate(spec["series"]):
        for i, v in enumerate(vals):
            if v is not None:
                cells[f"{col(j + 2)}{i + 2}"] = ("n", v)
    for ref, v in spec.get("conflict", {}).items():
        cells[ref] = ("n", v)
    rows = {}
    for ref, cell in cells.items():
        r = int("".join(ch for ch in ref if ch.isdigit()))
        rows.setdefault(r, []).append((ref, cell))
    hidden = spec.get("hidden_row")
    sheet = "".join(
        f'<row r="{r}"{HIDDEN if r == hidden else ""}>' + "".join(
            f'<c r="{ref}" t="s"><v>{v}</v></c>' if t == "s" else
            f'<c r="{ref}">{"<f>1+1</f>" if spec.get("formula") and ref.endswith("2") else ""}<v>{v}</v></c>'
            for ref, (t, v) in sorted(cs, key=lambda x: (len(x[0]), x[0]))) + "</row>"
        for r, cs in sorted(rows.items()))
    x = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "xl/workbook.xml": f'<workbook {x} '
                           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                           '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _rels(("rId1", "worksheet", "worksheets/sheet1.xml", False)),
        "xl/worksheets/sheet1.xml": f'<worksheet {x}><sheetData>{sheet}</sheetData></worksheet>',
        "xl/sharedStrings.xml": f'<sst {x}>' + "".join(f"<si><t>{_esc(s)}</t></si>" for s in strings) + "</sst>",
    }
    if spec.get("big_book"):        # a sheet larger than one part may be, inside the nested archive
        parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(
            "<sheetData>", "<!--" + "x" * (9 * 2**20) + "--><sheetData>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


def _frame(shape_id, rid, f, chartex=False):
    rot = f' rot="{f["rot"]}"' if f.get("rot") else ""
    flip = ' flipH="1"' if f.get("flip") else ""
    uri = ("http://schemas.microsoft.com/office/drawing/2014/chartex" if chartex
           else "http://schemas.openxmlformats.org/drawingml/2006/chart")
    return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="Chart {shape_id}"/>'
            f'<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm{rot}{flip}><a:off x="{f.get("x", 914400)}" '
            f'y="{f.get("y", 914400)}"/><a:ext cx="{f.get("cx", 6096000)}" cy="{f.get("cy", 4064000)}"/></p:xfrm>'
            f'<a:graphic><a:graphicData uri="{uri}"><c:chart r:id="{rid}"/></a:graphicData></a:graphic>'
            '</p:graphicFrame>')


def _group(inner):
    return ('<p:grpSp><p:nvGrpSpPr><p:cNvPr id="90" name="Group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr>'
            '<a:xfrm><a:off x="1000000" y="500000"/><a:ext cx="4000000" cy="3000000"/><a:chOff x="0" y="0"/>'
            '<a:chExt cx="8000000" cy="6000000"/></a:xfrm></p:grpSpPr>' + inner + '</p:grpSp>')


def text_shape(text, shape_id=2):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Text {shape_id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr/><p:txBody><a:bodyPr/><a:p><a:r><a:t>{_esc(text)}</a:t></a:r></a:p></p:txBody></p:sp>')


def make_deck(path, slides):
    """slides: [[item]] where an item is a chart spec (dict) or raw shape XML (str). Returns [(slide, shape id,
    spec)] for every chart, in order: the anchors a correct reader must report."""
    parts, anchors, charts = {}, [], []
    for s, items in enumerate(slides, 1):
        shapes, srels = [], [("rIdL", "slideLayout", "../slideLayouts/slideLayout1.xml", False)]
        for k, item in enumerate(items):
            if isinstance(item, str):
                shapes.append(item)
                continue
            shape_id = 10 + k
            rid = f"rIdC{k}"
            if "reuse" in item:
                n = item["reuse"]
                spec = charts[n - 1]
            else:
                charts.append(item)
                n, spec = len(charts), item
                if not item.get("no_chart_part"):
                    parts[f"ppt/charts/chart{n}.xml"] = chart_xml(item)
                if item.get("data", "cache+workbook") not in ("literal", "cache") and "chart_xml" not in item:
                    if item.get("data") == "external":
                        crels = [("rId1", "oleObject", "file:///C:/elsewhere/book.xlsx", True)]
                    elif item.get("broken_book_rel"):
                        crels = []
                    else:
                        crels = [("rId1", "package", f"../embeddings/Microsoft_Excel_Worksheet{n}.xlsx", False)]
                        parts[f"ppt/embeddings/Microsoft_Excel_Worksheet{n}.xlsx"] = workbook(item)
                    parts[f"ppt/charts/_rels/chart{n}.xml.rels"] = _rels(*crels)
            srels.append((rid, "chart", f"../charts/chart{n}.xml", False))
            frame = _frame(shape_id, rid, item, chartex=spec.get("chartex", False))
            shapes.append(_group(frame) if item.get("in_group") else frame)
            anchors.append((s, str(shape_id), spec))
        parts[f"ppt/slides/slide{s}.xml"] = (f'<p:sld {_NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
                                             f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{"".join(shapes)}'
                                             '</p:spTree></p:cSld></p:sld>')
        parts[f"ppt/slides/_rels/slide{s}.xml.rels"] = _rels(*srels)
    ids = "".join(f'<p:sldId id="{255 + s}" r:id="rId{s}"/>' for s in range(1, len(slides) + 1))
    parts.update({
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "ppt/presentation.xml": f'<p:presentation {_NS}><p:sldIdLst>{ids}</p:sldIdLst>'
                                f'<p:sldSz cx="{SLIDE[0]}" cy="{SLIDE[1]}"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": _rels(*((f"rId{s}", "slide", f"slides/slide{s}.xml", False)
                                                   for s in range(1, len(slides) + 1))),
        "ppt/slideLayouts/slideLayout1.xml": f'<p:sldLayout {_NS}><p:cSld><p:spTree/></p:cSld></p:sldLayout>',
    })
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return anchors
