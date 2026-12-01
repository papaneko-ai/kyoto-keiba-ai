"""Inspect only the authentic saved report, never request JRA."""
import io,json,os,socket,tempfile,zipfile
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import DAY,RUN,ARTIFACT,ARCHIVE,PDF,PRIOR_RUN,PRIOR_ARTIFACT,PRIOR_DIGEST,digest,denied
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel
def main():
    import pymupdf as fitz
    socket.socket.connect=denied;socket.create_connection=denied
    raw=archive(ARTIFACT,RUN,ARCHIVE)
    baseline=member(archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_DIGEST),"review.json")
    with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in ("manifest.json","originals.aesgcm"):
            names=[x for x in z.namelist() if Path(x).name==n];assert len(names)==1
            (Path(d)/n).write_bytes(z.read(names[0]))
        originals,meta=reopen(Path(d),os.environ["ARCHIVE_KEY"],RUN,DAY)
    pdf=originals["report.pdf"];assert digest(pdf)==PDF
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        for page,side,rows in panels(pdf_xml(pdf)):
            p=inspect_panel(rows,DAY,meta["meeting"],meta["meeting_day"])
            if p is None:continue
            n,anchor=p
            candidates=[r for r in rows if r["text"].startswith("馬連") and "馬単" in r["text"] and "馬連:" not in r["text"]]
            if len(candidates)!=1:continue
            row=candidates[0];box=fitz.Rect(row["bbox"]);box.y0-=4;box.y1+=4
            pg=doc[page-1]
            spans=[]
            for s in pg.get_texttrace():
                chars=[(c[0],c[1],list(c[2]),list(c[3])) for c in s["chars"] if fitz.Rect(c[3]).intersects(box)]
                if chars:spans.append({"font":s["font"],"type":s["type"],"chars":chars})
            drawings=[{"rect":list(d["rect"]),"type":d["type"],"items":len(d["items"])} for d in pg.get_drawings() if d["rect"].intersects(box) and d["rect"].width<50 and d["rect"].height<30]
            obs=baseline["postrace_isolated_replay"]["item_chains"]["races"][str(n)]["quinella_payout"]["observations"]
            data={"race":n,"page":page,"side":side,"row":row,"spans":spans,"drawings":drawings[:30],"observations":[o.get("value") for o in obs],"fonts":pg.get_fonts(full=True)}
            from fontTools.cffLib import CFFFontSet
            from fontTools.pens.recordingPen import RecordingPen
            cff_data=[]
            for span in spans:
                if not span["font"].startswith("EdiF-"):continue
                matches=[x for x in pg.get_fonts(full=True) if x[3].split("+")[-1]==span["font"]]
                if len(matches)!=1:continue
                xref=matches[0][0]
                name,ext,kind,buf=doc.extract_font(xref)
                if ext!="cff":continue
                cff=CFFFontSet()
                cff.decompile(io.BytesIO(buf),None)
                top=cff.topDictIndex[0]
                for code,gid,origin,bbox in span["chars"]:
                    if code!=65533 or origin[0]>row["bbox"][0]+65:continue
                    glyph=top.charset[gid]
                    pen=RecordingPen()
                    top.CharStrings[glyph].draw(pen)
                    signature=digest(json.dumps(pen.value,separators=(",",":"),default=str).encode())
                    clip=fitz.Rect(bbox)
                    pix=pg.get_pixmap(matrix=fitz.Matrix(4,4),clip=clip,colorspace=fitz.csGRAY,alpha=False)
                    pixels=pix.samples
                    ascii_rows=["".join("#" if pixels[y*pix.stride+x]<160 else "." for x in range(pix.width)) for y in range(pix.height)]
                    cff_data.append({"font":span["font"],"font_sha":digest(buf),"gid":gid,"name":glyph,"shape_sha":signature,
                                     "bitmap":ascii_rows,"size":[pix.width,pix.height]})
            print("CFF_SHAPE "+json.dumps({"race":n,"glyphs":cff_data},ensure_ascii=False))
            if n in (1,9,12):print("PAYOUT_GLYPH_INSPECT "+json.dumps(data,ensure_ascii=False,default=str))
if __name__=="__main__":main()
