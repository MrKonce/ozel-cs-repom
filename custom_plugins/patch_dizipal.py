#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Feroxx Kekik-cloudstream içindeki DiziPalOriginal eklentisini yamalar:
1. settings.gradle.kts dosyasını yalnızca DiziPalOriginal derleyecek şekilde küçültür.
2. build.gradle.kts sürüm numarasını +100 artırır.
3. DiziPalOriginal.kt içinde:
   - sequentialMainPage = false (paralel hızlı yükleme)
   - /bolumler (resimsiz) -> /?s_bolumler=1 (20/20 TMDB w342 posterli)
   - /t/p/original/ ve /t/p/w1280/ -> w342 / w500 / w300 (18x hafif hızlı poster)
   - MrKonce/ozel-cs-repom/main/domains.json üzerinden dinamik domain onarımı
"""

import json
import re
import sys
from pathlib import Path

SETTINGS_GRADLE_CONTENT = """pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.PREFER_SETTINGS)
    repositories {
        google()
        mavenCentral()
        maven("https://jitpack.io")
    }
}
plugins {
    id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0"
}
rootProject.name = "CloudstreamPlugins"
include("DiziPalOriginal")
"""

NEW_MAIN_PAGE_BLOCK = """    override val mainPage = mainPageOf(
        "${mainUrl}/?s_bolumler=1"        to "Son Bölümler",
        "${mainUrl}/diziler"              to "Yeni Diziler",
        "${mainUrl}/filmler"              to "Yeni Filmler",
        "${mainUrl}/platform/netflix"     to "Netflix",
        "${mainUrl}/platform/disney-plus" to "Disney+",
        "${mainUrl}/platform/prime-video" to "Amazon Prime",
        "${mainUrl}/platform/blutv"       to "BluTV",
        "${mainUrl}/platform/exxen"       to "Exxen",
        "${mainUrl}/platform/max"         to "Max",
    )"""

HELPER_METHODS_BLOCK = """    @Volatile
    private var domainChecked = false

    private suspend fun ensureActiveDomain() {
        if (domainChecked) return
        domainChecked = true
        runCatching {
            val txt = app.get(
                "https://raw.githubusercontent.com/MrKonce/ozel-cs-repom/main/domains.json",
                timeout = 3L
            ).text
            val arr = JSONObject(txt).optJSONArray("DiziPal")
            val liveUrl = arr?.optString(0)?.trim()?.trimEnd('/')
            if (!liveUrl.isNullOrBlank() && liveUrl.startsWith("http")) {
                mainUrl = liveUrl
            }
        }
    }

    private fun fastPoster(url: String?, size: String = "w342"): String? {
        val fixed = fixUrlNull(url) ?: return null
        return fixed
            .replace("/t/p/original/", "/t/p/$size/")
            .replace("/t/p/w1280/", "/t/p/$size/")
    }

"""


def resolve_active_domain(cli_arg: str = "") -> str:
    if cli_arg and cli_arg.startswith("http"):
        return cli_arg.rstrip("/")
    repo_domains = Path(__file__).resolve().parent.parent / "domains.json"
    if repo_domains.exists():
        try:
            data = json.loads(repo_domains.read_text(encoding="utf-8"))
            dp = data.get("DiziPal") or []
            if dp and isinstance(dp[0], str) and dp[0].startswith("http"):
                return dp[0].rstrip("/")
        except Exception:
            pass
    return "https://dizipal1.rest"


def patch_builder(builder_dir: Path, active_domain: str) -> None:
    if not builder_dir.exists():
        raise FileNotFoundError(f"Builder klasörü bulunamadı: {builder_dir}")

    # 1. settings.gradle.kts
    (builder_dir / "settings.gradle.kts").write_text(SETTINGS_GRADLE_CONTENT, encoding="utf-8")

    # 2. DiziPalOriginal/build.gradle.kts (version += 100)
    mod_gradle = builder_dir / "DiziPalOriginal" / "build.gradle.kts"
    gradle_txt = mod_gradle.read_text(encoding="utf-8")
    m_ver = re.search(r"version\s*=\s*(\d+)", gradle_txt)
    if not m_ver:
        raise RuntimeError("build.gradle.kts içinde version bulunamadı")
    old_ver = int(m_ver.group(1))
    new_ver = old_ver + 100 if old_ver < 200 else old_ver + 1
    gradle_txt = re.sub(r"version\s*=\s*\d+", f"version = {new_ver}", gradle_txt, count=1)
    mod_gradle.write_text(gradle_txt, encoding="utf-8")

    # 3. DiziPalOriginal.kt yamaları
    kt_path = builder_dir / "DiziPalOriginal" / "src" / "main" / "kotlin" / "com" / "keyiflerolsun" / "DiziPalOriginal.kt"
    kt = kt_path.read_text(encoding="utf-8")

    # mainUrl ve name
    kt, n_url = re.subn(r'override\s+var\s+mainUrl\s*=\s*"[^"]+"', f'override var mainUrl = "{active_domain}"', kt, count=1)
    assert n_url == 1, "mainUrl değiştirilemedi"

    kt, n_name = re.subn(r'override\s+var\s+name\s*=\s*"[^"]+"', 'override var name = "DiziPal"', kt, count=1)
    assert n_name == 1, "name değiştirilemedi"

    # sequentialMainPage = false
    kt, n_seq = re.subn(r"override\s+var\s+sequentialMainPage\s*=\s*true", "override var sequentialMainPage = false", kt, count=1)
    assert n_seq == 1, "sequentialMainPage değiştirilemedi"

    # mainPage block replace
    mp_pattern = re.compile(
        r"    override val mainPage = mainPageOf\(.*?\n    \)(?=\s*\n\s*override suspend fun getMainPage)",
        re.DOTALL,
    )
    kt, n_mp = mp_pattern.subn(NEW_MAIN_PAGE_BLOCK, kt, count=1)
    assert n_mp == 1, "mainPage bloğu değiştirilemedi"

    # Inject helper methods right before getMainPage
    kt, n_help = re.subn(
        r"(    override suspend fun getMainPage\()",
        HELPER_METHODS_BLOCK + r"\1",
        kt,
        count=1,
    )
    assert n_help == 1, "Yardımcı metotlar eklenemedi"

    # Update getMainPage to call ensureActiveDomain() & route s_bolumler
    old_get_main = """    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val document = app.get(
            request.data,
        ).document
        val home     = if (request.data.contains("/bolumler")) {"""
    new_get_main = """    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val oldUrl = mainUrl
        ensureActiveDomain()
        val targetUrl = if (mainUrl != oldUrl) request.data.replace(oldUrl, mainUrl) else request.data
        val document = app.get(
            targetUrl,
        ).document
        val home     = if (targetUrl.contains("s_bolumler")) {"""
    assert old_get_main in kt, "getMainPage gövdesi eşleşmedi"
    kt = kt.replace(old_get_main, new_get_main, 1)

    # sonBolumler poster extraction + w342
    old_son = '        val posterUrl = fixUrlNull(imgElement?.attr("data-src")?.ifEmpty { imgElement.attr("src") })'
    new_son = """        val rawImg = imgElement?.attr("data-src")?.ifBlank { null }
            ?: imgElement?.attr("data-lazy-src")?.ifBlank { null }
            ?: imgElement?.attr("srcset")?.split(",")?.firstOrNull()?.trim()?.split(" ")?.firstOrNull()?.ifBlank { null }
            ?: imgElement?.attr("src")
        val posterUrl = fastPoster(rawImg, "w342")"""
    assert old_son in kt, "sonBolumler poster satırı bulunamadı"
    kt = kt.replace(old_son, new_son, 1)

    # diziler poster w342
    old_diz = '        val posterUrl = fixUrlNull(imgEl?.attr("data-src")?.ifEmpty { imgEl.attr("src") })'
    new_diz = '        val posterUrl = fastPoster(imgEl?.attr("data-src")?.ifEmpty { imgEl.attr("src") }, "w342")'
    assert old_diz in kt, "diziler poster satırı bulunamadı"
    kt = kt.replace(old_diz, new_diz, 1)

    # toPostSearchResult & search posters + ensureActiveDomain in search
    kt = kt.replace("this.posterUrl = this@toPostSearchResult.poster", 'this.posterUrl = fastPoster(this@toPostSearchResult.poster, "w342")')
    kt = kt.replace(
        '    override suspend fun search(query: String): List<SearchResponse> {\n',
        '    override suspend fun search(query: String): List<SearchResponse> {\n        ensureActiveDomain()\n',
        1,
    )
    kt = kt.replace("this.posterUrl = poster\n", 'this.posterUrl = fastPoster(poster, "w342")\n')

    # load() main poster w500 and epStill w300
    old_load_poster = '        val poster = fixUrlNull(document.selectFirst("meta[property=og:image]")?.attr("content"))'
    new_load_poster = """        val poster = fastPoster(
            document.selectFirst("div.series-poster img, div.movie-poster img")?.attr("src")?.ifEmpty { null }
                ?: document.selectFirst("meta[property=og:image]")?.attr("content"),
            "w500"
        )"""
    assert old_load_poster in kt, "load() poster satırı bulunamadı"
    kt = kt.replace(old_load_poster, new_load_poster, 1)

    old_ep_still = "                                    this.posterUrl = epStill"
    new_ep_still = '                                    this.posterUrl = fastPoster(epStill, "w300")'
    assert old_ep_still in kt, "load() epStill satırı bulunamadı"
    kt = kt.replace(old_ep_still, new_ep_still, 1)

    # Kesin doğrulama kontrolleri
    for req_token in ("sequentialMainPage = false", "s_bolumler", "fastPoster", "ensureActiveDomain"):
        assert req_token in kt, f"Doğrulama hatası: {req_token} çıktı içinde yok!"

    kt_path.write_text(kt, encoding="utf-8")
    print(f"[PATCH] DiziPalOriginal başarıyla yamalandı (v{old_ver} -> v{new_ver}, mainUrl={active_domain}).")


def main() -> None:
    if len(sys.argv) < 2:
        print("Kullanım: python patch_dizipal.py <builder_dir> [active_domain]")
        sys.exit(1)
    builder_dir = Path(sys.argv[1]).resolve()
    domain_arg = sys.argv[2] if len(sys.argv) >= 3 else ""
    active_domain = resolve_active_domain(domain_arg)
    patch_builder(builder_dir, active_domain)


if __name__ == "__main__":
    main()
