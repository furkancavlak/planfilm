"""Open a drawing safely, whatever the user picked."""

from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image, ImageOps

PIXELS = 160_000_000  # largest picture that is opened: a sheet scanned at 600 dpi, a phone photo
TOO_LARGE = "Görsel en fazla 160 milyon piksel olabilir."
_HEAVY = 40_000_000  # above this a JPEG is decoded smaller at once, to save memory


def read_image(path, max_side):
    """Decode a bounded local raster, flatten transparency and honour orientation."""
    if not isinstance(path, (str, Path, BytesIO)):
        raise ValueError("PNG veya JPEG dosyası seçin.")
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as source:
            if source.width * source.height > PIXELS:
                raise ValueError(TOO_LARGE)
            scale = min(1.0, max_side / max(source.size))
            if min(source.size) * scale < 32 or min(source.size) < 64:
                raise ValueError("Daha yüksek çözünürlüklü bir plan seçin.")
            size = tuple(max(1, round(v * scale)) for v in source.size)
            if source.width * source.height > _HEAVY:
                source.draft(None, size)
            image = ImageOps.exif_transpose(source)
            if scale < 1:
                # Pillow drops thin lines of a picture with two colours or a palette.
                if image.mode == "1":
                    image = image.convert("L")
                elif image.mode == "P":
                    image = image.convert("RGBA" if "transparency" in image.info else "RGB")
                if (image.width > image.height) != (size[0] > size[1]):
                    size = size[::-1]  # the camera was held upright
                image = image.resize(size, Image.Resampling.LANCZOS)
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", image.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            return image, scale
    except (OSError, SyntaxError, StructError, EOFError, Image.DecompressionBombError) as exc:
        raise ValueError("Plan okunamadı. Geçerli bir PNG veya JPEG dosyası seçin.") from exc
