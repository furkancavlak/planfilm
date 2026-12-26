"""Open a drawing safely, whatever the user picked."""

from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image, ImageOps


def read_image(path, max_side):
    """Decode a bounded local raster, flatten transparency and honour orientation."""
    if not isinstance(path, (str, Path, BytesIO)):
        raise ValueError("PNG veya JPEG dosyası seçin.")
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as source:
            if source.width * source.height > 40_000_000:
                raise ValueError("Görsel en fazla 40 milyon piksel olabilir.")
            scale = min(1.0, max_side / max(source.size))
            if min(source.size) * scale < 32 or min(source.size) < 64:
                raise ValueError("Daha yüksek çözünürlüklü bir plan seçin.")
            image = ImageOps.exif_transpose(source)
            if scale < 1:
                image = image.resize(
                    tuple(max(1, round(v * scale)) for v in image.size), Image.Resampling.LANCZOS
                )
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", image.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            return image, scale
    except (OSError, SyntaxError, StructError, EOFError, Image.DecompressionBombError) as exc:
        raise ValueError("Plan okunamadı. Geçerli bir PNG veya JPEG dosyası seçin.") from exc
