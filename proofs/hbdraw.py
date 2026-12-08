import uharfbuzz as hb, freetype, numpy as np
from PIL import Image
class F:
    def __init__(s,path):
        s.path=path; s.face=hb.Face(open(path,'rb').read()); s.font=hb.Font(s.face); s.upm=s.face.upem
        s.ft=freetype.Face(path); s.cm=set(s.face.unicodes) if hasattr(s.face,'unicodes') else None
    def has(s,ch): 
        return s.ft.get_char_index(ord(ch))!=0
    def draw(s,img,x,y,text,size,fill=0,features=None):
        """img: PIL L image; (x,y) = baseline origin; returns advance in px"""
        b=hb.Buffer(); b.add_str(text); b.guess_segment_properties(); hb.shape(s.font,b,features or {})
        s.ft.set_char_size(int(size*64)); k=size/s.upm; pen=0
        arr=np.asarray(img).copy()
        for i,p in zip(b.glyph_infos,b.glyph_positions):
            s.ft.load_glyph(i.codepoint, freetype.FT_LOAD_RENDER|freetype.FT_LOAD_NO_HINTING)
            bm=s.ft.glyph.bitmap
            if bm.width and bm.rows:
                a=np.array(bm.buffer,dtype=np.uint8).reshape(bm.rows,bm.pitch)[:,:bm.width]
                gx=int(round(x+(pen+p.x_offset)*k))+s.ft.glyph.bitmap_left; gy=int(round(y-p.y_offset*k))-s.ft.glyph.bitmap_top
                x0,y0=max(gx,0),max(gy,0); x1,y1=min(gx+bm.width,arr.shape[1]),min(gy+bm.rows,arr.shape[0])
                if x1>x0 and y1>y0:
                    sub=a[y0-gy:y1-gy,x0-gx:x1-gx].astype(np.float32)/255
                    reg=arr[y0:y1,x0:x1].astype(np.float32)
                    arr[y0:y1,x0:x1]=(reg*(1-sub)+fill*sub).astype(np.uint8)
            pen+=p.x_advance
        img.paste(Image.fromarray(arr))
        return pen*k
