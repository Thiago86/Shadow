from PIL import Image
from rembg import remove, new_session
im=Image.open('art.jpg').convert('RGB')
W=1806; H=1017
big=im.resize((W,H),Image.LANCZOS); big.save('big.png')
for m in ['isnet-general-use']:
    remove(big,session=new_session(m),only_mask=True).save('mask.png')
