import sys,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from hbdraw import F
from PIL import Image, ImageDraw, ImageFont
out, fira = sys.argv[1], sys.argv[2]
H=os.path.expanduser
cols=[("FiraGO Biscop",F(fira)),("Noto Sans Coptic",F("/System/Library/Fonts/Supplemental/NotoSansCoptic-Regular.ttf")),
      ("Antinoou",F(H("~/Library/Fonts/Antinoou.ttf"))),("Cardo",F(H("~/Library/Fonts/Cardo104s.ttf")))]
names="alfa vida gamma dalda eie sou zata hate thethe iauda kapa laula mi ni ksi o pi ro sima tau ua fi khi psi oou".split()
rows=[(0x2C80+2*i,n) for i,n in enumerate(names)]+[(0x3E2+2*i,n) for i,n in enumerate("shei fei khei hori gangia shima dei".split())]
lab=F(fira)
half=(len(rows)+1)//2; RH=118; CW=290; LW=250; top=110; TW=LW+4*CW+40
img=Image.new('L',(2*TW+20,top+half*RH+70),255); d=ImageDraw.Draw(img)
for t in range(2):
    ox=10+t*TW
    for j,(n,_) in enumerate(cols): lab.draw(img,ox+LW+j*CW,60,n,30)
    d.line((ox,top-25,ox+TW-50,top-25),fill=0,width=2)
    for r,(cp,name) in enumerate(rows[t*half:(t+1)*half]):
        y=top+r*RH+62
        lab.draw(img,ox,y-14,name,30); lab.draw(img,ox,y+20,"U+%04X"%cp,20,fill=110)
        for j,(n,f) in enumerate(cols):
            s=chr(cp)+chr(cp+1)
            if f.has(s[0]): f.draw(img,ox+LW+j*CW,y,s[0]+" "+s[1],72)
            else: lab.draw(img,ox+LW+j*CW+40,y,"–",40,fill=170)
        d.line((ox,top+(r+1)*RH-8,ox+TW-50,top+(r+1)*RH-8),fill=215,width=1)
lab.draw(img,10,img.size[1]-22,"Cardo 1.045 has no Coptic alphabet (U+2C80–2CB1): only the seven letters from Demotic. Each cell: capital, small.",26,fill=90)
img.save(out)
