from lib import *
import sys
R='renders/'
def grain(m,scale,strength,dist,detail=6,stretch=(1,1,1)):
    n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']; c=n.new('ShaderNodeTexCoord'); mp=n.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value=stretch; l.new(c.outputs['Object'],mp.inputs[0])
    t=n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value=scale; t.inputs['Detail'].default_value=detail; t.inputs['Roughness'].default_value=.62; l.new(mp.outputs[0],t.inputs['Vector']); u=n.new('ShaderNodeBump'); u.inputs['Strength'].default_value=strength; u.inputs['Distance'].default_value=dist; l.new(t.outputs[0],u.inputs['Height']); l.new(u.outputs[0],b.inputs['Normal']); return t
def recolour(m,t,stops):
    n=m.node_tree.nodes; l=m.node_tree.links; r=n.new('ShaderNodeValToRGB'); e=r.color_ramp.elements
    while len(e)<len(stops): e.new(.5)
    for x,(p,c) in zip(e,stops): x.position=p; x.color=(*c,1)
    l.new(t.outputs[0],r.inputs[0]); l.new(r.outputs[0],n['Principled BSDF'].inputs['Base Color'])
def box(w,h,d,loc,m,bevel=.01,seg=6):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc); o=bpy.context.object; o.scale=(w,h,d); bpy.ops.object.transform_apply(scale=True); o.data.materials.append(m); b=o.modifiers.new('v','BEVEL'); b.width=bevel; b.segments=seg; smooth(o); return o
def words(text,size,loc,m,font,align='CENTER',rot=0):
    d=bpy.data.curves.new('t','FONT'); d.body=text; d.size=size; d.align_x=align; d.align_y='CENTER'; d.font=bpy.data.fonts.load(f'{font}.ttf'); d.materials.append(m); o=bpy.data.objects.new('t',d); o.location=loc; o.rotation_euler=(0,0,rot); bpy.context.collection.objects.link(o); return o
def clock():
    sc=scene(900,900,96,1.24); catcher()
    metal=mat('m',(.62,.62,.64),.22,1); white=mat('w',(.82,.81,.78),.55); ink=mat('i',(.012,.012,.014),.5)
    lathe([(.455,.03),(.455,.085),(.462,.100),(.478,.108),(.496,.100),(.5,.085),(.5,0)],metal,160); lathe([(0,.035),(.458,.035)],white,120)
    for k in range(60):
        a=math.radians(6*k); big=k%5==0; ln=.030 if big else .016; r=.432-ln/2
        o=box(.0085 if big else .0032,ln,.001,(math.sin(a)*r,math.cos(a)*r,.0362),ink,.0001,1); o.rotation_euler=(0,0,-a)
    for h in range(1,13):
        a=math.radians(30*h); words(str(h),.115,(math.sin(a)*.338,math.cos(a)*.338-.002,.0365),ink,'libre-franklin-600')
    # the window's reflection in the glass
    g=bpy.data.materials.new('g'); g.use_nodes=True; n=g.node_tree.nodes; l=g.node_tree.links; n.clear(); out=n.new('ShaderNodeOutputMaterial'); mx=n.new('ShaderNodeMixShader'); tr=n.new('ShaderNodeBsdfTransparent'); gl=n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value=.03; mx.inputs[0].default_value=.07; l.new(tr.outputs[0],mx.inputs[1]); l.new(gl.outputs[0],mx.inputs[2]); l.new(mx.outputs[0],out.inputs[0])
    lathe([(0,.112),(.12,.1105),(.24,.106),(.36,.098),(.457,.086)],g,120)
    save(sc,R+'clock.png')
def leather(color):
    m=mat('leather',color,.46,0,Coat_Weight=.22,Coat_Roughness=.35); n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']; c=n.new('ShaderNodeTexCoord')
    v=n.new('ShaderNodeTexVoronoi'); v.feature='DISTANCE_TO_EDGE'; v.inputs['Scale'].default_value=75; w=n.new('ShaderNodeTexNoise'); w.inputs['Scale'].default_value=9; w.inputs['Detail'].default_value=8
    l.new(c.outputs['Object'],v.inputs['Vector']); l.new(c.outputs['Object'],w.inputs['Vector'])
    s=n.new('ShaderNodeMath'); s.operation='MULTIPLY_ADD'; l.new(v.outputs[0],s.inputs[0]); s.inputs[1].default_value=1.6; l.new(w.outputs[0],s.inputs[2])
    u=n.new('ShaderNodeBump'); u.inputs['Strength'].default_value=.38; u.inputs['Distance'].default_value=.003; l.new(s.outputs[0],u.inputs['Height']); l.new(u.outputs[0],b.inputs['Normal']); return m
def menu():
    """A restaurant's menu: cream card in a leather cover, held by its corners. One page, and opened out."""
    for name,pages,W,H in (('menu',1,1.0,1.5),('menu-open',2,1.16,1.12)):
        full=W*pages; sc=scene(round(560*(full+.24)),round(560*(H+.24)),72,H+.24); sc.camera.data.ortho_scale=max(full+.24,H+.24); catcher()
        hide=leather((.050,.012,.014)); gold=mat('gold',(.83,.56,.22),.24,1); thread=mat('t',(.42,.27,.13),.7); cream=paper((.80,.755,.64),'cream',1.6)
        for k in range(pages):
            x=(k-(pages-1)/2)*W; edge=.012 if pages==2 else 0
            box(W-edge,H,.030,(x,0,.015),hide,.014,6)
            pw,ph=W-.135,H-.135
            for sx in (-1,1): # stitching
                for q in range(int((H-.06)/.026)): box(.0035,.015,.003,(x+sx*(W/2-.026),-H/2+.04+q*.026,.0305),thread,.001,1)
            for sy in (-1,1):
                for q in range(int((W-.06)/.026)): box(.015,.0035,.003,(x-W/2+.04+q*.026,sy*(H/2-.026),.0305),thread,.001,1)
            s=sheet(pw,ph,cream,lambda u,v:.0315+.010*math.sin(math.pi*u)*math.sin(math.pi*v),thick=.003); s.location=(x,0,0)
            for inset,wide in ((.040,.0055),(.056,.0020)): # gold lines, printed
                a,b2=pw/2-inset,ph/2-inset
                for sx in (-1,1):
                    o=sheet(wide,2*b2,gold,lambda u,v,sx=sx,a=a:.0338+.010*math.sin(math.pi*((sx*a)/pw+.5))*math.sin(math.pi*(((v-.5)*2*b2)/ph+.5)),nx=1,ny=60,thick=.0004); o.location=(x+sx*a,0,0)
                    o=sheet(2*a,wide,gold,lambda u,v,sx=sx,b2=b2:.0338+.010*math.sin(math.pi*(((u-.5)*2*a)/pw+.5))*math.sin(math.pi*((sx*b2)/ph+.5)),nx=60,ny=1,thick=.0004); o.location=(x,sx*b2,0)
            for sx in (-1,1): # leather corners the card tucks into
                for sy in (-1,1):
                    bm=bmesh.new(); c=Vector((x+sx*(pw/2+.012),sy*(ph/2+.012),0)); d=.115
                    p=[c,c-Vector((sx*d,0,0)),c-Vector((0,sy*d,0))]
                    lo=[bm.verts.new((q.x,q.y,.030)) for q in p]; hi=[bm.verts.new((q.x,q.y,.0405)) for q in p]
                    bm.faces.new(hi); bm.faces.new(lo)
                    for i in range(3): bm.faces.new((lo[i],lo[(i+1)%3],hi[(i+1)%3],hi[i]))
                    bmesh.ops.recalc_face_normals(bm,faces=bm.faces); me=bpy.data.meshes.new('k'); bm.to_mesh(me); o=bpy.data.objects.new('k',me); bpy.context.collection.objects.link(o); me.materials.append(hide); v=o.modifiers.new('v','BEVEL'); v.width=.004; v.segments=4
        save(sc,R+name+'.png')
def papers():
    white=(.80,.79,.755)
    def one(name,W,H,view,w,h,color,curl,samples=56,**k):
        sc=scene(W,H,samples,view); sc.camera.data.ortho_scale=max(view*W/H,view); catcher(); sheet(w,h,paper(color),curl,**k); save(sc,R+name+'.png')
    lift=lambda s: lambda u,v: max(0,u-.62)**2*max(0,.42-v)**1.4*9*s + max(0,.34-u)**2*max(0,.36-v)*5*s + .018*math.sin(u*3.0+.4)*(1-v)
    one('page',900,1080,1.2,.90,1.08,white,lift(1),torn='top',seed=3)
    one('card',1000,760,.92,1.10,.80,(.79,.77,.71),lambda u,v:.040*(1-v)**2.2*(.35+abs(2*u-1)**1.6)+max(0,u-.7)**2*max(0,.35-v)*4)
    one('planner',2000,620,.74,2.27,.62,white,lambda u,v:.020*(1-v)**2+max(0,u-.90)**2*max(0,.62-v)**1.3*14+max(0,.10-u)**2*max(0,.6-v)**1.3*11+.007*math.sin(u*15)*(1-v),nx=220)
    one('sticky',820,820,1.16,1,1,(.86,.66,.115),lambda u,v:.150*(1-v)**2.7*(.65+.6*u)+.002)
    one('sticky2',820,820,1.16,1,1,(.80,.27,.36),lambda u,v:.060*(1-v)**2.4*(1.2-.5*u)+.002)
    sc=scene(1000,1000,56,1.16); catcher(); ph=mat('ph',(.86,.86,.85),.16,0,Coat_Weight=.5); sheet(1,1,ph,lambda u,v:.055*(1-v)**2.2+.020*(2*u-1)**2,thick=.004); save(sc,R+'photo.png')
def timer():
    """One kitchen timer. A taller screen for two, and taller again for three."""
    for rows,screen in ((1,.27),(2,.42),(3,.58)):
        high=screen+.27; sc=scene(952,round(700*(high+.24)),80,high+.24); sc.camera.data.ortho_scale=max(1.36,high+.24); catcher()
        body=mat('b',(.76,.755,.73),.30,0,Coat_Weight=.35); dark=mat('d',(.035,.038,.042),.25,0,Coat_Weight=.5); lcd=mat('l',(.40,.455,.36),.24,0,Coat_Weight=.6)
        rim=mat('r',(.60,.60,.62),.22,1); go=mat('g',(.62,.12,.03),.4); grey=mat('y',(.20,.21,.22),.45)
        box(1.12,high,.075,(0,0,.0375),rim,.05,10); box(1.10,high-.02,.11,(0,0,.075),body,.05,12)
        top=high/2-.045-screen/2
        box(.98,screen+.05,.014,(0,top,.128),dark,.012,6); box(.92,screen,.010,(0,top,.131),lcd,.004,4)
        for x,m in ((-.30,grey),(0,grey),(.30,go)): box(.20,.075,.034,(x,-high/2+.095,.135),m,.018,8)
        save(sc,R+f'timer-{rows}.png')
def tube(points,r,m,order=4):
    d=bpy.data.curves.new('c','CURVE'); d.dimensions='3D'; d.bevel_depth=r; d.bevel_resolution=8; d.resolution_u=24; s=d.splines.new('NURBS'); s.points.add(len(points)-1)
    for p,q in zip(s.points,points): p.co=(*q,1)
    s.use_endpoint_u=True; s.order_u=min(order,len(points)); d.materials.append(m); d.use_fill_caps=True; o=bpy.data.objects.new('c',d); bpy.context.collection.objects.link(o); return o
def player():
    """A record player from above. Once with the needle down, and once with the arm put away."""
    for name,playing in (('player',True),('player-off',False)):
        W,H=1.42,1.10; sc=scene(1200,round(1200*(H+.24)/(W+.24)),110,H+.24); sc.camera.data.ortho_scale=W+.24; catcher()
        wood=mat('wood',(.2,.09,.04),.38,0,Coat_Weight=.35,Coat_Roughness=.25); recolour(wood,grain(wood,5.5,.10,.004,10,(.55,9,1)),((.28,(.060,.022,.010)),(.46,(.150,.062,.026)),(.58,(.230,.105,.045)),(.74,(.105,.042,.018))))
        metal=mat('m',(.66,.66,.67),.24,1); dark=mat('d',(.020,.020,.022),.42); chrome=mat('c',(.80,.80,.81),.12,1); black=mat('k',(.012,.012,.013),.35,0,Coat_Weight=.6)
        box(W,H,.16,(0,0,.08),wood,.035,10)
        cx=-.18
        lathe([(0,.165),(.515,.165),(.530,.172),(.530,.196),(.520,.204),(0,.204)],metal,200,(cx,0,0)); lathe([(0,.205),(.505,.205),(.505,.209),(0,.209)],dark,160,(cx,0,0))
        vinyl=mat('v',(.010,.010,.011),.30,0,Anisotropic=.92,Specular_IOR_Level=.75); n=vinyl.node_tree.nodes; l=vinyl.node_tree.links; b=n['Principled BSDF']
        t=n.new('ShaderNodeTangent'); t.direction_type='RADIAL'; t.axis='Z'; l.new(t.outputs[0],b.inputs['Tangent'])
        co=n.new('ShaderNodeTexCoord'); ln=n.new('ShaderNodeVectorMath'); ln.operation='LENGTH'; l.new(co.outputs['Object'],ln.inputs[0]); no=n.new('ShaderNodeTexNoise'); no.noise_dimensions='1D'; no.inputs['Scale'].default_value=150; no.inputs['Detail'].default_value=2; l.new(ln.outputs['Value'],no.inputs['W'])
        bu=n.new('ShaderNodeBump'); bu.inputs['Strength'].default_value=.30; bu.inputs['Distance'].default_value=.002; l.new(no.outputs[0],bu.inputs['Height']); l.new(bu.outputs[0],b.inputs['Normal'])
        rings=[(0,.216),(.236,.216),(.240,.2165),(.262,.2165)]
        for r in (.262,.335,.405,.470): rings+=[(r,.2175),(r+.004,.2163),(r+.008,.2175)]
        rings+=[(.484,.2178),(.490,.215),(.490,.210)]
        lathe(rings,vinyl,240,(cx,0,0)); label=paper((.42,.055,.030),'label',.6); lathe([(0,.2172),(.232,.2172),(.234,.216)],label,160,(cx,0,0))
        lathe([(0,.262),(.006,.260),(.0095,.252),(.0095,.21)],chrome,40,(cx,0,0))
        px,py=.560,.360; a=math.atan2(-.13-py,.215-px) if playing else math.radians(-91)
        at=lambda along,side=0,z=.30:(px+along*math.cos(a)-side*math.sin(a),py+along*math.sin(a)+side*math.cos(a),z)
        lathe([(.088,.16),(.088,.176),(.080,.184),(0,.184)],metal,90,(px,py,0)); lathe([(.040,.18),(.040,.27),(.034,.285),(0,.285)],dark,60,(px,py,0)); lathe([(.026,.28),(.026,.318),(.020,.325),(0,.325)],chrome,50,(px,py,0))
        tube([at(-.08),at(.02),at(.30),at(.44,.004),at(.52,.004)],.0125,chrome)
        w=lathe([(0,-.05),(.040,-.05),(.046,-.044),(.046,.030),(.040,.036),(0,.036)],metal,70); w.location=at(-.125); w.rotation_euler=(0,math.pi/2,a)
        h=box(.115,.052,.020,(0,0,0),black,.007,5); h.location=at(.565,-.004,.288); h.rotation_euler=(0,0,a-.20)
        f=box(.010,.040,.006,(0,0,0),chrome,.002,3); f.location=at(.545,.034,.292); f.rotation_euler=(0,0,a-.20)
        if not playing: box(.030,.050,.13,(px+.004,py-.42,.225),dark,.008,5)
        for x,y,r in ((.575,-.430,.052),(.435,-.460,.030)):
            lathe([(r,.16),(r,.205),(r*.93,.214),(0,.214)],metal,70,(x,y,0)); q=box(.006,r*.62,.004,(x,y+r*.55,.2155),dark,.001,2)
        lamp=mat('lamp',(.9,.32,.05),.3); lamp.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value=(1,.35,.06,1); lamp.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value=4 if playing else 0
        lathe([(.011,.16),(.011,.166),(0,.169)],lamp if playing else dark,30,(.435,-.400,0))
        save(sc,R+name+'.png')
def ticket():
    """A cinema ticket, with a stub to tear off."""
    W,H=1.56,.70; sc=scene(1240,round(1240*(H+.2)/(W+.2)),64,H+.2); sc.camera.data.ortho_scale=W+.2; catcher()
    card=paper((.80,.60,.30),'ticket',1.5); red=mat('red',(.42,.035,.025),.8); lift=lambda u,v:.030*(1-v)**2.4*(.4+abs(2*u-1)**2)
    o=sheet(W,H,card,lift,nx=700,ny=314,thick=.004); bm=bmesh.new(); bm.from_mesh(o.data); tear=W/2-.36; gone=[]
    for f in bm.faces:
        c=f.calc_center_median(); x,y=c.x,c.y
        bite=any((x-s*W/2)**2+(y-k*.0875)**2<.0265**2 for s in (-1,1) for k in range(-4,5)) or any((x-tear)**2+(y-s*H/2)**2<.042**2 for s in (-1,1)) or (abs(x-tear)<.0042 and math.fmod(y+10,.040)<.021)
        if bite: gone.append(f)
    bmesh.ops.delete(bm,geom=gone,context='FACES'); bm.to_mesh(o.data)
    def line(x,y,w,h): z=sheet(w,h,red,lambda u,v:lift((x+(u-.5)*w)/W+.5,(y+(v-.5)*h)/H+.5)+.0035,nx=max(1,int(w*60)),ny=max(1,int(h*60)),thick=.0006); z.location=(x,y,0)
    a,b2=-W/2+.075,tear-.045
    for i,t in ((0,.0075),(.017,.0028)):
        for y in (H/2-.055-i,-H/2+.055+i): line((a+b2)/2,y,b2-a-2*i,t)
        for x in (a+i,b2-i): line(x,0,t,H-.11-2*i)
    for text,size,x in (('ADMIT',.080,tear+.125),('ONE',.080,tear+.225)):
        q=words(text,size,(x,0,.042),red,'libre-franklin-600',rot=math.pi/2); q.visible_shadow=False
    save(sc,R+'ticket.png')
for name in sys.argv[1:]: globals()[name]()
