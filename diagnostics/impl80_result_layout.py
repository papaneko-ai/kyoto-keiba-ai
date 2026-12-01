"""Inspect the structure of authenticated stored official results, no JRA HTTP."""
import io,json,os,socket,tempfile,zipfile
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import DAY,RUN,ARTIFACT,ARCHIVE,PDF,digest,denied
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel,compact
from diagnostics.impl79_winning_payout_recovery import PROD_RUN,PROD_ARTIFACT,PROD_DIGEST
def main():
    import pymupdf as fitz
    socket.socket.connect=denied;socket.create_connection=denied
    baseline=member(archive(PROD_ARTIFACT,PROD_RUN,PROD_DIGEST),"review.json")
    raw=archive(ARTIFACT,RUN,ARCHIVE)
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
            if n!=11:continue
            pg=doc[page-1];lo=0 if side=="LEFT" else pg.rect.width/2
            top=anchor["heading_bbox"][1];bottom=anchor["turnover_bbox"][1]
            sample=[]
            for row in rows:
                if not top<=row["bbox"][1]<bottom:continue
                y0,y1=row["bbox"][1],row["bbox"][3]
                words=[[round(a-lo,2),round(b,2),round(c-lo,2),round(d,2),compact(word)]
                       for a,b,c,d,word,*_ in pg.get_text("words",sort=False)
                       if lo<=a<lo+110 and y0-2.6<=(b+d)/2<=y1+2.6]
                sample.append({"text":row["text"][:75],"bbox":row["bbox"],"left_words":sorted(words)})
            cov=next(r for r in baseline["coverage"]["races"] if r["race"]==n)
            cols=[]
            for span in pg.get_texttrace():
                cc=[c for c in span["chars"] if lo<=c[2][0]<lo+(anchor["heading_bbox"][0]-lo+2.1) and top<c[2][1]<bottom]
                if cc:cols.append({"font":span["font"],"chars":[[c[0],c[1],round(c[2][0]-lo,2),round(c[2][1],2)] for c in cc]})
            print("RANK_TRACE "+json.dumps({"race":n,"registered":cov["registered_horses"],"trace":cols,
                "card":[x for x in cov["bound_evidence"] if x["family"]=="racecard"],"weight_cancel":cov.get("weight_not_applicable")},ensure_ascii=False))
            print("RESULT_STRUCTURE "+json.dumps({"race":n,"page":page,"side":side,"rows":sample,"special_rows":[v for v in rows if any(k in v["text"] for k in ("同着","失格","競走中止","降着","訂正","確定"))],
                "coverage_keys":list(cov),"coverage_roster":{k:v for k,v in cov.items() if "roster" in k or "cancel" in k or "horse_numbers" in k},
                "result_chain":baseline["postrace_isolated_replay"]["item_chains"]["races"][str(n)]["official_result"]},ensure_ascii=False))
if __name__=="__main__":main()
