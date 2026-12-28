import hashlib
import json
import logging
import os
import shutil
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

import certifi

from exceptions import UpdaterError
from version import GITHUB_REPO, VERSION

_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _parse_version(value):
    value = str(value).strip().lstrip("vV")
    parts = []
    for part in value.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def check_for_update(timeout=5):
    """Return update metadata from GitHub Releases."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "HeatExchangerCalc-Updater",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_SSL_CONTEXT) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "update_available": False,
                "message": "Henüz yayınlanmış bir GitHub release bulunamadı.",
            }
        return {"ok": False, "update_available": False, "message": f"Güncelleme kontrolü başarısız: HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "update_available": False, "message": f"Güncelleme kontrolü başarısız: {exc}"}

    latest = payload.get("tag_name", "").lstrip("v")
    release_url = payload.get("html_url", f"https://github.com/{GITHUB_REPO}/releases")
    assets = [
        {
            "name": asset.get("name", ""),
            "download_url": asset.get("browser_download_url", ""),
            "size": asset.get("size", 0),
            "digest": asset.get("digest") or "",
        }
        for asset in payload.get("assets", [])
    ]
    update_available = bool(latest) and _parse_version(latest) > _parse_version(VERSION)
    return {
        "ok": True,
        "update_available": update_available,
        "current_version": VERSION,
        "latest_version": latest or "-",
        "release_url": release_url,
        "assets": assets,
        "message": (f"Yeni sürüm bulundu: v{latest}" if update_available else f"Program güncel: v{VERSION}"),
    }


def open_release_page(url=None):
    webbrowser.open(url or f"https://github.com/{GITHUB_REPO}/releases/latest")


def select_release_asset(update_info, app_kind="desktop", platform_name=None):
    assets = update_info.get("assets", []) if update_info else []
    needle = "desktop" if app_kind == "desktop" else "web"
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        exts = (".exe", ".zip")
    elif plat == "darwin":
        exts = (".dmg", ".zip")
    else:
        exts = (".zip", ".dmg", ".exe")
    for ext in exts:
        for asset in assets:
            name = asset.get("name", "").lower()
            if needle in name and name.endswith(ext):
                return asset
    for ext in exts:
        for asset in assets:
            if asset.get("name", "").lower().endswith(ext):
                return asset
    return None


def _validate_download_url(url: str) -> None:
    parsed = urllib.parse.urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        raise UpdaterError("Güvenli olmayan indirme adresi reddedildi (yalnızca HTTPS).")
    if host == "github.com":
        import posixpath

        norm_path = posixpath.normpath(urllib.parse.unquote(parsed.path))
        if not norm_path.startswith(f"/{GITHUB_REPO}/releases/"):
            raise UpdaterError("İndirme adresi beklenen GitHub deposuna ait değil.")
        return
    if host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com"):
        return
    raise UpdaterError(f"Güvenilmeyen indirme sunucusu reddedildi: {host}")


def _validate_asset_name(name: str) -> str:
    text = str(name or "")
    if not text or text in (".", "..") or "/" in text or "\\" in text or os.path.basename(text) != text:
        raise UpdaterError("Geçersiz release dosya adı reddedildi.")
    return text


def default_download_dir():
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    return downloads if os.path.isdir(downloads) else os.path.expanduser("~")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_download(request, timeout=30, context=_SSL_CONTEXT):
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context),
        _SafeRedirectHandler(),
    )
    return opener.open(request, timeout=timeout)


def download_release_asset(update_info, target_dir, app_kind="desktop", timeout=30):
    asset = select_release_asset(update_info, app_kind=app_kind)
    if not asset:
        raise UpdaterError("İndirilecek uygun release paketi bulunamadı.")
    if not target_dir:
        raise UpdaterError("İndirme klasörü seçilmedi.")
    url = asset.get("download_url")
    if not url:
        raise UpdaterError("Release asset indirme bağlantısı bulunamadı.")
    _validate_download_url(url)
    asset_name = _validate_asset_name(asset.get("name", ""))

    os.makedirs(target_dir, exist_ok=True)
    real_dir = os.path.realpath(target_dir)
    target_path = os.path.join(real_dir, asset_name)
    if os.path.commonpath([real_dir, os.path.realpath(target_path)]) != real_dir:
        raise UpdaterError("Dosya yolu hedef klasörün dışına çıkıyor.")
    part_path = target_path + ".part"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "HeatExchangerCalc-Updater"},
    )
    try:
        with (
            _open_download(request, timeout=timeout, context=_SSL_CONTEXT) as response,
            open(part_path, "wb") as output,
        ):
            shutil.copyfileobj(response, output, length=1024 * 1024)
        digest = asset.get("digest") or ""
        sha256_verified = False
        if digest.startswith("sha256:"):
            expected_hash = digest.split(":", 1)[1].lower()
            sha256 = hashlib.sha256()
            with open(part_path, "rb") as downloaded:
                for chunk in iter(lambda: downloaded.read(1024 * 1024), b""):
                    sha256.update(chunk)
            actual_hash = sha256.hexdigest().lower()
            if actual_hash != expected_hash:
                raise UpdaterError("İndirilen dosyanın SHA256 doğrulaması başarısız oldu.")
            sha256_verified = True
        else:
            logging.getLogger(__name__).warning("Release asset '%s' SHA256 özeti olmadan indirildi.", asset_name)
        os.replace(part_path, target_path)
    except Exception:
        if os.path.exists(part_path):
            os.remove(part_path)
        raise
    return {
        "path": target_path,
        "name": asset_name,
        "size": os.path.getsize(target_path),
        "digest": digest,
        "sha256_verified": sha256_verified,
    }
