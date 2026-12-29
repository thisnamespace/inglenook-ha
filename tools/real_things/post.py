"""PNG renders to the WebP the screen uses: whites a little cleaner, and a shadow that never ends in a hard edge."""
import numpy as np, sys, os
from PIL import Image
R='renders/'; O='../../custom_components/inglenook/screen/real/'; os.makedirs(O,exist_ok=True)
SIZES={'clock':(640,.10),'menu':(620,.08),'menu-open':(1100,.08),'timer-1':(620,.08),'timer-2':(620,.08),'timer-3':(620,.08),'page':(720,.045),'card':(800,.045),'planner':(1700,.05),'sticky':(600,.06),'sticky2':(480,.06),'photo':(760,.06),'frame':(2064,.0)}
WHITER={'clock':1.13,'menu':1.06,'menu-open':1.06,'timer-1':1.1,'timer-2':1.1,'timer-3':1.1,'page':1.13,'card':1.13,'planner':1.13,'photo':1.12,'sticky':1.10,'sticky2':1.10}
NAMES={'sticky2':'sticky-pink'}
for f in sorted(os.listdir(R)):
    n=f[:-4]
    if n in('cork',): Image.open(R+f).convert('RGB').save(O+'../cork.webp',quality=80,method=6); continue
    if n=='wall': Image.open(R+f).convert('RGB').save(O+'wall.webp',quality=74,method=6); continue
    im=Image.open(R+f).convert('RGBA'); w,fe=SIZES.get(n,(200,.10))
    a=np.asarray(im).astype(float)
    h,ww=a.shape[:2]
    if fe:
        d=fe*min(h,ww)
        x=np.minimum(np.arange(ww),np.arange(ww)[::-1])/d; y=np.minimum(np.arange(h),np.arange(h)[::-1])/d
        ramp=np.clip(np.minimum(x[None,:],y[:,None]),0,1); a[...,3]*=ramp*ramp*(3-2*ramp)
    k=WHITER.get(n,1)
    if k!=1: v=a[...,:3]/255; a[...,:3]=255*np.clip(1-(1-np.clip(v*k,0,None))*1,0,1)
    if n.startswith('menu'): # the lamp's cooler than the card, so the cream comes out grey
        pale=np.clip((a[...,:3].min(2)-120)/60,0,1)[...,None]; a[...,:3]*=1+pale*(np.array([1.07,1.02,.90])-1) # WARM
    im=Image.fromarray(a.clip(0,255).astype('uint8')); im=im.resize((w,round(w*h/ww)),Image.LANCZOS)
    im.save(O+NAMES.get(n,n)+'.webp',quality=84,alpha_quality=88,method=6)
print({f:os.path.getsize(O+f)//1024 for f in sorted(os.listdir(O))})
