"""What a child's frame is made of: scenes in painted wood, lit from a window, and the wooden
rings that chores, stickers and a present sit in. Run it with Blender's Python (bpy)."""
import math, random, sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "../real_things"))
from lib import *
from shapely.geometry import Polygon, Point, LineString, box as rect
from shapely.ops import unary_union
OUT = str(HERE / 'scenes') + '/'
W, H = 1600, 1000
def at(x, y): return x/1000-.8, .5-y/1000
def painted(name, c, rough=.42, grain=.5):
    """Satin paint with the wood just showing through."""
    m = mat(name, c, rough, 0, Coat_Weight=.18, Coat_Roughness=.3); n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']
    co=n.new('ShaderNodeTexCoord'); mp=n.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value=(3,46,3); l.new(co.outputs['Object'],mp.inputs[0])
    t=n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value=2.4; t.inputs['Detail'].default_value=8; t.inputs['Distortion'].default_value=.5; l.new(mp.outputs[0],t.inputs['Vector'])
    r=n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].position=.3; r.color_ramp.elements[1].position=.72
    r.color_ramp.elements[0].color=(*[v*(1-.20*grain) for v in c],1); r.color_ramp.elements[1].color=(*[min(1,v*(1+.10*grain)) for v in c],1)
    l.new(t.outputs[0],r.inputs[0]); l.new(r.outputs[0],b.inputs['Base Color'])
    u=n.new('ShaderNodeBump'); u.inputs['Strength'].default_value=.16*grain; u.inputs['Distance'].default_value=.002; l.new(t.outputs[0],u.inputs['Height']); l.new(u.outputs[0],b.inputs['Normal'])
    return m
def birch(name='birch', c=(.72,.50,.28)): return painted(name, c, .5, 1.5)
def slab(shape, z, thick, m, bevel=.006, px=True):
    """A flat shape cut from board, its edges rounded over. In picture dots."""
    shape = shape.simplify(.6) if px else shape
    for part in getattr(shape,'geoms',[shape]):
        if part.is_empty or part.area < 4: continue
        cu=bpy.data.curves.new('s','CURVE'); cu.dimensions='2D'; cu.fill_mode='BOTH'; cu.extrude=max(thick/2-bevel,.0005); cu.bevel_depth=bevel; cu.bevel_resolution=4; cu.offset=-bevel
        for ring in (part.exterior,*part.interiors):
            pts=list(ring.coords)[:-1]; s=cu.splines.new('POLY'); s.points.add(len(pts)-1); s.use_cyclic_u=True
            for p,(x,y) in zip(s.points,pts): p.co=(*at(x,y),0,1)
        o=bpy.data.objects.new('s',cu); o.location=(0,0,z+thick/2); cu.materials.append(m); bpy.context.collection.objects.link(o)
def ball(x,y,r,z,m,flat=1.0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96,ring_count=48,radius=r/1000,location=(*at(x,y),z)); o=bpy.context.object; o.scale=(1,1,flat); o.data.materials.append(m); smooth(o); return o
def cloud(x,y,s): return unary_union([Point(x+dx*s,y+dy*s).buffer(r*s,32) for dx,dy,r in ((-62,6,34),(-24,-18,46),(28,-12,40),(66,8,30))]+[rect(x-66*s,y,x+70*s,y+38*s).buffer(2*s)]).buffer(5*s).buffer(-5*s)
def hill(points, bottom=1060):
    xs=[p[0] for p in points]; out=[]
    for i in range(len(points)-1):
        (ax,ay),(bx,by)=points[i],points[i+1]
        for k in range(24):
            t=k/24; e=(1-math.cos(math.pi*t))/2; out.append((ax+(bx-ax)*t, ay+(by-ay)*e))
    return Polygon(out+[points[-1],(xs[-1],bottom),(xs[0],bottom)])
def star(x,y,r,inner=.5,turn=0): return Polygon([(x+math.sin(math.pi*k/5+turn)*(r if k%2==0 else r*inner), y-math.cos(math.pi*k/5+turn)*(r if k%2==0 else r*inner)) for k in range(10)]).buffer(-r*.08).buffer(r*.16).buffer(-r*.08)
def leaf(x,y,long,wide,turn):
    pts=[(math.sin(t)*wide*(1-.25*math.cos(t)), -long/2*(1-math.cos(t))) for t in [i*2*math.pi/40 for i in range(40)]]
    c,s=math.cos(turn),math.sin(turn); return Polygon([(x+a*c-b*s,y+a*s+b*c) for a,b in pts])
def begin(samples, wide=W, high=H, exposure=.05):
    sc=scene(wide,high,samples,high/1000,exposure); sc.camera.data.ortho_scale=max(wide,high)/1000; sc.view_settings.view_transform='Standard'; sc.view_settings.look='None'
    for o in bpy.data.objects:
        if o.type=='LIGHT': o.data.size*=(2.2 if o.data.size<1.2*high/1000 else 1); o.data.energy*=1.12
    return sc
def wall(m): bpy.ops.mesh.primitive_plane_add(size=6); bpy.context.object.data.materials.append(m)

def meadow(n):
    sc=begin(n); random.seed(3); wall(painted('sky',(.30,.62,.86),.7,.25))
    cream=painted('cloud',(.90,.89,.85),.5,.3)
    for x,y,s,z in ((560,86,1.0,.012),(930,150,.75,.02),(150,330,.72,.012)): slab(cloud(x,y,s),z,.022,cream,.008)
    bands=((.78,.07,.05),(.90,.30,.03),(.93,.66,.05),(.16,.50,.16),(.06,.27,.62),(.36,.14,.50))
    for i,c in enumerate(bands):
        r=470-i*38; ring=Point(1310,690).buffer(r,96).difference(Point(1310,690).buffer(r-35,96)).intersection(rect(0,0,1900,760))
        slab(ring,.02,.05-.002*i,painted(f'band{i}',c,.38,.7),.007)
    slab(hill([(-60,640),(260,560),(640,668),(980,600),(1300,690),(1680,610)]),.075,.03,painted('g1',(.36,.58,.16),.5,.6),.009)
    slab(hill([(-60,740),(200,716),(560,660),(900,742),(1240,690),(1680,760)]),.125,.03,painted('g2',(.20,.45,.10),.5,.6),.009)
    slab(hill([(-60,850),(330,800),(800,846),(1260,796),(1680,850)]),.175,.03,painted('g3',(.10,.31,.07),.5,.6),.009)
    petals=[painted('p1',(.92,.90,.86),.45,.2),painted('p2',(.90,.30,.42),.45,.2),painted('p3',(.95,.62,.06),.45,.2)]; mid=painted('mid',(.93,.58,.03),.4,.2); mid2=painted('mid2',(.85,.83,.76),.4,.2)
    for k,(x,y,r,z) in enumerate(((44,628,17,.108),(400,640,15,.108),(716,690,17,.158),(1020,652,15,.108),(1560,674,17,.108),(62,776,20,.158),(420,752,18,.158),(812,772,20,.158),(1196,752,18,.158),(1560,792,20,.158))):
        slab(unary_union([Point(x+r*math.cos(a*1.2566),y+r*math.sin(a*1.2566)).buffer(r*.66,20) for a in range(5)]+[Point(x,y).buffer(r*.9,20)]),z,.012,petals[k%3],.004); ball(x,y,r*.55,z+.013,mid if k%3!=2 else mid2,.6)
    save(sc,OUT+'meadow.png')
def space(n):
    sc=begin(n,exposure=.2); random.seed(8); wall(painted('night',(.018,.035,.16),.7,.4))
    slab(hill([(-60,520),(300,300),(760,430),(1150,180),(1680,330)]),.006,.012,painted('n2',(.035,.055,.24),.65,.4),.004)
    slab(hill([(-60,640),(420,520),(860,610),(1300,430),(1680,560)]),.022,.014,painted('n3',(.075,.085,.36),.6,.4),.005)
    gold=painted('gold',(.95,.66,.10),.32,.3); pale=painted('pale',(.90,.88,.80),.4,.2)
    spots=[(70,250,20),(330,60,15),(520,130,24),(700,70,14),(690,60,14),(1130,120,13),(1200,120,13),(150,440,14),(470,380,13),(760,330,16),(960,360,13),(1040,500,17),(620,540,13),(300,560,16),(1540,560,18)]
    for k,(x,y,r) in enumerate(spots): slab(star(x,y,r,.5,random.uniform(-.3,.3)),.040,.012,gold if k%3 else pale,.0035)
    for _ in range(46): x,y=random.randint(10,1590),random.randint(10,620); slab(Point(x,y).buffer(random.choice((2.6,3.4,4.4)),12),.038,.004,pale,.001)
    ball(1010,82,50,.10,painted('planet',(.80,.24,.10),.42,.9),.55)
    for r,c in ((88,(.93,.66,.25)),(73,(.86,.42,.18))):
        bpy.ops.mesh.primitive_torus_add(major_radius=r/1000,minor_radius=.0055,major_segments=160,location=(*at(1010,82),.10),rotation=(math.radians(66),math.radians(-14),math.radians(12))); o=bpy.context.object; o.data.materials.append(painted(f'r{r}',c,.38,.4)); smooth(o)
    ball(850,66,24,.07,painted('small',(.10,.50,.55),.4,.6),.6)
    grey=painted('moon1',(.27,.27,.40),.6,.5); lite=painted('moon2',(.44,.43,.58),.6,.4)
    slab(hill([(-60,700),(300,650),(760,720),(1200,650),(1680,715)]),.09,.03,grey,.009)
    front=hill([(-60,800),(400,756),(900,810),(1330,760),(1680,806)])
    holes=[(520,722,44,17,1),(1010,712,36,14,1),(1430,700,50,18,1),(210,712,34,13,1)]
    from shapely.affinity import scale as sc2
    slab(front,.14,.03,lite,.009)
    for x,y,a,b,_ in holes: slab(sc2(Point(x,y).buffer(1,40),a,b),.121,.004,painted('crater',(.17,.17,.28),.7,.3),.0015)
    save(sc,OUT+'space.png')
def sea(n):
    sc=begin(n,exposure=.1); random.seed(5); wall(painted('w0',(.10,.46,.66),.7,.3))
    for i,(c,y0,z) in enumerate((((.07,.38,.60),190,.010),((.045,.29,.52),350,.030),((.030,.21,.43),520,.050))):
        pts=[(-60+k*145,y0+(26 if k%2 else -26)+14*math.sin(k*1.7+i)) for k in range(13)]; slab(hill(pts),z,.016,painted(f'w{i+1}',c,.55,.5),.006)
    weed=[painted('k1',(.09,.42,.20),.45,.6),painted('k2',(.18,.56,.22),.45,.6),painted('k3',(.05,.30,.22),.45,.6)]
    for x,y,k,h in ((56,800,0,1.3),(400,780,1,.85),(806,800,2,.95),(1180,770,0,.8),(1500,800,1,1.35)):
        for j,(dx,t,l) in enumerate(((0,0,260),(-24,-.28,190),(26,.30,200),(-46,-.6,130),(48,.62,130))): slab(leaf(x+dx*.6,y,l*h,26*h,t),.076+.004*j,.013,weed[(k+j)%3],.005)
    coral=painted('coral',(.90,.24,.20),.42,.5); pink=painted('pink',(.88,.36,.52),.42,.5)
    def branch(x,y,s,m,z):
        lines=[LineString([(x,y),(x,y-205*s)]),LineString([(x,y-50*s),(x-52*s,y-112*s),(x-54*s,y-190*s)]),LineString([(x,y-64*s),(x+50*s,y-124*s),(x+52*s,y-215*s)]),LineString([(x-53*s,y-130*s),(x-94*s,y-160*s),(x-96*s,y-196*s)]),LineString([(x+50*s,y-140*s),(x+92*s,y-168*s),(x+94*s,y-205*s)])]
        slab(unary_union([q.buffer(11*s,24) for q in lines]).buffer(6*s).buffer(-6*s),z,.018,m,.006)
    branch(205,800,1.15,coral,.105); branch(620,790,.9,pink,.105); branch(1000,790,.95,coral,.105); branch(1370,800,1.1,pink,.105)
    slab(hill([(-60,730),(320,690),(800,742),(1240,690),(1680,736)]),.13,.028,painted('sand1',(.80,.56,.28),.75,.6),.009)
    slab(hill([(-60,836),(420,790),(860,838),(1330,790),(1680,834)]),.175,.028,painted('sand2',(.90,.70,.40),.75,.5),.009)
    glass=mat('bubble',(.62,.86,.93),.12,0,Coat_Weight=1)
    for x,y,r in ((300,520,17),(326,470,11),(312,436,7),(720,500,15),(744,452,10),(1120,470,14),(1100,430,9),(120,330,12),(140,296,8),(930,90,13),(956,60,8),(640,70,10)): ball(x,y,r,.09,glass)
    shell=painted('shell',(.93,.78,.66),.4,.3)
    for x,y in ((470,744),(1110,742),(1560,752)): slab(unary_union([leaf(x,y,44,8,t) for t in (-.9,-.55,-.18,.18,.55,.9)]).buffer(2),.160,.012,shell,.004)
    save(sc,OUT+'sea.png')
def parts(n):
    """The wooden rings that chores, stickers and the present sit in."""
    for name,size,rim,depth in (('pad',300,15,.026),('medal',500,22,.032)):
        sc=begin(n,size,size); r={'pad':113,'medal':196}[name]; bpy.context.scene.view_settings.exposure=.2
        catcher(size=4); cx,cy=W/2,H/2
        slab(Point(cx,cy).buffer(r,96).difference(Point(cx,cy).buffer(r-rim,96)),0,depth,birch(),min(.007,rim/2400)); slab(Point(cx,cy).buffer(r-rim+1,96),0,depth*.42,painted('in',(.90,.88,.82),.6,.15),.001)
        save(sc,OUT+name+'.png')
if __name__=='__main__':
    n=int(sys.argv[2]) if len(sys.argv)>2 else 24
    for each in sys.argv[1].split(','): globals()[each](n)
