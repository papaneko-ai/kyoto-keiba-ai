"""Recover otherwise unmapped circled runner numbers from PDF glyph outlines.

The shape inventory was read from independently rendered official PDF glyphs
(run 46545315942); neither prior race outcomes nor payout amounts assign digits.
The CFF subset name and glyph ID are not global digit identifiers.
Unrecognized outlines remain unknown; amount-only evidence survives.
"""
import hashlib,io,json,re,unicodedata
SHAPES={
    "45633a0963f8c30bbd405e450fc4775afb72fede7dbd500146f6850f5a47665c":1,
    "2f6fc77186d2748d473e3e8bf942bf3b682fe0a0e31f0ace7dda8d71d4f79898":2,
    "a295fb46de593d3c4fe81ab85b3e35a83b953b59ea7ce28010344fe41dea0046":3,
    "9ff26cea0eb886efd352406d3724b16ef24b980c1f17e9d930dc3e7433237177":4,
    "6222b1800170730cad2ded46f5c02adbc9a81c21b55b1e5beedc9bd68f37d907":5,
    "f8b8eb51b4fc695d4c8570b12f7d3c3fe84627d400a61f02b3b224d185503e54":6,
    "5c1e751169f13f910758151aee40753f6647fa470f939c5e6639a811cfef221c":8,
    "e0a1e62eefab389af8b76fe7348eaa4ea0077e156cc2de816f1fdacf66bf019c":9,
    "23fd05db0188e524abd9b700428454e4d9120eadbb0f391a84990132e85eddad":10,
    "d26a792f44829a77c2310de88721af068d1de3b3d77a4ad99ce05f5871f9de67":12,
    "6fae939befd64e6918a5a068cf46c7d8e63c13f8279869116b3b2c5e70ac7736":13,
    "c00fbe015db856c2214ea63004f513e5a680cf903482837ccbfcf745414b0cfc":14,
}
def digest(raw):return hashlib.sha256(raw).hexdigest()
def recognize(shapes):
    if len(shapes)!=2 or any(s not in SHAPES for s in shapes):return None
    a,b=(SHAPES[s] for s in shapes)
    return (a,b) if 1<=a<b<=18 else None
def outline(doc,page,font,gid):
    from fontTools.cffLib import CFFFontSet
    from fontTools.pens.recordingPen import RecordingPen
    if not font.startswith("EdiF-") or type(gid) is not int or gid<=0:return None
    matches=[x for x in page.get_fonts(full=True) if x[3].split("+")[-1]==font and x[1]=="cff" and x[2]=="Type1"]
    if len(matches)!=1:return None
    _,ext,_,buf=doc.extract_font(matches[0][0])
    if ext!="cff" or not buf:return None
    cff=CFFFontSet();cff.decompile(io.BytesIO(buf),None)
    top=cff.topDictIndex[0]
    if gid>=len(top.charset):return None
    pen=RecordingPen();top.CharStrings[top.charset[gid]].draw(pen)
    sha=digest(json.dumps(pen.value,separators=(",",":"),default=str).encode())
    return {"shape_sha256":sha,"font_sha256":digest(buf),"glyph_id":gid}
def decode_pair(doc,page,row,amount):
    import pymupdf as fitz
    if type(amount) is not int or amount<=0:return None
    box=fitz.Rect(row["bbox"]);box.y0-=4;box.y1+=4
    fragments=[]
    for span in page.get_texttrace():
        cs=[c for c in span["chars"] if fitz.Rect(c[3]).intersects(box)]
        if cs:fragments.append((span["font"],cs))
    def label(s):
        return "".join(chr(c[0]) for c in s)
    first=[cs for _,cs in fragments if label(cs)=="馬連"]
    last=[cs for _,cs in fragments if label(cs)=="馬単"]
    if len(first)!=1 or len(last)!=1:return None
    lo=max(c[2][0] for c in first[0]);hi=min(c[2][0] for c in last[0])
    if not lo<hi:return None
    items=sorted([(c[2][0],font,c) for font,cs in fragments for c in cs if lo<c[2][0]<hi],key=lambda v:v[0])
    unknown=[v for v in items if v[2][0]==65533]
    visible=[v for v in items if v[2][0]!=65533]
    if len(unknown)!=2 or not visible or unknown[-1][0]>=visible[0][0]:return None
    number=unicodedata.normalize("NFKC","".join(chr(c[0]) for _,_,c in visible))
    if not re.fullmatch(r"[0-9][0-9,]*円",number) or int(number[:-1].replace(",",""))!=amount:return None
    evidence=[]
    for _,font,c in unknown:
        p=outline(doc,page,font,c[1])
        if p is None:return None
        evidence.append(p)
    pair=recognize([p["shape_sha256"] for p in evidence])
    if pair is None:return None
    return {"payout_per_100":{f"{pair[0]}-{pair[1]}":amount},"glyphs":evidence}
