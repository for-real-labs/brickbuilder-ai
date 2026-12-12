"""Shared crop geometry for synthetic renders and real scanner crops."""
from PIL import Image, ImageOps

PREPROCESS = dict(size=224, pad=[255, 255, 255], resample="bicubic", exif=True,
                  scale=1 / 255, mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])


def fit_crop(image, settings=PREPROCESS):
    if settings["exif"]:
        image = ImageOps.exif_transpose(image)
    image = image.convert("RGBA")
    canvas = Image.new("RGB", image.size, tuple(settings["pad"]))
    canvas.paste(image, mask=image.getchannel("A"))
    size = settings["size"]
    return ImageOps.pad(canvas, (size, size), method=Image.Resampling[settings["resample"].upper()],
                        color=tuple(settings["pad"]))
