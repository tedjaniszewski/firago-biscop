import sys,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from hbdraw import F
from PIL import Image
rows=[("joining overlines U+FE24–FE26","ⲓ︤ⲏ︥ⲥ︦  ⲡ︤ⲛ︥ⲁ︦  ⲡⲉⲭ︤ⲥ︦  Ⲓ︤Ⲥ︦  ϯ︤ⲣ︥ⲏ︦"),
("overline U+0305, macron U+0304","ⲓ̅ⲥ̅  ⲛ̅ ⲙ̅ ⲣ̅ ϩ̅ ϥ̅  ⲙ̅ⲡ  ϩⲛ̅  ⲛ̄ ⲙ̄"),
("double overline U+033F","ⲁ̿ ⲃ̿ ⲓ̿ ⲣ̿ⲕ̿ⲁ̿"),
("jinkim, accents, diaeresis, dot","ⲛ̀ ⲙ̀ ⲉ̀  ⲁ́ ⲁ̂ ⲱ̂  ⲓ̈ ⲩ̈ ⲓ̈́  ⲉ̇ ⲛ̇"),
("dot below, alone and with marks","ⲁ̣ ⲉ̣ ⲛ̣ ϣ̣ ϥ̣ ϩ̣  ⲁ̣̅ ⲛ̣̀ ⲓ̣̈  ⲁ̣︤ⲃ̣︦"),
("breathings U+2CF0, 2CF1; ni stroke U+2CEF; U+1DCD","ⲏ⳰ ⲏ⳱ ⲁ⳰ ⲱ⳱  ⲡ⳯ ⲧⲉ⳯  ⲟ᷍ⲩ"),
("text","ⲁⲩⲱ ⲡⲉϫⲁϥ ⲛⲁⲩ ϫⲉ ⲁⲛⲟⲕ ⲡⲉ ⲡⲟⲩⲟⲉⲓⲛ ⲙ̅ⲡⲕⲟⲥⲙⲟⲥ· ϩⲙ̅ ⲡⲣⲁⲛ ⲙ̅ⲡⲉⲛϫⲟⲉⲓⲥ ⲓ︤ⲥ︦ ⲡⲉⲭ︤ⲥ︦")]
fonts=[(a.split("=")[0],F(a.split("=")[1])) for a in sys.argv[2:]]
lab=fonts[1][1]
RH=112; W=2700; img=Image.new('L',(W,40+len(rows)*(60+len(fonts)*RH)),255); y=20
for title,text in rows:
    lab.draw(img,20,y+34,title,28,fill=90); y+=60
    for n,f in fonts:
        lab.draw(img,20,y+70,n,24,fill=130); f.draw(img,330,y+72,text,60); y+=RH
img.save(sys.argv[1])
