import bpy, bmesh, math, random
from mathutils import Vector, noise as mn
def scene(W,H,samples,height,exposure=0):
    """One unit is one unit of `height` up the picture. Lit from a window, up and to the left."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene; sc.render.engine='CYCLES'; c=sc.cycles; c.samples=samples; c.use_denoising=True
    sc.render.film_transparent=True; sc.render.resolution_x,sc.render.resolution_y=W,H
    sc.view_settings.view_transform='AgX'; sc.view_settings.look='AgX - Medium High Contrast'; sc.view_settings.exposure=exposure
    cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; cam.ortho_scale=height*max(W/H,1); o=bpy.data.objects.new('c',cam); o.location=(0,0,20*height); cam.clip_end=1000; bpy.context.collection.objects.link(o); sc.camera=o
    k=height
    def area(loc,size,power,col):
        d=bpy.data.lights.new('a','AREA'); d.size=size*k; d.energy=power*k*k; d.color=col; a=bpy.data.objects.new('a',d); a.location=Vector(loc)*k; bpy.context.collection.objects.link(a)
        a.rotation_euler=(-a.location).to_track_quat('-Z','Y').to_euler()
    area((-1.5,1.6,2.1),.6,95,(1,.96,.9)); area((1.8,-.8,3),2.5,40,(.88,.93,1))
    w=bpy.data.worlds.new('w'); sc.world=w; w.use_nodes=True; b=w.node_tree.nodes['Background']; b.inputs[0].default_value=(.88,.93,1,1); b.inputs[1].default_value=.5
    return sc
def catcher(z=0,size=50):
    bpy.ops.mesh.primitive_plane_add(size=size,location=(0,0,z)); p=bpy.context.object; p.is_shadow_catcher=True; return p
def mat(name,color,rough=.5,metal=0,**more):
    m=bpy.data.materials.new(name); m.use_nodes=True; b=m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value=(*color,1); b.inputs['Roughness'].default_value=rough; b.inputs['Metallic'].default_value=metal
    for k,v in more.items(): b.inputs[k.replace('_',' ')].default_value=v
    return m
def paper(color,name='paper',grain=1):
    m=mat(name,color,.88); n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']
    t=n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value=420; t.inputs['Detail'].default_value=5; t.inputs['Roughness'].default_value=.7
    c=n.new('ShaderNodeTexCoord'); l.new(c.outputs['Object'],t.inputs['Vector']); u=n.new('ShaderNodeBump'); u.inputs['Strength'].default_value=.12*grain; u.inputs['Distance'].default_value=.002; l.new(t.outputs[0],u.inputs['Height']); l.new(u.outputs[0],b.inputs['Normal'])
    return m
def save(sc,path):
    sc.render.filepath=path; sc.render.image_settings.file_format='PNG'; sc.render.image_settings.color_mode='RGBA'; bpy.ops.render.render(write_still=True)
def smooth(o,angle=.6):
    for f in o.data.polygons: f.use_smooth=True
    return o
def lathe(points,material,steps=96,loc=(0,0,0),rot=(0,0,0)):
    bm=bmesh.new(); vs=[bm.verts.new((r,0,z)) for r,z in points]
    for a,b in zip(vs,vs[1:]): bm.edges.new((a,b))
    bmesh.ops.spin(bm,geom=bm.verts[:]+bm.edges[:],axis=(0,0,1),cent=(0,0,0),dvec=(0,0,0),angle=2*math.pi,steps=steps)
    bmesh.ops.remove_doubles(bm,verts=bm.verts,dist=1e-5); bmesh.ops.recalc_face_normals(bm,faces=bm.faces)
    me=bpy.data.meshes.new('l'); bm.to_mesh(me); o=bpy.data.objects.new('l',me); bpy.context.collection.objects.link(o); o.location=loc; o.rotation_euler=rot; me.materials.append(material); return smooth(o)
def sheet(w,h,material,curl,nx=70,ny=70,torn=None,seed=1,holes=(),thick=.0016):
    """Paper w by h, bent by curl(u,v) (0..1 across, 0..1 up) which gives its height."""
    random.seed(seed); bm=bmesh.new(); g=[]
    for j in range(ny+1):
        row=[]
        for i in range(nx+1):
            u,v=i/nx,j/ny; x,y=(u-.5)*w,(v-.5)*h
            if torn and torn in('top','both') and j>=ny-2: y-= (abs(mn.fractal(Vector((u*17,seed,0)),1,2,5))*.022+.004)*(1 if j==ny else .5)
            if torn in('bottom','both') and j<=2: y+= (abs(mn.fractal(Vector((u*14,seed+9,0)),1,2,5))*.026+.004)*(1 if j==0 else .5)
            row.append(bm.verts.new((x,y,curl(u,v)+.0035)))
        g.append(row)
    for j in range(ny):
        for i in range(nx): bm.faces.new((g[j][i],g[j][i+1],g[j+1][i+1],g[j+1][i]))
    me=bpy.data.meshes.new('s'); bm.to_mesh(me); o=bpy.data.objects.new('s',me); bpy.context.collection.objects.link(o); me.materials.append(material); smooth(o)
    s=o.modifiers.new('t','SOLIDIFY'); s.thickness=thick; s.offset=0
    return o
