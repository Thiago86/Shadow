import cv2, numpy as np
big=cv2.imread('big.png'); H,W=big.shape[:2]
m=cv2.imread('mask.png',0).astype(np.float32)
m=np.clip((m-30)*255/120,0,255).astype(np.uint8)
m[:292]=0; m[292:314,:1195]=0; m[:385,:1040]=0; m[:385,1262:]=0
m[806:,1262:]=0; m[715:,1360:]=0; m[:,:760]=0
# make the body opaque: faint areas of the mask would let the filled background show through
body=((m>22)*255).astype(np.uint8)
body[:392]=0
body=cv2.morphologyEx(body,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
m=np.maximum(m,cv2.GaussianBlur(cv2.erode(body,np.ones((3,3),np.uint8)),(3,3),0))
cv2.fillPoly(m,[np.array([(1075,600),(1180,600),(1232,862),(1262,945),(935,945),(985,862)])],255)  # lower coat and the debris under it
# debris: the dark shapes joined to the bottom edge
dark=((cv2.cvtColor(big,cv2.COLOR_BGR2GRAY)<34)&(np.arange(H)[:,None]>H*0.66)&(m<128)).astype(np.uint8)
n,lab=cv2.connectedComponents(dark)
keep=np.isin(lab,np.unique(lab[-1][dark[-1]>0])).astype(np.uint8)*255
keep=cv2.GaussianBlur(keep,(3,3),0)
hole=cv2.dilate(((m>20)*255).astype(np.uint8),np.ones((21,21),np.uint8))
hole=cv2.max(hole,cv2.dilate(keep,np.ones((9,9),np.uint8)))
s=cv2.resize(big,(W//3,H//3)); sh=cv2.resize(hole,(W//3,H//3),interpolation=cv2.INTER_NEAREST)
fill=cv2.resize(cv2.inpaint(s,sh,9,cv2.INPAINT_TELEA),(W,H))
a=cv2.GaussianBlur(hole,(15,15),0)[...,None]/255.0
bg=(big*(1-a)+fill*a).astype(np.uint8)
sharp=cv2.addWeighted(big,1.4,cv2.GaussianBlur(big,(0,0),2),-0.4,0)
cv2.imwrite('bg.jpg',bg,[cv2.IMWRITE_JPEG_QUALITY,90])
cv2.imwrite('hero.png',np.dstack([sharp,m]))
cv2.imwrite('fg.png',np.dstack([big*(keep[...,None]>0),keep]))
