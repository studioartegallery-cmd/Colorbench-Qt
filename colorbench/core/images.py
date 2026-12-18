# rev 1.2
"""
colorbench/core/images.py

Safe image opening limits. Pillow raises DecompressionBombError -- which is
neither ValueError nor OSError -- for images above twice MAX_IMAGE_PIXELS and
only warns between one and two times that. Handlers that caught only
(ValueError, OSError) turned a huge or hostile image into a 500 error and left
a staged temp file behind. configure_pillow() sets the cap and IMAGE_ERRORS
names everything a caller must catch.

rev 1.1: the cap no longer depends on warning filters (which a test runner or
host application can reorder): MAX_IMAGE_PIXELS is set to half the real limit,
so Pillow's hard error is the 130-megapixel limit and the warning band
(65-130 MP, e.g. a 100 MP medium-format photo) just loads.

rev 1.2: to_srgb() (moved from app.py, step 4m): the ICC-aware conversion every image path uses.
"""
import io

from PIL import Image, ImageCms

# Images above this many pixels are rejected (Pillow's hard limit is 2x its
# MAX_IMAGE_PIXELS setting): 130 megapixels, well above any camera
# photograph and far below what could exhaust memory.
HARD_LIMIT_PIXELS = 130_000_000

# The largest upload accepted over HTTP (uncompressed 16-bit TIFFs are big).
MAX_UPLOAD_BYTES = 512 * 1024 * 1024

IMAGE_ERRORS = (ValueError, OSError, Image.DecompressionBombError)


def configure_pillow():
    """Make Pillow raise DecompressionBombError above HARD_LIMIT_PIXELS."""
    Image.MAX_IMAGE_PIXELS = HARD_LIMIT_PIXELS // 2


# The sRGB profile, and its bytes for tagging the images the app writes.
SRGB_PROFILE = ImageCms.createProfile("sRGB")
SRGB_ICC_BYTES = ImageCms.ImageCmsProfile(SRGB_PROFILE).tobytes()


def to_srgb(img):
    """The image converted to genuine sRGB, in RGB mode. Pillow does not look at an embedded
    color profile on its own: convert("RGB") would reinterpret a Display-P3 photo's numbers as
    sRGB. With an embedded profile this applies a real transform to sRGB; with none the photo is
    taken as sRGB; a profile that cannot be parsed is skipped (and reported) rather than failing."""
    icc_bytes = img.info.get("icc_profile")
    if not icc_bytes:
        return img.convert("RGB")
    try:
        input_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        return ImageCms.profileToProfile(img, input_profile, SRGB_PROFILE, outputMode="RGB")
    except Exception as exc:
        print(f"[icc] couldn't read this photo's color profile, treating it as sRGB instead: {exc}")
        return img.convert("RGB")
