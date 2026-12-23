"""Map engine outputs to the browser response."""
from pathlib import Path
from PIL import Image
from motion.auto_rig import build

def analyze_upload(raw,*,estimate=None):
    """Return inline artifacts only. Never publish private inputs to /media."""
    import base64
    import io
    import tempfile
    with Image.open(io.BytesIO(raw)) as image, tempfile.TemporaryDirectory() as tmp:
        if image.width*image.height>16_000_000 or image.format not in ("JPEG","PNG","WEBP"):
            raise ValueError("请使用 1600 万像素以内的 PNG、JPEG 或 WebP")
        out=Path(tmp)/"analysis"
        info=build(image,out,estimate=estimate) if estimate else build(image,out)
        for file,mime in [("pins.png","image/png"),("rig.json","application/json"),("preview.mp4","video/mp4")]:
            if (out/file).exists():
                info[file]="data:"+mime+";base64,"+base64.b64encode((out/file).read_bytes()).decode()
        return info
