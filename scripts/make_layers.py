import cv2, numpy as np
big=cv2.imread('big.png'); H,W=big.shape[:2]
m=cv2.imread('mask.png',0).astype(np.float32)
m=np.clip((m-30)*255/120,0,255).astype(np.uint8)
m[812:,1085:]=0; m[700:,1178:]=0; m[:250]=0; m[:,:570]=0; m[:,1185:]=0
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
