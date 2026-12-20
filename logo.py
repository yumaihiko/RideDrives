from PIL import Image

for ext in ("ico", "icns"):
    Image.open("RideDrive.png").save("RideDrive." + ext)
