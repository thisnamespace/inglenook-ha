"""The board: cork in an oak frame, lit from the upper left. Everything is procedural."""
import bpy, sys, math
W,H,S,OUT=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene; sc.render.engine='CYCLES'; c=sc.cycles; c.samples=S; c.use_denoising=True
sc.render.resolution_x,sc.render.resolution_y=W,H; sc.view_settings.view_transform='AgX'; sc.view_settings.look='AgX - Medium High Contrast'
A=W/H
def mat(name):
    m=bpy.data.materials.new(name); m.use_nodes=True; n=m.node_tree.nodes; return m,n,m.node_tree.links
# cork
m,n,l=mat('cork'); b=n['Principled BSDF']; b.inputs['Roughness'].default_value=.92
co=n.new('ShaderNodeTexCoord')
def noise(scale,detail=6,rough=.6,dist=0):
    x=n.new('ShaderNodeTexNoise'); x.inputs['Scale'].default_value=scale; x.inputs['Detail'].default_value=detail; x.inputs['Roughness'].default_value=rough; x.inputs['Distortion'].default_value=dist; l.new(co.outputs['Object'],x.inputs['Vector']); return x
def vor(scale,feature='F1',rand=1):
    x=n.new('ShaderNodeTexVoronoi'); x.feature=feature; x.inputs['Scale'].default_value=scale; x.inputs['Randomness'].default_value=rand
    # wobbled, so grains aren't neat cells
    w=noise(scale*1.6,3); mx=n.new('ShaderNodeVectorMath'); mx.operation='MULTIPLY_ADD'; l.new(w.outputs['Color'],mx.inputs[0]); mx.inputs[1].default_value=(.45/scale,)*3; l.new(co.outputs['Object'],mx.inputs[2]); l.new(mx.outputs[0],x.inputs['Vector']); return x
def ramp(src,stops):
    r=n.new('ShaderNodeValToRGB'); e=r.color_ramp.elements
    while len(e)<len(stops): e.new(.5)
    for el,(p,col) in zip(e,stops): el.position=p; el.color=(*col,1)
    l.new(src,r.inputs[0]); return r
def mix(f,a,bb,kind='MIX'):
    x=n.new('ShaderNodeMix'); x.data_type='RGBA'; x.blend_type=kind
    if isinstance(f,(int,float)): x.inputs[0].default_value=f
    else: l.new(f,x.inputs[0])
    l.new(a,x.inputs[6]); l.new(bb,x.inputs[7]); return x.outputs[2]
big=vor(88); small=vor(210)
cell=n.new('ShaderNodeSeparateColor'); l.new(big.outputs['Color'],cell.inputs[0])
base=ramp(cell.outputs[0],[(0,(.20,.095,.036)),(.18,(.36,.185,.075)),(.55,(.47,.265,.115)),(.85,(.55,.33,.155)),(1,(.64,.42,.22))])
cs=n.new('ShaderNodeSeparateColor'); l.new(small.outputs['Color'],cs.inputs[0])
fine=ramp(cs.outputs[1],[(0,(.55,.55,.55)),(.5,(.95,.95,.95)),(1,(1.12,1.1,1.05))])
col=mix(.65,base.outputs[0],fine.outputs[0],'MULTIPLY')
# dark bark flecks
fl=noise(130,5,.7,.8); fm=ramp(fl.outputs[0],[(0,(0,0,0)),(.585,(0,0,0)),(.64,(1,1,1)),(1,(1,1,1))])
dark=n.new('ShaderNodeRGB'); dark.outputs[0].default_value=(.085,.035,.014,1)
col=mix(fm.outputs[0],col,dark.outputs[0])
wide=noise(1.3,3); wr=ramp(wide.outputs[0],[(.3,(.86,.86,.86)),(.7,(1.08,1.07,1.05))]); col=mix(1,col,wr.outputs[0],'MULTIPLY')
l.new(col,b.inputs['Base Color'])
hs=n.new('ShaderNodeMath'); hs.operation='MULTIPLY_ADD'; edge=vor(88,'DISTANCE_TO_EDGE'); er=ramp(edge.outputs[0],[(0,(0,0,0)),(.13,(1,1,1))]); l.new(er.outputs[0],hs.inputs[0]); hs.inputs[1].default_value=.55
g=noise(320,6,.8); l.new(g.outputs[0],hs.inputs[2])
h2=n.new('ShaderNodeMath'); h2.operation='SUBTRACT'; l.new(hs.outputs[0],h2.inputs[0]); l.new(fm.outputs[0],h2.inputs[1])
bp=n.new('ShaderNodeBump'); bp.inputs['Strength'].default_value=.75; bp.inputs['Distance'].default_value=.0028; l.new(h2.outputs[0],bp.inputs['Height']); l.new(bp.outputs[0],b.inputs['Normal'])
bpy.ops.mesh.primitive_plane_add(size=1); p=bpy.context.object; p.scale=(A,1,1); bpy.ops.object.transform_apply(scale=True); p.data.materials.append(m)
# light: a window up and to the left, and the room
def area(loc,size,power,col):
    d=bpy.data.lights.new('a','AREA'); d.size=size; d.energy=power; d.color=col; o=bpy.data.objects.new('a',d); o.location=loc; bpy.context.collection.objects.link(o)
    from mathutils import Vector
    o.rotation_euler=(Vector((0,0,0))-Vector(loc)).to_track_quat('-Z','Y').to_euler()
area((-1.5,1.35,1.15),.55,46,(1,.955,.89)); area((1.6,-.6,2.6),2.2,26,(.88,.93,1))
w=bpy.data.worlds.new('w'); sc.world=w; w.use_nodes=True; w.node_tree.nodes['Background'].inputs[0].default_value=(.85,.9,1,1); w.node_tree.nodes['Background'].inputs[1].default_value=.42
cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; cam.ortho_scale=max(A,1); o=bpy.data.objects.new('c',cam); o.location=(0,0,3); bpy.context.collection.objects.link(o); sc.camera=o
sc.render.filepath=OUT; sc.render.image_settings.file_format='PNG'; bpy.ops.render.render(write_still=True)
