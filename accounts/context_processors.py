from django.conf import settings


def _asset_ver():
    try:
        return int((settings.BASE_DIR / "static" / "css" / "app.css").stat().st_mtime)
    except OSError:
        return 1


def qlcv(request):
    return {
        "ORG_NAME": settings.QLCV["ORG_NAME"],
        "ASSET_VER": _asset_ver(),
    }
