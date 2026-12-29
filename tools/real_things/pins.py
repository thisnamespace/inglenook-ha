from lib import *
import sys
COL={'red':(.55,.012,.012),'blue':(.012,.10,.42),'yellow':(.80,.40,.01),'green':(.015,.24,.06),'white':(.75,.74,.70)}
for name,c in COL.items():
    sc=scene(420,420,80,.72); catcher()
    p=mat('p',c,.18,0,Coat_Weight=.6,Coat_Roughness=.05,Subsurface_Weight=.12,Subsurface_Radius=(.03,.03,.03)); steel=mat('s',(.8,.8,.82),.16,1)
    # a proper pushpin, leaning a little towards you
    t=(.52,-.30,0)
    from mathutils import Euler
    e=Euler((.50,-.34,0))
    body=[(0,.250),(.058,.250),(.068,.246),(.074,.238),(.074,.228),(.066,.219),(.046,.212),(.036,.196),(.034,.165),(.037,.130),(.046,.106),(.066,.094),(.080,.086),(.084,.076),(.082,.066),(.070,.060),(0,.060)]
    o=lathe(body,p,96,rot=e); q=lathe([(0,.075),(.0065,.075),(.0065,-.05),(0,-.06)],steel,32,rot=e)
    b=o.modifiers.new('sub','SUBSURF'); b.levels=1; b.render_levels=2
    off=Vector((0,0,.14)); off.rotate(e)
    for x in (o,q): x.location=(-off.x*1.0,-off.y*1.0,0)
    save(sc,f'renders/pin-{name}.png')
