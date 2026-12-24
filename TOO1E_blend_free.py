import numpy as np, cv2, json
D='/tmp/claude-0/s/901279108323/scratchpad/'
base=cv2.imread(D+'too1/TOO1_r1.png'); ed=cv2.imread(D+'too1e/TOO1E.png'); m0=cv2.imread(D+'too1/TOO1_r1_edit_mask.png',0)
H,W=base.shape[:2]; rep={}
WAIST=1230
g0=cv2.cvtColor(base,cv2.COLOR_BGR2GRAY); g1=cv2.cvtColor(ed,cv2.COLOR_BGR2GRAY)
yy=np.arange(H)[:,None]*np.ones((1,W))
keep=(yy<WAIST-60)                                   # alignment uses the upper body + background only
def err(a,b,k): return round(float(np.abs(a.astype(np.float32)-b.astype(np.float32))[k].mean()),2)
rep['upper_mean_abs_diff_raw']=err(g0,g1,keep)
s=0.25; a=cv2.resize(g0,None,fx=s,fy=s); b=cv2.resize(g1,None,fx=s,fy=s); k=cv2.resize(keep.astype(np.uint8)*255,None,fx=s,fy=s)
warp=np.eye(2,3,dtype=np.float32)
_,warp=cv2.findTransformECC(a,b,warp,cv2.MOTION_AFFINE,(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,300,1e-7),k,5); warp[:,2]/=s
rep['affine_edit_to_base']=np.round(warp,4).tolist()
al=cv2.warpAffine(ed,warp,(W,H),flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
ga=cv2.cvtColor(al,cv2.COLOR_BGR2GRAY); rep['upper_mean_abs_diff_aligned']=err(g0,ga,keep)
# where did the edit really change things below the waist?
d=cv2.GaussianBlur(np.abs(base.astype(np.int16)-al.astype(np.int16)).max(2).astype(np.uint8),(0,0),3)
ch=((d>22)&(yy>=WAIST)).astype(np.uint8)*255
ch=cv2.morphologyEx(ch,cv2.MORPH_OPEN,np.ones((9,9),np.uint8)); ch=cv2.morphologyEx(ch,cv2.MORPH_CLOSE,np.ones((41,41),np.uint8))
n,lab,st,_=cv2.connectedComponentsWithStats(ch); seed=cv2.dilate(m0,np.ones((15,15),np.uint8))>0
grow=np.zeros_like(ch)
for i in range(1,n):
    if st[i,4]>800 and (seed&(lab==i)).any(): grow[lab==i]=255
m=cv2.dilate(np.maximum(m0,grow),np.ones((25,25),np.uint8)); m[:WAIST]=0
cnt,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE); m=np.zeros_like(m); cv2.drawContours(m,cnt,-1,255,-1)   # fill holes
low=m.copy(); low[:2230]=0; pts=cv2.findNonZero(low); hull=cv2.convexHull(pts); fl=np.zeros_like(m); cv2.fillPoly(fl,[hull],255); fl[:2230]=0; m=np.maximum(m,fl)
rep['mask_pct_of_image']=round(float((m>0).mean()*100),1); rep['mask_growth_pct_of_image']=round(float(((m>0)&(m0==0)).mean()*100),1)
ring=(cv2.dilate(m,np.ones((41,41),np.uint8))>0)&(m==0)&(d<12)
gain=[float(base[...,c][ring].mean()/max(1,al[...,c][ring].mean())) for c in range(3)]; rep['colour_gain_bgr']=[round(x,3) for x in gain]
al2=np.clip(al.astype(np.float32)*np.array(gain),0,255)
fa=cv2.GaussianBlur((m>0).astype(np.float32),(0,0),8); fa=(fa*(m>0)); fb=cv2.GaussianBlur((m>0).astype(np.float32),(0,0),35)*(m>0); fl_zone=(yy>2230)&(d<25); fa=np.where(fl_zone,np.minimum(fa,fb),fa)[...,None]
out=(base.astype(np.float32)*(1-fa)+al2*fa).round().astype(np.uint8)
rep['pixels_outside_mask_identical_to_TOO1_r1']=bool((out[m==0]==base[m==0]).all())
rep['upper_body_rows_identical']=bool((out[:WAIST]==base[:WAIST]).all())
seam=(cv2.dilate(m,np.ones((7,7),np.uint8))>0)&(cv2.erode(m,np.ones((7,7),np.uint8))==0)
rep['seam_colour_step_mean']=round(float(np.abs(out.astype(np.int16)-al2.astype(np.int16)).max(2)[seam].mean()),2)
cv2.imwrite(D+'too1e/TOO1E_final_mask.png',m); cv2.imwrite(D+'too1e/TOO1E_composited.png',out)
ov=out.copy(); cnt,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE); cv2.drawContours(ov,cnt,-1,(255,0,255),4); cv2.line(ov,(0,WAIST),(W,WAIST),(0,255,255),2)
cv2.imwrite(D+'too1e/mask_final_overlay.jpg',cv2.resize(ov,(768,1376)))
print(json.dumps(rep))
