from PIL import Image
from rembg import remove, new_session
im=Image.open('art.jpg').convert('RGB')
big=im.resize((im.width*3//2,im.height*3//2),Image.LANCZOS); big.save('big.png')
remove(big,session=new_session('isnet-general-use'),only_mask=True).save('mask.png')
