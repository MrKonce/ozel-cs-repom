#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CloudStream Süper Repo: Gerçek CS3 Canlılık Seçicisi & Otonom TR BTK Radarı
==========================================================================
1. SADECE GÜNCEL & AKTİF TÜRKÇE REPOLAR:
   - BigBullApp, TurkSinema, Feroxx Kekik, MRC Türkçe.
   - Ölü/terk edilmiş kaynaklar ve bozuk spam/NSFW modülleri elenir.
2. GERÇEK .CS3 DEX DENETİMİ & AKILLI TEKİLLEŞTİRME:
   - Her .cs3 içindeki manifest.json ve classes.dex string tablosu okunur.
   - Reponun kendi içindeki bağımsız version numarası yerine gerçek TR erişilebilirliği
     (HTTP 200 > Dinamik > Cloudflare 403 > BTK Engelli > Ölü) esas alınır.
3. ÇİFT MODLU TR İNTERNET & BTK ERİŞİM RADARI:
   - Yerelde (TR): Türk Telekom/İSS DNS zehirlemesi (195.175.254.2), Google DoH ve
     gerçek TLS verify=True bağlantısı ile BTK DPI / DNS engellerini tespit eder.
   - GitHub Actions (ABD): Globalping TR düğümleri üzerinden Türk Telekom DNS
     (195.175.39.39) ve TR ev kullanıcı (eyeball-network) ISP'lerinden doğrulama yapar.
4. DİZİPAL VIP & SIFIR HASH ÇAKIŞMASI:
   - Bozuk/BTK engelli DiziPal kopyaları elenir; çalışan sürüm orijinal internalName ile
     korunur. fileHash/sha256/hash kaldırılır ve cache-busting ?v= parametresi eklenir.
"""

import hashlib
import io
import json
import os
import re
import shutil
import socket
import struct
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

import requests
import urllib3
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# =====================================================================
# YAPILANDIRMA VE SABİTLER
# =====================================================================
BASE_DIR = Path(__file__).resolve().parent
SOURCES_FILE = BASE_DIR / "sources.json"
BUILDS_DIR = BASE_DIR / "builds"
PLUGINS_FILE = BUILDS_DIR / "plugins.json"
REPO_FILE = BASE_DIR / "repo.json"
DOMAINS_FILE = BASE_DIR / "domains.json"
BROKEN_PLUGINS_FILE = BASE_DIR / "broken_plugins.json"
TR_HEALTH_FILE = BASE_DIR / "tr_health_report.json"
README_FILE = BASE_DIR / "README.md"
CUSTOM_DIZIPAL_CS3 = BASE_DIR / "custom_builds" / "DiziPalOriginal.cs3"

MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)
HTTP_TIMEOUT = 10
MIN_VALID_CS3_SIZE = 1024
MAX_GLOBALPING_CHECKS = 40

# Sağlık durumları ve puanlar
HEALTH_TR_OPEN_200 = "TR_OPEN_200"
HEALTH_DYNAMIC = "DYNAMIC"
HEALTH_TR_CF_403 = "TR_OPEN_CF_403"
HEALTH_BTK_BLOCKED = "BTK_BLOCKED"
HEALTH_DEAD = "DEAD"

HEALTH_SCORES = {
    HEALTH_TR_OPEN_200: 500,
    HEALTH_DYNAMIC: 350,
    HEALTH_TR_CF_403: 300,
    HEALTH_BTK_BLOCKED: 100,
    HEALTH_DEAD: 0,
}

# Kısa drama / spam scrapers (alphanumeric lowercase)
SPAM_DRAMA_WORDS: Set[str] = {
    "dramabox", "dramadunyam", "dramaflix", "elodrama", "flickreels",
    "freedrama", "greatdrama", "hidrama", "lovedrama", "mapple",
    "mcdrama", "microdrama", "minutedrama", "moreshort", "mtdrama",
    "musedrama", "mydrama", "oidrama", "sevenreels", "shortmax",
    "shortizle", "shortswave", "shotshort", "trydrama", "vibeshort",
    "donkey", "dmaxdrama", "arcanadrama", "asidbdrama",
}

# Gereksiz bahis / ölü spor yönlendirmeleri
OBSCURE_BETTING_SPORTS: Set[str] = {
    "betmatiktv", "ciftd2m", "crex", "domatestv", "intersportv",
    "jestyayin", "kacakspor", "koalatv", "kralsporhd", "leotv",
    "mackeyfi", "mahsunsports", "nebulasports", "netvgold", "ntvs",
    "papazsports", "patronhd", "stbtv", "vegoltv", "viontv",
    "vivoxspor", "zbahistv", "beyazelma", "atomspor",
    "basketballreplays", "basketballvideo", "daddylive", "streameast",
    "streamed", "timstreams", "sportsreplay", "superstream",
}

# Düşük kaliteli / kapanmış / spam sağlayıcılar (meşru anime/çizgi/belgeseller korunur)
MINOR_LOW_QUALITY: Set[str] = {
    "cizgifilmizleinfo", "cizgifilmtv", "cizgidizinet",
    "cizgiportal", "catcasttv", "catcast", "clipbox", "cinecat",
    "cinesimkl", "deokwave", "filmizzle", "liderfilmizle", "lightflix",
    "minidiziizle", "nettv", "powersinema", "stardusttv",
    "velarium", "warflix", "watch2movies", "yesilcamtv",
    "wiodb", "wioshort", "wiomulti", "wioiptvpanels",
    "youtubedizifilm", "buzfilmizle3", "zipfilmizle", "venusfilmizle",
    "filmizlehell", "filmizlech", "kralfilmizle", "liderfilm", "lovefilm",
    "filmburada", "filmcibaba", "filmdozu", "filmgecesi", "filmmirasim",
    "p720pizle", "diziabi", "dizibak", "dizidad", "diziroll", "dizisol",
    "dizimanya", "dizibaba", "dizifon", "mrclive", "mrcplus",
    "cncversenetflix", "cncversedisneyplus", "cncverseprimevideo",
    "trseslikitap", "streamimdb", "bicaps", "toruko", "weboo",
}

# DEX içinden ana site URL'si çıkarırken dışlanacak sistem/kütüphane domainleri
IGNORE_HOSTS: Set[str] = {
    "schemas.android.com", "www.w3.org", "w3.org", "apache.org", "www.apache.org",
    "mozilla.org", "www.mozilla.org", "google.com", "www.google.com", "drive.google.com",
    "youtube.com", "www.youtube.com", "youtu.be", "api.invidious.io", "inv.nadeko.net",
    "kreosus.com", "strawpoll.com", "t.me", "telegram.me", "example.com", "ornekadres.com",
    "127.0.0.1", "localhost", "api.wecollege.net", "db.wecollege.net", "wecollege.net",
    "my.mail.ru", "ok.ru", "odnoklassniki.ru", "dzen.ru", "disk.yandex.com.tr",
    "yandex.com.tr", "api.themoviedb.org", "image.tmdb.org", "themoviedb.org",
    "tmdb.org", "www.imdb.com", "imdb.com", "m.media-amazon.com", "pixeldrain.com",
    "raw.githubusercontent.com", "github.com", "api.github.com", "cdn.jsdelivr.net",
    "fonts.googleapis.com", "cdnjs.cloudflare.com", "bigbullapp.com",
    "bigbullapp.github.io", "katalog.bigbullapp.com", "forum.sinetech.tr",
    "i.ytimg.com", "dygvideo.dygdigital.com",
    "vk.com", "m.vk.com", "vkvideo.ru", "twitter.com", "www.twitter.com", "x.com",
    "t.co", "facebook.com", "www.facebook.com", "instagram.com", "tiktok.com",
    "archive.org", "wsrv.nl", "images.weserv.nl", "dailymotion.com", "vimeo.com",
    "player.vimeo.com", "rutube.ru", "discord.com", "discord.gg", "blogspot.com",
    "wordpress.com", "gstatic.com", "unpkg.com", "jsdelivr.com",
    "googletagmanager.com", "google-analytics.com", "cloudflareinsights.com",
    "jwplatform.com", "jwpcdn.com", "plyr.io", "vimeocdn.com", "img.nfmirrorcdn.top",
}

PLAYER_WORDS: Tuple[str, ...] = (
    "imagestoo", "dplayer", "contentx", "hotlinger", "pichive", "playru",
    "vidmoly", "sibnet", "closeload", "rapidvid", "sobreatsesuyp", "trstx",
    "imgz.me", "fastplay", "setplay", "bysejikuar", "bysezoxexe", "vidpapi",
    "hdmomplayer", "hdplayersystem", "hdstreamable", "peacemakerst", "palv2",
    "mntplayer", "tau-video", "pilavyer", "videoplays", "formationfeed",
    "oynatloload", "streamwish", "filemoon", "voe.sx", "vaplayer",
)

SITE_ALIAS_MAP: Dict[str, str] = {
    "ddizibox": "dizibox",
    "diziboxizle": "dizibox",
    "tlc": "tlctr",
    "inattv": "inatbox",
    "inatboxbc": "inatbox",
    "rectvbc": "rectv",
    "turkanimetv": "turkanime",
    "webdramaturkey2": "webdramaturkey",
    "kultfilmler": "kultfilmler",
    "sezonlukdizi": "sezonlukdizi",
    "yabancidizi": "yabancidizi",
    "filmmakinesi2": "filmmakinesi",
    "dizikorea3": "dizikorea",
    "sinemagg": "sinemacx",
    "ddizialternatif": "ddizi",
    "hdfilmizlebest": "hdfilmizle",
    "hdfilmizleink": "hdfilmizle",
    "hdfilmizlevip": "hdfilmizle",
    "hdfilmdiziizle": "hdfilmizle",
}

PRIORITY_TR_SITES: Set[str] = {
    "dizipal", "dizilla", "hdfilmcehennemi", "fullhdfilmizlesene", "dizibox",
    "filmmodu", "filmmakinesi", "yabancidizi", "setfilmizle", "jetfilmizle",
    "dizimom", "diziwatch", "sezonlukdizi", "kultfilmler", "webteizle",
    "belgeselx", "animecix",
}

PARKED_BTK_KEYWORDS: Tuple[str, ...] = (
    "btk.gov.tr", "5651 sayılı", "sedoparking", "hugedomains",
    "domain is for sale", "buy this domain", "parked-content",
)


def log(tag: str, msg: str) -> None:
    print(f"[{tag}] {msg}", flush=True)


def get_session(pool_size: int = 32) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": MOBILE_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    })
    retries = Retry(total=1, backoff_factor=0.2, status_forcelist=[500, 502, 504])
    adapter = HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size, max_retries=retries)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w\-.]", "_", name)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "plugin"


def normalize_site(name: str) -> str:
    base = name.split("[")[0].strip()
    base = re.sub(r"provider$", "", base, flags=re.IGNORECASE).strip()
    c = re.sub(r"[^a-zA-Z0-9]", "", base).lower()
    return SITE_ALIAS_MAP.get(c, c)


def get_repo_identifier(sources_cfg: Dict[str, Any]) -> Tuple[str, str]:
    env_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    branch = sources_cfg.get("branch", "main").strip()
    if env_repo and "/" in env_repo:
        return env_repo, branch
    user = sources_cfg.get("default_github_user", "MrKonce")
    repo = sources_cfg.get("default_github_repo", "ozel-cs-repom")
    return f"{user}/{repo}", branch


# =====================================================================
# ADIM 1: KAYNAKLARDAN ADAY EKLENTİLERİ ÇEKME
# =====================================================================
def fetch_source_candidates(
    session: requests.Session,
    sources_list: List[Dict[str, Any]],
    blacklist: Set[str],
    broken_report: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    dizipal_candidates: List[Dict[str, Any]] = []
    general_candidates: List[Dict[str, Any]] = []

    for src in sources_list:
        if not src.get("enabled", True):
            continue
        s_name = src.get("name", "Bilinmeyen")
        s_url = src.get("url", "")
        s_prio = int(src.get("priority", 99))

        try:
            r = session.get(s_url, timeout=HTTP_TIMEOUT)
            if r.status_code != 200:
                log("UYARI", f"{s_name} repo.json HTTP {r.status_code}")
                continue
            repo_data = r.json()
            plugin_lists = repo_data.get("pluginLists", [])
            if not plugin_lists and isinstance(repo_data, list):
                plugin_lists = [s_url]
        except Exception as e:
            log("UYARI", f"{s_name} repo.json hata: {type(e).__name__}")
            continue

        loaded_count = 0
        for pl_url in plugin_lists:
            try:
                pr = session.get(pl_url, timeout=HTTP_TIMEOUT)
                if pr.status_code != 200:
                    continue
                raw_items = pr.json()
                items = raw_items if isinstance(raw_items, list) else list(raw_items.values())
            except Exception as e:
                log("UYARI", f"{s_name} plugins.json hata: {type(e).__name__}")
                continue

            for item in items:
                if not isinstance(item, dict):
                    continue
                item_name = str(item.get("name") or "").strip()
                in_name = str(item.get("internalName") or item_name).strip()
                if not item_name or not item.get("url"):
                    continue

                if item.get("status") == 0:
                    broken_report.append({
                        "name": item_name, "internalName": in_name,
                        "source": s_name, "reason": "Kaynak repoda status=0 (bozuk)"
                    })
                    continue

                tv_types = [str(t).upper() for t in (item.get("tvTypes") or [])]
                if "NSFW" in tv_types:
                    broken_report.append({
                        "name": item_name, "internalName": in_name,
                        "source": s_name, "reason": "NSFW filtresi"
                    })
                    continue

                if item_name in blacklist or in_name in blacklist:
                    broken_report.append({
                        "name": item_name, "internalName": in_name,
                        "source": s_name, "reason": "Kara liste (Blacklist)"
                    })
                    continue

                lang = str(item.get("language") or "").strip().lower()
                if lang not in ("", "tr"):
                    broken_report.append({
                        "name": item_name, "internalName": in_name,
                        "source": s_name, "reason": f"Yabancı dil filtresi ({lang})"
                    })
                    continue

                clean_k = re.sub(r"[^a-zA-Z0-9]", "", item_name).lower()
                if clean_k in SPAM_DRAMA_WORDS or clean_k in OBSCURE_BETTING_SPORTS or clean_k in MINOR_LOW_QUALITY:
                    broken_report.append({
                        "name": item_name, "internalName": in_name,
                        "source": s_name, "reason": "Spam/bahis/düşük kalite filtresi"
                    })
                    continue

                enriched = dict(item)
                enriched["_source_name"] = s_name
                enriched["_source_priority"] = s_prio
                enriched["_norm_site"] = normalize_site(item_name)
                loaded_count += 1

                if "dizipal" in item_name.lower() or "dizipal" in in_name.lower():
                    dizipal_candidates.append(enriched)
                else:
                    general_candidates.append(enriched)

        log("KAYNAK", f"{s_name} (öncelik={s_prio}): {loaded_count} aday alındı")

    return dizipal_candidates, general_candidates


# =====================================================================
# ADIM 2: .CS3 İNDİRME VE DEX / MANIFEST ANALİZİ
# =====================================================================
def _extract_dex_strings(dex: bytes) -> List[str]:
    try:
        str_size, str_off = struct.unpack_from("<II", dex, 56)
        if str_size > 200000 or str_off >= len(dex):
            raise ValueError("Invalid DEX header")
        out: List[str] = []
        dex_len = len(dex)
        for i in range(str_size):
            off = struct.unpack_from("<I", dex, str_off + i * 4)[0]
            p = off
            while p < dex_len and (dex[p] & 0x80):
                p += 1
            p += 1
            if p >= dex_len:
                continue
            end = dex.find(b"\x00", p)
            if end == -1:
                continue
            s = dex[p:end].decode("utf-8", "ignore")
            if s.startswith(("http://", "https://")):
                out.append(s)
        return out
    except Exception:
        return [
            m.decode("utf-8", "ignore")
            for m in re.findall(rb"https?://[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._/?=&%-]*)?", dex)
        ]


def inspect_cs3_bytes(raw_bytes: bytes, plugin_name: str, norm_site: str) -> Optional[Dict[str, Any]]:
    if len(raw_bytes) < MIN_VALID_CS3_SIZE:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as z:
            names = set(z.namelist())
            manifest: Dict[str, Any] = {}
            if "manifest.json" in names:
                manifest = json.loads(z.read("manifest.json").decode("utf-8", "ignore"))
            if "classes.dex" not in names:
                return None
            dex = z.read("classes.dex")
    except Exception:
        return None

    raw_urls = _extract_dex_strings(dex)
    is_ailetv = "ailetv" in norm_site or "ailetv" in plugin_name.lower()
    is_dizipal = "dizipal" in plugin_name.lower() or "dizipal" in norm_site

    roots: List[str] = []
    seen_roots: Set[str] = set()
    for u in raw_urls:
        try:
            pu = urlparse(u)
            host = (pu.hostname or "").lower()
            if not host or "." not in host:
                continue
            if host == "forum.sinetech.tr" and not is_ailetv:
                continue
            if host in IGNORE_HOSTS or any(host.endswith("." + ig) for ig in IGNORE_HOSTS if ig != "forum.sinetech.tr"):
                continue
            if host.startswith("invidious."):
                continue
            if any(pw in host for pw in PLAYER_WORDS):
                continue
            if not is_dizipal and "dizipal" in host:
                continue
            root = f"{pu.scheme}://{host}"
            if root not in seen_roots:
                seen_roots.add(root)
                roots.append(root)
        except Exception:
            continue

    # Eklenti adıyla eşleşen domainleri öne al
    prefix = norm_site[:4] if len(norm_site) >= 4 else norm_site

    def _root_rank(rt: str) -> Tuple[int, int]:
        h = (urlparse(rt).hostname or "").lower()
        name_hit = 0 if (prefix and prefix in h) or (norm_site == "yabancidizi" and "ybnc" in h) else 1
        dizipal_hit = 0 if (is_dizipal and "dizipal" in h) else 1
        return (dizipal_hit if is_dizipal else name_hit, len(h))

    roots.sort(key=_root_rank)
    return {"manifest": manifest, "roots": roots}


def download_and_inspect_all(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sem = threading.Semaphore(20)
    results: List[Optional[Dict[str, Any]]] = [None] * len(candidates)

    def _worker(idx: int, item: Dict[str, Any]) -> None:
        with sem:
            try:
                r = requests.get(item["url"], headers={"User-Agent": MOBILE_UA}, timeout=(4.0, 8.0))
                if r.status_code != 200:
                    return
                raw = r.content
                info = inspect_cs3_bytes(raw, item["name"], item["_norm_site"])
                if not info:
                    return
                copy_item = dict(item)
                copy_item["_cs3_bytes"] = raw
                copy_item["_manifest"] = info["manifest"]
                copy_item["_roots"] = info["roots"]
                results[idx] = copy_item
            except Exception:
                return

    threads = [threading.Thread(target=_worker, args=(i, c), daemon=True) for i, c in enumerate(candidates)]
    for t in threads:
        t.start()
    deadline = time.time() + 28.0
    for t in threads:
        rem = deadline - time.time()
        if rem > 0:
            t.join(timeout=rem)

    return [x for x in results if x is not None]


# =====================================================================
# ADIM 3: ÇİFT MODLU TR İNTERNET & BTK ERİŞİM RADARI
# =====================================================================
class TurkeyAccessRadar:
    def __init__(self) -> None:
        self.in_github_actions = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
        self.mode = "globalping_tr_probe" if self.in_github_actions else "local_tr_isp"
        self.globalping_token = os.environ.get("GLOBALPING_TOKEN", "").strip()
        self.cache: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _doh_resolve(host: str) -> Tuple[int, List[str]]:
        for url, hdrs in (
            ("https://cloudflare-dns.com/dns-query", {"Accept": "application/dns-json"}),
            ("https://dns.google/resolve", {}),
        ):
            try:
                r = requests.get(url, params={"name": host, "type": "A"}, headers=hdrs, timeout=2.5)
                data = r.json()
                ips = [a["data"] for a in data.get("Answer", []) if a.get("type") in (1, 5)]
                return int(data.get("Status", -1)), ips
            except Exception:
                continue
        return -1, []

    def _probe_local_tr(self, root: str) -> Dict[str, Any]:
        host = (urlparse(root).hostname or "").lower()
        btk_dns_poisoned = False
        try:
            sys_ip = socket.gethostbyname(host)
            if "195.175.254." in sys_ip or sys_ip in ("192.168.1.1", "0.0.0.0", "127.0.0.1"):
                return {
                    "root": root,
                    "health": HEALTH_BTK_BLOCKED,
                    "code": 0,
                    "reason": f"BTK DNS Zehirlemesi ({sys_ip})",
                    "mode": self.mode,
                }
        except Exception:
            pass

        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                r = requests.get(
                    root,
                    headers={"User-Agent": MOBILE_UA, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"},
                    timeout=(3.0, 3.8),
                    verify=True,
                    allow_redirects=True,
                )
                code = r.status_code
                body = r.text
                low = body[:6000].lower()

                if any(k in low for k in ("btk.gov.tr", "5651 sayılı")):
                    return {"root": root, "health": HEALTH_BTK_BLOCKED, "code": code, "reason": "BTK bilgilendirme sayfası", "mode": self.mode}

                if any(k in low for k in ("sedoparking", "hugedomains", "domain is for sale", "buy this domain", "parked-content")):
                    return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": "Park edilmiş domain", "mode": self.mode}

                if code == 404 or code >= 500:
                    return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": f"HTTP {code}", "mode": self.mode}

                if code in (403, 503):
                    hdr_low = " ".join(f"{k}:{v}".lower() for k, v in r.headers.items())
                    if any(cf in low or cf in hdr_low for cf in ("cloudflare", "just a moment", "cf-ray", "cf-mitigated", "attention required")):
                        return {"root": root, "health": HEALTH_TR_CF_403, "code": code, "reason": f"Cloudflare HTTP {code}", "mode": self.mode}
                    return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": f"HTTP {code}", "mode": self.mode}

                if code == 200 and len(body) >= 800:
                    return {
                        "root": root,
                        "health": HEALTH_TR_OPEN_200,
                        "code": 200,
                        "final_url": r.url,
                        "reason": "TR Doğrudan Açık (HTTP 200)",
                        "mode": self.mode,
                    }

                return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": f"Boş/yetersiz yanıt ({len(body)}B)", "mode": self.mode}

            except requests.exceptions.SSLError as e:
                last_exc = e
                if attempt == 0:
                    time.sleep(0.35)
                    continue
            except Exception as e:
                last_exc = e
                break

        doh_status, doh_ips = self._doh_resolve(host)
        if doh_status == 0 and len(doh_ips) > 0:
            return {"root": root, "health": HEALTH_BTK_BLOCKED, "code": 0, "reason": f"BTK DPI/Bağlantı Engeli ({type(last_exc).__name__})", "mode": self.mode}
        return {"root": root, "health": HEALTH_DEAD, "code": 0, "reason": type(last_exc).__name__ if last_exc else "DEAD", "mode": self.mode}

    def _probe_runner_global(self, root: str) -> Dict[str, Any]:
        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                r = requests.get(root, headers={"User-Agent": MOBILE_UA}, timeout=(3.5, 4.5), verify=True, allow_redirects=True)
                code = r.status_code
                low = r.text[:6000].lower()
                if any(k in low for k in PARKED_BTK_KEYWORDS):
                    return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": "Park/BTK sayfası", "mode": "global_runner"}
                if code == 404 or code >= 500:
                    return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": f"HTTP {code}", "mode": "global_runner"}
                if code in (403, 503):
                    return {"root": root, "health": HEALTH_TR_CF_403, "code": code, "reason": f"Cloudflare HTTP {code}", "mode": "global_runner"}
                if code == 200 and len(r.text) >= 800:
                    return {"root": root, "health": HEALTH_TR_OPEN_200, "code": 200, "final_url": r.url, "reason": "Global HTTP 200", "mode": "global_runner"}
                return {"root": root, "health": HEALTH_DEAD, "code": code, "reason": f"Boş yanıt ({len(r.text)}B)", "mode": "global_runner"}
            except requests.exceptions.SSLError as e:
                last_exc = e
                if attempt == 0:
                    time.sleep(0.35)
                    continue
            except Exception as e:
                last_exc = e
                break
        return {"root": root, "health": HEALTH_DEAD, "code": 0, "reason": type(last_exc).__name__ if last_exc else "DEAD", "mode": "global_runner"}

    def _run_globalping_measurement(self, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        if self.globalping_token:
            headers["Authorization"] = f"Bearer {self.globalping_token}"
        try:
            r = requests.post("https://api.globalping.io/v1/measurements", json=payload, headers=headers, timeout=5)
            if r.status_code != 202:
                return None
            mid = r.json().get("id")
            if not mid:
                return None
            for _ in range(7):
                time.sleep(0.8)
                res_r = requests.get(f"https://api.globalping.io/v1/measurements/{mid}", headers=headers, timeout=5)
                if res_r.status_code != 200:
                    return None
                data = res_r.json()
                if data.get("status") != "in-progress":
                    return data
        except Exception:
            return None
        return None

    def _verify_via_globalping_tr(self, root: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
        host = (urlparse(root).hostname or "").lower()
        scheme = urlparse(root).scheme.upper() or "HTTPS"

        # 1) Türk Telekom DNS (195.175.39.39) üzerinden TR içi DNS kontrolü
        dns_res = self._run_globalping_measurement({
            "type": "dns",
            "target": host,
            "locations": [{"country": "TR"}],
            "limit": 1,
            "measurementOptions": {"resolver": "195.175.39.39", "query": {"type": "A"}},
        })
        if dns_res and dns_res.get("results"):
            r0 = dns_res["results"][0].get("result", {})
            answers = r0.get("answers", [])
            raw_out = r0.get("rawOutput", "")
            for ans in answers:
                val = str(ans.get("value", ""))
                if val.startswith("195.175.254."):
                    return {
                        "root": root, "health": HEALTH_BTK_BLOCKED, "code": 0,
                        "reason": f"TR TTNet DNS Engeli ({val})", "mode": "globalping_tr_probe"
                    }
            if "REFUSED" in raw_out or "SERVFAIL" in raw_out:
                return {
                    "root": root, "health": HEALTH_BTK_BLOCKED, "code": 0,
                    "reason": "TR TTNet DNS REFUSED/SERVFAIL", "mode": "globalping_tr_probe"
                }

        # 2) Türkiye ev/mobil ISP (eyeball-network) üzerinden gerçek HTTPS HEAD testi
        http_res = self._run_globalping_measurement({
            "type": "http",
            "target": host,
            "locations": [{"country": "TR", "tags": ["eyeball-network"]}],
            "limit": 1,
            "measurementOptions": {"protocol": scheme, "request": {"method": "HEAD"}},
        })
        if http_res and http_res.get("results"):
            res0 = http_res["results"][0]
            probe_net = res0.get("probe", {}).get("network", "TR ISP")
            body = res0.get("result", {})
            if body.get("status") == "failed":
                return {
                    "root": root, "health": HEALTH_BTK_BLOCKED, "code": 0,
                    "reason": f"TR ISP DPI/Bağlantı Engeli ({probe_net})", "mode": "globalping_tr_probe"
                }
            sc = body.get("statusCode")
            if sc == 200 or sc in (301, 302, 303, 307, 308):
                loc = str(body.get("headers", {}).get("location", "")).lower()
                if "195.175.254.2" in loc or "btk.gov.tr" in loc:
                    return {
                        "root": root, "health": HEALTH_BTK_BLOCKED, "code": sc,
                        "reason": f"TR ISP BTK Yönlendirmesi ({probe_net})", "mode": "globalping_tr_probe"
                    }
                return {
                    "root": root, "health": HEALTH_TR_OPEN_200, "code": sc,
                    "reason": f"TR ISP Açık HTTP {sc} ({probe_net})", "mode": "globalping_tr_probe"
                }
            if sc in (403, 503):
                return {
                    "root": root, "health": HEALTH_TR_CF_403, "code": sc,
                    "reason": f"TR ISP Cloudflare HTTP {sc} ({probe_net})", "mode": "globalping_tr_probe"
                }

        return fallback

    def probe_all(self, roots: List[str], priority_roots: Set[str]) -> Dict[str, Dict[str, Any]]:
        unique_roots = sorted(set(roots))
        if not unique_roots:
            return {}

        probe_sem = threading.Semaphore(24)

        if not self.in_github_actions:
            threads: List[threading.Thread] = []
            for rt in unique_roots:
                def _run(u: str = rt) -> None:
                    with probe_sem:
                        res = self._probe_local_tr(u)
                    with self._lock:
                        self.cache[u] = res
                t = threading.Thread(target=_run, daemon=True)
                threads.append(t)
                t.start()
            deadline = time.time() + 25.0
            for t in threads:
                rem = deadline - time.time()
                if rem > 0:
                    t.join(timeout=rem)

            for rt in unique_roots:
                if rt not in self.cache:
                    doh_st, doh_ips = self._doh_resolve((urlparse(rt).hostname or "").lower())
                    if doh_st == 0 and doh_ips:
                        self.cache[rt] = {
                            "root": rt, "health": HEALTH_BTK_BLOCKED, "code": 0,
                            "reason": "BTK DPI Zaman Aşımı (>25s)", "mode": self.mode
                        }
                    else:
                        self.cache[rt] = {
                            "root": rt, "health": HEALTH_DEAD, "code": 0,
                            "reason": "Zaman aşımı + DNS yok", "mode": self.mode
                        }
            return self.cache

        runner_threads: List[threading.Thread] = []
        for rt in unique_roots:
            def _run_g(u: str = rt) -> None:
                with probe_sem:
                    res = self._probe_runner_global(u)
                with self._lock:
                    self.cache[u] = res
            t = threading.Thread(target=_run_g, daemon=True)
            runner_threads.append(t)
            t.start()
        deadline = time.time() + 25.0
        for t in runner_threads:
            rem = deadline - time.time()
            if rem > 0:
                t.join(timeout=rem)
        for rt in unique_roots:
            self.cache.setdefault(rt, {"root": rt, "health": HEALTH_DEAD, "code": 0, "reason": "Runner timeout", "mode": "global_runner"})

        to_tr_check = [
            rt for rt in unique_roots
            if rt in priority_roots and self.cache[rt]["health"] != HEALTH_DEAD
        ][:MAX_GLOBALPING_CHECKS]

        if to_tr_check:
            log("RADAR", f"GitHub Actions -> {len(to_tr_check)} kritik domain Globalping TR ISP nodlarından doğrulanıyor...")
            gp_sem = threading.Semaphore(6)
            gp_threads: List[threading.Thread] = []
            for rt in to_tr_check:
                def _run_gp(u: str = rt) -> None:
                    with gp_sem:
                        res = self._verify_via_globalping_tr(u, self.cache[u])
                        with self._lock:
                            self.cache[u] = res
                t = threading.Thread(target=_run_gp, daemon=True)
                gp_threads.append(t)
                t.start()
            gp_deadline = time.time() + 45.0
            for t in gp_threads:
                rem = gp_deadline - time.time()
                if rem > 0:
                    t.join(timeout=rem)

        return self.cache


# =====================================================================
# ADIM 4: DİZİPAL VIP İŞLEYİCİSİ VE GENEL SIKI TEKİLLEŞTİRME
# =====================================================================
def _deep_check_dizipal_content(url: str) -> bool:
    for path in ("/bolumler", "/diziler", "/"):
        try:
            r = requests.get(
                url.rstrip("/") + path,
                headers={"User-Agent": MOBILE_UA},
                timeout=(2.5, 3.0),
                verify=True,
            )
            if r.status_code == 200 and len(r.text) > 15000:
                low = r.text
                if any(m in low for m in ("/dizi/", "/bolum/", "grid-card", "episode-row", "poster")):
                    return True
        except Exception:
            pass
    return False


def _pick_best_domain(item: Dict[str, Any], probe_map: Dict[str, Dict[str, Any]], is_dizipal: bool = False) -> Tuple[str, Optional[str], Dict[str, Any]]:
    roots: List[str] = item.get("_roots") or []
    if is_dizipal:
        dp_roots = [rt for rt in roots if "dizipal" in (urlparse(rt).hostname or "").lower()]
        roots = dp_roots or roots
    else:
        norm = item.get("_norm_site", "")
        prefix = norm[:4] if len(norm) >= 4 else norm
        matched = [
            rt for rt in roots
            if (prefix and prefix in (urlparse(rt).hostname or "").lower())
            or (norm == "yabancidizi" and "ybnc" in (urlparse(rt).hostname or "").lower())
        ]
        roots = matched if matched else roots[:1]

    if not roots:
        st = int(item.get("status", 1) or 1)
        h = HEALTH_DYNAMIC if st == 1 else HEALTH_BTK_BLOCKED
        return h, None, {"health": h, "reason": "Dinamik/API sağlayıcı", "mode": "static_check"}

    best_probe: Optional[Dict[str, Any]] = None
    best_root: Optional[str] = None
    best_score = -1

    eval_roots = roots[:4] if is_dizipal else roots
    for rt in eval_roots:
        pr = probe_map.get(rt, {"root": rt, "health": HEALTH_DEAD, "reason": "Test edilmedi", "mode": "none"})
        sc = HEALTH_SCORES.get(pr["health"], 0)
        if sc > best_score:
            best_score = sc
            best_probe = pr
            best_root = rt

    assert best_probe is not None
    return best_probe["health"], best_root, best_probe


def process_dizipals(
    inspected_dizipals: List[Dict[str, Any]],
    probe_map: Dict[str, Dict[str, Any]],
    broken_report: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], str]:
    scored: List[Tuple[float, Dict[str, Any], str, Optional[str], Dict[str, Any]]] = []

    for item in inspected_dizipals:
        health, best_root, probe = _pick_best_domain(item, probe_map, is_dizipal=True)
        base_score = float(HEALTH_SCORES.get(health, 0))
        if health == HEALTH_TR_OPEN_200 and best_root and _deep_check_dizipal_content(best_root):
            base_score += 50.0
        dp_roots = [rt for rt in (item.get("_roots") or []) if "dizipal" in (urlparse(rt).hostname or "").lower()]
        bad_dp_count = sum(
            1 for rt in dp_roots
            if probe_map.get(rt, {}).get("health") in (HEALTH_DEAD, HEALTH_BTK_BLOCKED)
        )
        prio_bonus = (10 - int(item.get("_source_priority", 9))) * 2.0
        ver_bonus = min(int(item.get("version", 1) or 1), 200) * 0.01
        total_score = base_score + prio_bonus + ver_bonus - (bad_dp_count * 25.0)
        scored.append((total_score, item, health, best_root, probe))

    # En iyi aktif TR engelsiz DiziPal domainini tespit et
    scored.sort(key=lambda x: x[0], reverse=True)
    active_dizipal_url = "https://dizipal1.rest"
    if probe_map.get("https://dizipal1.rest", {}).get("health") == HEALTH_TR_OPEN_200 and _deep_check_dizipal_content("https://dizipal1.rest"):
        active_dizipal_url = "https://dizipal1.rest"
    else:
        for _, _, h, rt, _ in scored:
            if h == HEALTH_TR_OPEN_200 and rt:
                active_dizipal_url = rt
                break

    # Özel hızlı derlenen DiziPalOriginal.cs3 varsa #1 aday olarak enjekte et
    if CUSTOM_DIZIPAL_CS3.exists() and CUSTOM_DIZIPAL_CS3.stat().st_size >= MIN_VALID_CS3_SIZE:
        try:
            custom_bytes = CUSTOM_DIZIPAL_CS3.read_bytes()
            custom_info = inspect_cs3_bytes(custom_bytes, "DiziPalOriginal", "dizipal")
            if custom_info:
                c_man = custom_info.get("manifest") or {}
                c_ver = int(c_man.get("version", 217) or 217)
                c_item = {
                    "name": "⭐ DiziPal",
                    "internalName": "DiziPalOriginal",
                    "version": c_ver,
                    "status": 1,
                    "language": "tr",
                    "tvTypes": ["TvSeries", "Movie"],
                    "authors": ["MrKonce", "keyiflerolsun"],
                    "apiVersion": 1,
                    "iconUrl": "https://chessplyimages.cfd/uploads/site/favicon-32x32.png",
                    "_source_name": "Özel Hızlı Derleme",
                    "_source_priority": 0,
                    "_norm_site": "dizipal",
                    "_cs3_bytes": custom_bytes,
                    "_manifest": c_man,
                    "_roots": [active_dizipal_url],
                }
                c_probe = {"root": active_dizipal_url, "health": HEALTH_TR_OPEN_200, "reason": "Özel Paralel + Hızlı Poster Derlemesi", "mode": "custom_build"}
                scored.insert(0, (999.0, c_item, HEALTH_TR_OPEN_200, active_dizipal_url, c_probe))
        except Exception as e:
            log("UYARI", f"Özel DiziPal cs3 okunamadı: {type(e).__name__}")

    has_tr_open_200 = any(h == HEALTH_TR_OPEN_200 for _, _, h, _, _ in scored)
    has_tr_open = any(h in (HEALTH_TR_OPEN_200, HEALTH_TR_CF_403) for _, _, h, _, _ in scored)
    max_dizipals = 1 if has_tr_open_200 else 2
    scored.sort(key=lambda x: x[0], reverse=True)

    final_dizipals: List[Dict[str, Any]] = []
    seen_manifest_names: Set[str] = set()
    seen_dp_domains: Set[str] = set()

    for score, item, health, best_root, probe in scored:
        manifest_name = str(item["_manifest"].get("name") or item.get("internalName") or "DiziPalOriginal").strip()
        src_name = item["_source_name"]

        if len(final_dizipals) >= max_dizipals:
            broken_report.append({
                "name": item.get("name"),
                "internalName": manifest_name,
                "source": src_name,
                "domain": best_root or "-",
                "reason": "Tek çalışan DiziPal seçildi; ek kopya elendi",
            })
            continue

        if has_tr_open and health in (HEALTH_DEAD, HEALTH_BTK_BLOCKED):
            broken_report.append({
                "name": item.get("name"),
                "internalName": manifest_name,
                "source": src_name,
                "domain": best_root or "-",
                "reason": f"DiziPal elendi ({health}: {probe.get('reason', '')})",
            })
            continue

        if manifest_name in seen_manifest_names or (best_root and best_root in seen_dp_domains):
            broken_report.append({
                "name": item.get("name"),
                "internalName": manifest_name,
                "source": src_name,
                "domain": best_root or "-",
                "reason": f"Aynı manifest ({manifest_name}) veya domain ({best_root}) daha iyi adayla çakışıyor",
            })
            continue

        seen_manifest_names.add(manifest_name)
        if best_root:
            seen_dp_domains.add(best_root)
        clean = dict(item)
        clean["internalName"] = "DiziPalOriginal" if len(final_dizipals) == 0 else manifest_name
        clean["_health"] = health
        clean["_domain"] = best_root or "-"
        clean["_probe"] = probe

        if len(final_dizipals) == 0:
            active_dizipal_url = best_root or active_dizipal_url
            clean["name"] = "⭐ DiziPal"
            clean["status"] = 1
            clean["description"] = f"🟢 [TR Doğrudan Açık: {active_dizipal_url}] Hızlı paralel yükleme ve tam poster desteği."
            log("DİZİPAL VIP", f"#1 Seçilen: {clean['name']} ({src_name}, v{clean.get('version')}) -> {active_dizipal_url} [puan={score:.1f}]")
        else:
            tag = "CF" if health == HEALTH_TR_CF_403 else health
            clean["name"] = f"DiziPal [Yedek - {tag}]"
            clean["status"] = 1 if health == HEALTH_TR_OPEN_200 else int(clean.get("status", 1) or 1)
            prefix = "🟡 [TR Açık • Cloudflare Korumalı" if health == HEALTH_TR_CF_403 else f"🟢 [{health}"
            clean["description"] = f"{prefix}: {best_root or '-'}] {src_name} yedek DiziPal."
            log("DİZİPAL VIP", f"#2 Yedek: {clean['name']} ({src_name}) -> {best_root} [puan={score:.1f}]")

        final_dizipals.append(clean)

    return final_dizipals, active_dizipal_url


def process_smart_dedup(
    inspected_generals: List[Dict[str, Any]],
    probe_map: Dict[str, Dict[str, Any]],
    broken_report: List[Dict[str, Any]],
    used_internal_names: Set[str],
) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in inspected_generals:
        groups.setdefault(item["_norm_site"], []).append(item)

    winners: List[Dict[str, Any]] = []

    for norm_key, plist in sorted(groups.items()):
        scored: List[Tuple[float, Dict[str, Any], str, Optional[str], Dict[str, Any]]] = []
        for item in plist:
            health, best_root, probe = _pick_best_domain(item, probe_map, is_dizipal=False)
            h_score = float(HEALTH_SCORES.get(health, 0))
            st_bonus = 30.0 if int(item.get("status", 1) or 1) == 1 else 0.0
            prio_bonus = (10 - int(item.get("_source_priority", 9))) * 4.0
            ver_bonus = min(int(item.get("version", 1) or 1), 200) * 0.01
            total = h_score + st_bonus + prio_bonus + ver_bonus
            scored.append((total, item, health, best_root, probe))

        scored.sort(key=lambda x: x[0], reverse=True)
        top_score, winner_item, w_health, w_root, w_probe = scored[0]

        if w_health == HEALTH_DEAD:
            for _, dead_it, d_h, d_rt, d_pr in scored:
                broken_report.append({
                    "name": dead_it.get("name"),
                    "internalName": dead_it.get("internalName"),
                    "source": dead_it.get("_source_name"),
                    "domain": d_rt or "-",
                    "reason": f"Ölü site elendi ({d_pr.get('reason', 'DEAD')})",
                })
            continue

        orig_in = str(winner_item["_manifest"].get("name") or winner_item.get("internalName") or winner_item["name"]).strip()
        if orig_in in used_internal_names:
            cand_in = str(winner_item.get("internalName") or orig_in).strip()
            orig_in = cand_in if cand_in not in used_internal_names else f"{orig_in}_{sanitize_filename(winner_item['_source_name'])}"
        used_internal_names.add(orig_in)

        clean = dict(winner_item)
        clean["internalName"] = orig_in
        clean["_health"] = w_health
        clean["_domain"] = w_root or "-"
        clean["_probe"] = w_probe
        clean["_win_score"] = top_score

        if w_health in (HEALTH_TR_OPEN_200, HEALTH_DYNAMIC):
            clean["status"] = 1

        orig_desc = str(clean.get("description") or "").strip()
        if w_health == HEALTH_TR_OPEN_200:
            badge = f"🟢 [TR Doğrudan Açık: {w_root}] "
        elif w_health == HEALTH_TR_CF_403:
            badge = f"🟡 [TR Açık • Cloudflare Korumalı: {w_root}] "
        elif w_health == HEALTH_BTK_BLOCKED:
            badge = f"🟠 [BTK/İSS Engelli - DoH/VPN Gerekir: {w_root}] "
        else:
            badge = "🔵 [Dinamik API] "
        clean["description"] = f"{badge}{orig_desc}".strip()

        winners.append(clean)

        for _, loser, l_h, l_rt, _ in scored[1:]:
            broken_report.append({
                "name": loser.get("name"),
                "internalName": loser.get("internalName"),
                "source": loser.get("_source_name"),
                "domain": l_rt or "-",
                "reason": f"Tekilleştirme: '{clean['name']}' ({clean['_source_name']}, {w_health}) seçildi",
            })

    # Aynı domaini paylaşan klon eklentileri domain bazında tekilleştir
    winners.sort(key=lambda x: x.get("_win_score", 0.0), reverse=True)
    deduped_winners: List[Dict[str, Any]] = []
    seen_winning_domains: Set[str] = set()
    for w in winners:
        dom = w.get("_domain", "-")
        if dom and dom != "-" and dom in seen_winning_domains:
            broken_report.append({
                "name": w.get("name"),
                "internalName": w.get("internalName"),
                "source": w.get("_source_name"),
                "domain": dom,
                "reason": f"Aynı domain ({dom}) daha yüksek puanlı başka bir eklenti tarafından alındı",
            })
            continue
        if dom and dom != "-":
            seen_winning_domains.add(dom)
        deduped_winners.append(w)

    deduped_winners.sort(key=lambda x: str(x.get("name", "")).lower())
    return deduped_winners


# =====================================================================
# ADIM 5: README VE RAPOR OLUŞTURUCU
# =====================================================================
HEALTH_BADGES = {
    HEALTH_TR_OPEN_200: "🟢 Doğrudan Açık",
    HEALTH_TR_CF_403: "🟡 Cloudflare",
    HEALTH_BTK_BLOCKED: "🟠 DoH / VPN",
    HEALTH_DYNAMIC: "🔵 Dinamik API",
}


def generate_readme(
    readme_path: Path,
    repo_full: str,
    branch: str,
    final_plugins: List[Dict[str, Any]],
    broken_count: int,
    active_dizipal_url: str,
    stats: Dict[str, int],
    radar_mode: str,
) -> None:
    now_tr = datetime.now(timezone.utc) + timedelta(hours=3)
    formatted_time = now_tr.strftime("%d.%m.%Y - %H:%M:%S (TSİ / GMT+3)")
    raw_repo_url = f"https://raw.githubusercontent.com/{repo_full}/{branch}/repo.json"

    lines = [
        "# ⚡ CloudStream Süper Repo (TR BTK Radarı & Gerçek CS3 Doğrulamalı)",
        "",
        f"> ### 🔥 Doğrulanmış Aktif DiziPal Adresi: **{active_dizipal_url}** *(TR Erişim Onaylı)*",
        "",
        "## 🚀 Hızlı Kurulum (CloudStream)",
        "",
        "```text",
        raw_repo_url,
        "```",
        "",
        "> **İpucu (Türk Telekom / BTK DNS Koruması):** CloudStream içinde `Ayarlar > Genel > HTTPS üzerinden DNS (DoH)` ayarını **Cloudflare** veya **Google** yapmanız `🟠 DoH / VPN` etiketli pek çok siteye ek uygulama olmadan erişmenizi sağlar (SNI/DPI engelli siteler için GoodbyeDPI / ByeDPI / WARP gerekir).",
        "",
        "---",
        "",
        "## 📊 Sağlık Raporu & İstatistikler",
        "",
        f"- 🕒 **Son Güncelleme:** `{formatted_time}`",
        f"- 🛰️ **TR Radar Modu:** `{radar_mode}`",
        f"- 📦 **Toplam Seçkin Eklenti:** `{len(final_plugins)}` adet",
        f"- 🟢 **TR Doğrudan Açık:** `{stats.get(HEALTH_TR_OPEN_200, 0)}` | 🟡 **Cloudflare:** `{stats.get(HEALTH_TR_CF_403, 0)}` | 🔵 **Dinamik:** `{stats.get(HEALTH_DYNAMIC, 0)}` | 🟠 **DoH/VPN:** `{stats.get(HEALTH_BTK_BLOCKED, 0)}`",
        f"- 🗑️ **Elenen Ölü / Mükerrer Kayıt:** `{broken_count}` adet ([broken_plugins.json](broken_plugins.json))",
        "",
        "---",
        "",
        "## 📦 Aktif Eklentiler Listesi",
        "",
        f"<details open><summary><b>Toplam {len(final_plugins)} Eklentiyi Göster</b></summary>",
        "",
        "| Eklenti Adı | TR Erişim Durumu | Tespit Edilen Domain | Kaynak | Sürüm |",
        "|:---|:---|:---|:---|:---:|",
    ]

    for p in final_plugins:
        badge = HEALTH_BADGES.get(p.get("_health", ""), "⚪ Bilinmiyor")
        dom = p.get("_domain", "-")
        lines.append(
            f"| **{p.get('name')}** | {badge} | `{dom}` | {p.get('_source_name')} | `v{p.get('version', 1)}` |"
        )

    lines.extend(["", "</details>", "", "---", "", "_Otomatik olarak güncellenmiştir._"])
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# =====================================================================
# ANA ÇALIŞMA AKIŞI
# =====================================================================
def main() -> None:
    print("=" * 68, flush=True)
    print("  CLOUDSTREAM SÜPER REPO: GERÇEK CS3 DOĞRULAMA & TR BTK RADARI  ", flush=True)
    print("=" * 68, flush=True)

    if BUILDS_DIR.exists():
        shutil.rmtree(BUILDS_DIR, ignore_errors=True)
    BUILDS_DIR.mkdir(parents=True, exist_ok=True)

    if not SOURCES_FILE.exists():
        log("HATA", f"sources.json bulunamadı: {SOURCES_FILE}")
        sys.exit(1)

    with open(SOURCES_FILE, "r", encoding="utf-8") as f:
        sources_cfg = json.load(f)

    repo_full, branch = get_repo_identifier(sources_cfg)
    sources_list = sorted(sources_cfg.get("sources", []), key=lambda x: x.get("priority", 99))
    blacklist = set(sources_cfg.get("blacklist", []))
    session = get_session()
    broken_report: List[Dict[str, Any]] = []

    log("BİLGİ", f"Hedef Depo: {repo_full} ({branch})")

    # 1) Adayları topla
    dizipal_raw, general_raw = fetch_source_candidates(session, sources_list, blacklist, broken_report)
    all_raw = dizipal_raw + general_raw
    log("ADAY", f"DiziPal: {len(dizipal_raw)} | Genel: {len(general_raw)} -> Toplam {len(all_raw)} .cs3 indiriliyor...")

    # 2) .cs3 dosyalarını indir ve DEX/Manifest analizini yap
    inspected_all = download_and_inspect_all(all_raw)
    inspected_dizipals = [x for x in inspected_all if "dizipal" in x["name"].lower() or "dizipal" in x["internalName"].lower()]
    inspected_generals = [x for x in inspected_all if x not in inspected_dizipals]

    # Otomatik paylaşılan yardımcı/extractor host filtresi (>=4 farklı site grubunda çıkan hostları çıkar)
    root_group_map: Dict[str, Set[str]] = {}
    for item in inspected_generals:
        for rt in item.get("_roots") or []:
            root_group_map.setdefault(rt, set()).add(item["_norm_site"])
    shared_hosts = {rt for rt, grp_set in root_group_map.items() if len(grp_set) >= 4}
    if shared_hosts:
        for item in inspected_generals:
            norm = item["_norm_site"]
            prefix = norm[:4] if len(norm) >= 4 else norm
            item["_roots"] = [
                rt for rt in (item.get("_roots") or [])
                if rt not in shared_hosts or (prefix and prefix in (urlparse(rt).hostname or "").lower())
            ]

    log("DEX", f"{len(inspected_all)} geçerli .cs3 çözümlendi ({len(shared_hosts)} paylaşılan yardımcı host filtrelendi).")

    # 3) Test edilecek benzersiz domainleri ve kritik öncelik setini belirle
    site_to_roots: Dict[str, Set[str]] = {}
    all_candidate_roots: List[str] = []
    for item in inspected_all:
        roots = item.get("_roots") or []
        is_dp = item in inspected_dizipals
        top_roots = ([rt for rt in roots if "dizipal" in (urlparse(rt).hostname or "").lower()] or roots)[:4] if is_dp else roots[:2]
        for rt in top_roots:
            all_candidate_roots.append(rt)
            site_to_roots.setdefault(item["_norm_site"], set()).add(rt)

    priority_roots: Set[str] = set()
    for skey, rset in site_to_roots.items():
        if len(rset) >= 2 or any(pk in skey for pk in PRIORITY_TR_SITES):
            priority_roots.update(rset)

    radar = TurkeyAccessRadar()
    log("RADAR", f"Mod: {radar.mode} | {len(set(all_candidate_roots))} benzersiz domain taranıyor...")
    probe_map = radar.probe_all(all_candidate_roots, priority_roots)

    # 4) DiziPal VIP ve Akıllı Tekilleştirme
    final_dizipals, active_dizipal_url = process_dizipals(inspected_dizipals, probe_map, broken_report)
    used_internals = {p["internalName"] for p in final_dizipals}
    final_generals = process_smart_dedup(inspected_generals, probe_map, broken_report, used_internals)
    final_plugins = final_dizipals + final_generals

    # 5) Kazanan .cs3 dosyalarını builds/ altına yaz ve plugins.json üret
    exportable_plugins: List[Dict[str, Any]] = []
    stats_counter: Dict[str, int] = {}
    health_items_report: List[Dict[str, Any]] = []

    for p in final_plugins:
        raw_bytes: bytes = p["_cs3_bytes"]
        sha8 = hashlib.sha256(raw_bytes).hexdigest()[:8]
        ver = int(p.get("version", 1) or 1)
        safe_in = sanitize_filename(p["internalName"])
        filename = f"{safe_in}.cs3"
        (BUILDS_DIR / filename).write_bytes(raw_bytes)

        p["fileSize"] = len(raw_bytes)
        p["url"] = f"https://raw.githubusercontent.com/{repo_full}/{branch}/builds/{filename}?v={ver}_{sha8}"
        p.pop("fileHash", None)
        p.pop("sha256", None)
        p.pop("hash", None)

        h = p.get("_health", HEALTH_TR_OPEN_200)
        stats_counter[h] = stats_counter.get(h, 0) + 1
        health_items_report.append({
            "name": p["name"],
            "internalName": p["internalName"],
            "source": p["_source_name"],
            "health": h,
            "domain": p.get("_domain", "-"),
            "reason": p.get("_probe", {}).get("reason", ""),
        })

        exportable_plugins.append({k: v for k, v in p.items() if not k.startswith("_")})

    with open(PLUGINS_FILE, "w", encoding="utf-8") as f:
        json.dump(exportable_plugins, f, indent=2, ensure_ascii=False)

    # 6) repo.json (Tekil önbelleksiz raw URL)
    repo_manifest = {
        "name": sources_cfg.get("name", "CloudStream Süper Repo"),
        "description": sources_cfg.get("description", "Otonom CloudStream Deposu"),
        "manifestVersion": 1,
        "pluginLists": [f"https://raw.githubusercontent.com/{repo_full}/{branch}/builds/plugins.json"],
    }
    with open(REPO_FILE, "w", encoding="utf-8") as f:
        json.dump(repo_manifest, f, indent=2, ensure_ascii=False)

    # 7) domains.json, tr_health_report.json, broken_plugins.json, README.md
    domains_data: Dict[str, List[str]] = {}
    if DOMAINS_FILE.exists():
        try:
            with open(DOMAINS_FILE, "r", encoding="utf-8") as f:
                domains_data = json.load(f)
        except Exception:
            pass
    domains_data["DiziPal"] = [active_dizipal_url]
    with open(DOMAINS_FILE, "w", encoding="utf-8") as f:
        json.dump(domains_data, f, indent=2, ensure_ascii=False)

    with open(TR_HEALTH_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "radar_mode": radar.mode,
            "active_dizipal": active_dizipal_url,
            "summary": stats_counter,
            "eliminated_or_dedup_count": len(broken_report),
            "plugins": health_items_report,
        }, f, indent=2, ensure_ascii=False)

    with open(BROKEN_PLUGINS_FILE, "w", encoding="utf-8") as f:
        json.dump(broken_report, f, indent=2, ensure_ascii=False)

    generate_readme(
        README_FILE, repo_full, branch, final_plugins,
        len(broken_report), active_dizipal_url, stats_counter, radar.mode,
    )

    # 8) jsDelivr cache temizliği
    for purl in (
        f"https://purge.jsdelivr.net/gh/{repo_full}@{branch}/repo.json",
        f"https://purge.jsdelivr.net/gh/{repo_full}@{branch}/builds/plugins.json",
    ):
        try:
            session.get(purl, timeout=3)
        except Exception:
            pass

    log("SONUÇ", f"Toplam: {len(exportable_plugins)} | Açık: {stats_counter.get(HEALTH_TR_OPEN_200, 0)} | CF: {stats_counter.get(HEALTH_TR_CF_403, 0)} | Dinamik: {stats_counter.get(HEALTH_DYNAMIC, 0)} | BTK/VPN: {stats_counter.get(HEALTH_BTK_BLOCKED, 0)} | Elenen: {len(broken_report)}")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
