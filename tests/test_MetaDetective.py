import argparse
import http.client
import json
import os
import tempfile
import unittest
import urllib.request as urllib_request
from io import StringIO
from unittest.mock import Mock, patch

from src.MetaDetective import MetaDetective as md


# ============================================================================
# Banner et exiftool
# ============================================================================

class TestShowBanner(unittest.TestCase):
    def test_show_banner_prints_banner(self):
        with patch("sys.stdout", new_callable=StringIO) as mock_stdout:
            md.show_banner()
            content = mock_stdout.getvalue()
            self.assertEqual(content, md.BANNER + "\n")


class TestCheckExiftoolInstalled(unittest.TestCase):

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_exiftool_is_installed_no_exit(self, mock_run):
        mock_run.return_value = Mock()
        try:
            md.check_exiftool_installed()
        except SystemExit as e:
            self.fail(f"Unexpected SystemExit: {e}")

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_exiftool_not_installed_raises_system_exit(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        with self.assertRaises(SystemExit) as cm:
            md.check_exiftool_installed()
        self.assertEqual(str(cm.exception), md.EXIFTOOL_NOT_INSTALLED)

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_exiftool_execution_error_raises_system_exit(self, mock_run):
        mock_run.side_effect = md.subprocess.CalledProcessError(
            returncode=1, cmd=["exiftool", "-ver"]
        )
        with self.assertRaises(SystemExit) as cm:
            md.check_exiftool_installed()
        self.assertEqual(str(cm.exception), md.EXIFTOOL_EXECUTION_ERROR)


# ============================================================================
# GPSProcessor: dms_to_dd / parse_dms
# ============================================================================

class TestGPSProcessorDmsToDd(unittest.TestCase):

    def test_north_positive(self):
        result = md.GPSProcessor.dms_to_dd(40, 26, 46, "N")
        self.assertAlmostEqual(result, 40.4461111, places=6)

    def test_south_negative(self):
        result = md.GPSProcessor.dms_to_dd(40, 26, 46, "S")
        self.assertAlmostEqual(result, -40.4461111, places=6)

    def test_east_positive(self):
        result = md.GPSProcessor.dms_to_dd(40, 26, 46, "E")
        self.assertAlmostEqual(result, 40.4461111, places=6)

    def test_west_negative(self):
        result = md.GPSProcessor.dms_to_dd(40, 26, 46, "W")
        self.assertAlmostEqual(result, -40.4461111, places=6)

    def test_invalid_degrees(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.dms_to_dd(200, 26, 46, "N")

    def test_invalid_minutes(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.dms_to_dd(40, 60, 46, "N")

    def test_invalid_seconds(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.dms_to_dd(40, 26, 60, "N")

    def test_invalid_direction(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.dms_to_dd(40, 26, 46, "A")

    def test_case_insensitive_direction(self):
        result = md.GPSProcessor.dms_to_dd(40, 26, 46, "n")
        self.assertAlmostEqual(result, 40.4461111, places=6)


class TestGPSProcessorParseDms(unittest.TestCase):

    def test_valid_dms_north(self):
        result = md.GPSProcessor.parse_dms('50 deg 49\' 8.59" N')
        self.assertEqual(result, (50, 49, 8.59, "N"))

    def test_valid_dms_east(self):
        result = md.GPSProcessor.parse_dms('50 deg 49\' 8.59" E')
        self.assertEqual(result, (50, 49, 8.59, "E"))

    def test_invalid_direction(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.parse_dms('50 deg 49\' 8.59" A')

    def test_missing_degrees(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.parse_dms('49\' 8.59" N')

    def test_missing_minutes(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.parse_dms('50 deg 8.59" N')

    def test_missing_seconds(self):
        with self.assertRaises(ValueError):
            md.GPSProcessor.parse_dms("50 deg 49' N")

    def test_case_insensitive_direction(self):
        result = md.GPSProcessor.parse_dms('50 deg 49\' 8.59" n')
        self.assertEqual(result, (50, 49, 8.59, "N"))


# ============================================================================
# MetadataExtractor + GPSProcessor.process_gps_data
# ============================================================================

class TestMetadataExtractor(unittest.TestCase):

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_get_metadata_basic_fields(self, mock_run):
        mocked_output = """File Name                       : test.pdf
Author                          : Franck
Camera Model Name               : Pixel
"""
        mock_result = Mock()
        mock_result.stdout = mocked_output
        mock_run.return_value = mock_result

        metadata = md.MetadataExtractor.get_metadata(
            "test.pdf",
            ["File Name", "Author", "Camera Model Name"]
        )

        self.assertEqual(metadata["File Name"], "test.pdf")
        self.assertEqual(metadata["Author"], "Franck")
        self.assertEqual(metadata["Camera Model Name"], "Pixel")

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_get_metadata_with_gps_position(self, mock_run):
        mocked_output = """GPS Position                    : 47 deg 28' 0.86" N, 10 deg 12' 13.50" E
File Name                       : gps.jpg
"""
        mock_result = Mock()
        mock_result.stdout = mocked_output
        mock_run.return_value = mock_result

        metadata = md.MetadataExtractor.get_metadata(
            "gps.jpg",
            ["File Name", "GPS Position", "Formatted GPS Position"]
        )

        self.assertIn("GPS Position", metadata)
        self.assertIn("Formatted GPS Position", metadata)
        lat, lon = metadata["Formatted GPS Position"].split(", ")
        float(lat)
        float(lon)

    @patch("src.MetaDetective.MetaDetective.subprocess.run")
    def test_get_metadata_handles_called_process_error(self, mock_run):
        mock_run.side_effect = md.subprocess.CalledProcessError(
            returncode=1, cmd=["exiftool", "badfile"]
        )
        metadata = md.MetadataExtractor.get_metadata("badfile", ["File Name"])
        self.assertEqual(metadata, {})


# ============================================================================
# AddressResolver
# ============================================================================

class TestAddressResolver(unittest.TestCase):

    @patch("src.MetaDetective.MetaDetective.http.client.HTTPSConnection")
    def test_get_address_from_coords_fetch_and_cache(self, mock_conn_cls):
        # Fake HTTP response
        conn_instance = Mock()
        mock_conn_cls.return_value = conn_instance

        response = Mock()
        response.read.return_value = json.dumps(
            {"display_name": "Somewhere, Earth"}
        ).encode("utf-8")
        conn_instance.getresponse.return_value = response

        # First call - should hit HTTP
        addr1 = md.AddressResolver.get_address_from_coords("47.0", "10.0")
        self.assertEqual(addr1, "Somewhere, Earth")
        self.assertTrue(mock_conn_cls.called)

        calls_count_after_first = mock_conn_cls.call_count

        # Second call same coords - should use cache, no new HTTPSConnection
        addr2 = md.AddressResolver.get_address_from_coords("47.0", "10.0")
        self.assertEqual(addr2, "Somewhere, Earth")
        self.assertEqual(mock_conn_cls.call_count, calls_count_after_first)

    @patch.object(md.AddressResolver, "get_address_from_coords", return_value="Somewhere, Earth")
    def test_format_gps_data_adds_address_and_map_link(self, mock_get_addr):
        metadata = {"Formatted GPS Position": "47.466906, 10.203750"}
        md.AddressResolver.format_gps_data(metadata)

        self.assertEqual(metadata["Address"], "Somewhere, Earth")
        self.assertIn("Map Link", metadata)
        self.assertIn("lat=47.466906", metadata["Map Link"])
        self.assertIn("lon=10.203750", metadata["Map Link"])
        mock_get_addr.assert_called_once()


# ============================================================================
# WebScraper.is_valid_file_link
# ============================================================================

class TestWebScraper(unittest.TestCase):

    def setUp(self):
        self.scraper = md.WebScraper(["pdf", "jpg", "png"])

    def test_valid_file_link_pdf(self):
        self.assertTrue(
            self.scraper.is_valid_file_link("https://example.com/documents/report.pdf")
        )

    def test_valid_file_link_jpg_with_query(self):
        self.assertTrue(
            self.scraper.is_valid_file_link("https://example.com/img/photo.JPG?version=1")
        )

    def test_invalid_file_link_no_extension(self):
        self.assertFalse(
            self.scraper.is_valid_file_link("https://example.com/download")
        )

    def test_invalid_file_link_wrong_extension(self):
        self.assertFalse(
            self.scraper.is_valid_file_link("https://example.com/script.js")
        )


# ============================================================================
# FileDownloader utils (hash) - pas de HTTP
# ============================================================================

class TestFileDownloader(unittest.TestCase):

    def test_calculate_hash_is_deterministic(self):
        data = b"Hello world"
        h1 = md.FileDownloader.calculate_hash(data)
        h2 = md.FileDownloader.calculate_hash(data)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 8)  # CRC32 hex


# ============================================================================
# FileOperations + validation helpers
# ============================================================================

class TestFileOperations(unittest.TestCase):

    def test_filter_files_by_extension_basic(self):
        files = [
            "test1.pdf",
            "test2.docx",
            "image.jpg",
            "notes.txt",
            "archive.tar.gz",
        ]
        filtered = md.FileOperations.filter_files_by_extension(files, [".pdf", ".jpg"])
        self.assertIn("test1.pdf", filtered)
        self.assertIn("image.jpg", filtered)
        self.assertNotIn("test2.docx", filtered)
        self.assertNotIn("notes.txt", filtered)

    def test_filter_files_by_extension_type_errors(self):
        with self.assertRaises(TypeError):
            md.FileOperations.filter_files_by_extension("not_a_list", [".pdf"])
        with self.assertRaises(TypeError):
            md.FileOperations.filter_files_by_extension(["file.pdf"], "not_a_list")

    def test_get_files_from_directory_with_type_filter(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "a.pdf")
            txt_path = os.path.join(tmpdir, "b.txt")
            with open(pdf_path, "w"):
                pass
            with open(txt_path, "w"):
                pass

            class Args:
                directory = tmpdir
                files = None
                type = [".pdf"]

            files = md.FileOperations.get_files(Args)
            self.assertEqual(files, [pdf_path])

    def test_get_files_from_args_files(self):
        class Args:
            directory = None
            files = ["a.pdf", "b.txt"]
            type = ["all"]

        files = md.FileOperations.get_files(Args)
        self.assertEqual(files, ["a.pdf", "b.txt"])

    def test_get_files_no_files_raises(self):
        class Args:
            directory = None
            files = []
            type = ["all"]

        with self.assertRaises(ValueError):
            md.FileOperations.get_files(Args)


class TestValidDirectory(unittest.TestCase):

    def test_valid_directory_ok(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertEqual(md.valid_directory(tmpdir), tmpdir)

    def test_invalid_directory_not_exists(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_directory("/this/path/does/not/exist")

    def test_invalid_directory_not_a_dir(self):
        with tempfile.NamedTemporaryFile() as tmpfile:
            with self.assertRaises(argparse.ArgumentTypeError):
                md.valid_directory(tmpfile.name)


class TestValidFilename(unittest.TestCase):

    def test_valid_filename_basic(self):
        self.assertEqual(md.valid_filename("export01"), "export01")

    def test_valid_filename_with_dash_underscore(self):
        # 16 chars, termine par un alphanum, respecte MAX_FILENAME_LENGTH
        self.assertEqual(md.valid_filename("meta_detective_1"), "meta_detective_1")

    def test_invalid_filename_empty(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_filename("")

    def test_invalid_filename_too_long(self):
        value = "a" * (md.MAX_FILENAME_LENGTH + 1)
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_filename(value)

    def test_invalid_filename_ending_with_dash(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_filename("export-")

    def test_invalid_filename_ending_with_underscore(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_filename("export_")


class TestValidUrl(unittest.TestCase):

    def test_valid_http_url(self):
        url = "http://example.com/resource?id=1"
        self.assertEqual(md.valid_url(url), url)

    def test_valid_https_url(self):
        url = "https://example.com/res.pdf"
        self.assertEqual(md.valid_url(url), url)

    def test_invalid_url(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_url("not_a_url")

        with self.assertRaises(argparse.ArgumentTypeError):
            md.valid_url("ftp://example.com/file")


# ============================================================================
# PatternMatcher.matches_any_pattern
# ============================================================================

class TestPatternMatcher(unittest.TestCase):

    def test_matches_any_pattern_true(self):
        value = "admin@example.com"
        patterns = [r"admin", r"root"]
        self.assertTrue(md.PatternMatcher.matches_any_pattern(value, patterns))

    def test_matches_any_pattern_false(self):
        value = "user@example.com"
        patterns = [r"admin", r"root"]
        self.assertFalse(md.PatternMatcher.matches_any_pattern(value, patterns))

    def test_matches_any_pattern_empty_list(self):
        self.assertFalse(md.PatternMatcher.matches_any_pattern("anything", []))


# ============================================================================
# HTML export escaping (stored-XSS regression)
# ============================================================================

class TestHtmlExportEscaping(unittest.TestCase):
    """Ensure attacker-controlled metadata cannot inject markup into the report."""

    IMG_PAYLOAD = '<img src=x onerror="alert(1)">'
    SCRIPT_PAYLOAD = "<script>alert(document.domain)</script>"

    def _malicious_metadata(self):
        return {
            "File Name": "piege.pdf",
            "Author": self.IMG_PAYLOAD,
            "Creator": f"Normal {self.SCRIPT_PAYLOAD} Corp",
            "Title": self.SCRIPT_PAYLOAD,
        }

    def test_display_all_escapes_payloads(self):
        args = argparse.Namespace(display="all", format=None)
        html = md.MetadataExporter.export_metadata_to_html(
            args, [self._malicious_metadata()], []
        )
        self.assertNotIn(self.IMG_PAYLOAD, html)
        self.assertNotIn(self.SCRIPT_PAYLOAD, html)
        # The escaped form must be present instead
        self.assertIn("&lt;img src=x onerror", html)
        self.assertIn("&lt;script&gt;", html)

    def test_display_singular_escapes_payloads(self):
        args = argparse.Namespace(display="singular", format="concise")
        html = md.MetadataExporter.export_metadata_to_html(
            args, [self._malicious_metadata()], []
        )
        self.assertNotIn(self.IMG_PAYLOAD, html)
        self.assertIn("&lt;img src=x onerror", html)

    def test_map_link_still_rendered_as_anchor(self):
        # 'Map Link' holds a plain URL and must remain a working anchor.
        rendered = md.MetadataExporter._render_singular_value(
            "Map Link", "https://nominatim.openstreetmap.org/ui/reverse.html?lat=1&lon=2"
        )
        self.assertIn('<a href="https://nominatim.openstreetmap.org', rendered)
        self.assertIn("View on Map", rendered)

    def test_safe_gps_links_escapes_address(self):
        links = md.MetadataExporter._safe_gps_links(
            "1.0", "2.0", '<img src=x onerror=alert(1)>'
        )
        self.assertNotIn("<img src=x onerror", links["Address"])
        self.assertIn("&lt;img", links["Address"])


# ============================================================================
# Geocoding opt-out and URL auto-detection
# ============================================================================

class TestGeocodeOptOut(unittest.TestCase):

    def test_no_geocode_short_circuits_network(self):
        original = md.GEOCODE_ENABLED
        try:
            md.GEOCODE_ENABLED = False
            with patch("src.MetaDetective.MetaDetective.http.client.HTTPSConnection") as mock_conn:
                result = md.AddressResolver.get_address_from_coords("47.0", "10.0")
                self.assertEqual(result, "")
                mock_conn.assert_not_called()
        finally:
            md.GEOCODE_ENABLED = original
            md.AddressResolver.clear_cache()


class TestLooksLikeUrl(unittest.TestCase):

    def test_http_and_https_are_urls(self):
        self.assertTrue(md.looks_like_url("http://example.com"))
        self.assertTrue(md.looks_like_url("https://example.com/x"))
        self.assertTrue(md.looks_like_url("HTTPS://EXAMPLE.COM"))

    def test_paths_are_not_urls(self):
        self.assertFalse(md.looks_like_url("./loot"))
        self.assertFalse(md.looks_like_url("/home/user/docs"))
        self.assertFalse(md.looks_like_url("report.pdf"))
        self.assertFalse(md.looks_like_url("ftp://example.com/f"))


class TestWebScraperRedirectBase(unittest.TestCase):
    """Relative links must resolve against the URL *after* redirects."""

    @patch("src.MetaDetective.MetaDetective.urllib.request.urlopen")
    def test_relative_links_resolve_against_effective_url(self, mock_urlopen):
        # Simulate GitHub Pages 301-redirecting '/repo' -> '/repo/'
        resp = mock_urlopen.return_value.__enter__.return_value
        resp.geturl.return_value = "https://host/repo/"
        resp.headers.get.return_value = "text/html"
        resp.read.return_value = b'<a href="lab/report.pdf">go</a>'

        scraper = md.WebScraper(["pdf"])
        base, links = scraper.fetch_links_from_url("https://host/repo")

        self.assertEqual(base, "https://host/repo/")
        self.assertIn("lab/report.pdf", links)
        self.assertEqual(
            md.urljoin(base, links[0]),
            "https://host/repo/lab/report.pdf",
        )


# ============================================================================
# --curl-file (browser header import)
# ============================================================================

CURL_BASH = (
    "curl 'https://target.example/docs/' \\\n"
    "  -H 'accept: text/html,application/xhtml+xml' \\\n"
    "  -H 'accept-encoding: gzip, deflate, br, zstd' \\\n"
    "  -H 'accept-language: en-US,en;q=0.9' \\\n"
    "  -b 'session=abc123; cf_clearance=xyz' \\\n"
    "  -H 'if-none-match: W/\"1234\"' \\\n"
    "  -H 'sec-ch-ua: \"Chromium\";v=\"129\", \"Not=A?Brand\";v=\"8\"' \\\n"
    "  -H 'sec-fetch-mode: navigate' \\\n"
    "  -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) Chrome/129.0.0.0'"
)

CURL_CMD = (
    'curl ^"https://target.example/docs/^" ^\n'
    '  -H ^"accept: text/html^" ^\n'
    '  -b ^"session=abc123; theme=dark^" ^\n'
    '  -H ^"sec-ch-ua: ^\\^"Chromium^\\^";v=^\\^"129^\\^"^" ^\n'
    '  -H ^"user-agent: Mozilla/5.0 Chrome/129^"'
)


class TestCurlProfileParse(unittest.TestCase):

    def test_bash_full_profile(self):
        p = md.CurlProfile.parse(CURL_BASH)
        h = dict(p.headers)
        self.assertEqual(p.url, "https://target.example/docs/")
        self.assertEqual(p.scope_host, "target.example")
        self.assertEqual(h["accept"], "text/html,application/xhtml+xml")
        self.assertEqual(h["sec-ch-ua"], '"Chromium";v="129", "Not=A?Brand";v="8"')
        self.assertEqual(h["Cookie"], "session=abc123; cf_clearance=xyz")
        self.assertEqual(p.user_agent,
                         "Mozilla/5.0 (X11; Linux x86_64) Chrome/129.0.0.0")

    def test_dropped_headers(self):
        """urllib-breaking + conditional headers must never leave the profile."""
        names = {n.lower() for n, _ in md.CurlProfile.parse(CURL_BASH).headers}
        self.assertNotIn("accept-encoding", names)   # urllib can't decompress
        self.assertNotIn("if-none-match", names)     # would turn into empty 304

    def test_chrome_cmd(self):
        """Chrome Windows 'Copy as cURL (cmd)' syntax is normalised to POSIX."""
        p = md.CurlProfile.parse(CURL_CMD)
        h = dict(p.headers)
        self.assertEqual(p.url, "https://target.example/docs/")
        self.assertEqual(h["accept"], "text/html")
        self.assertEqual(h["sec-ch-ua"], '"Chromium";v="129"')
        self.assertEqual(h["Cookie"], "session=abc123; theme=dark")

    def test_ansi_c_quoting(self):
        """Bash $'...' quoting (Chrome Linux uses it for quotes / UTF-8)."""
        p = md.CurlProfile.parse(
            "curl $'https://t.example/' "
            r"-H $'cookie: a=it\'s; b=é'"
        )
        self.assertEqual(dict(p.headers)["Cookie"], "a=it's; b=é")

    def test_cookie_header_and_flag_merged(self):
        """Both -H 'Cookie: ...' and -b 'k=v' feed one deduped Cookie header."""
        p = md.CurlProfile.parse(
            "curl 'https://x.example/' "
            "-H 'Cookie: a=1' "
            "-b 'b=2' "
            "-H 'Cookie: c=3'"
        )
        # Source order wins: -H Cookie 'a=1', -b 'b=2', -H Cookie 'c=3'
        self.assertEqual(dict(p.headers)["Cookie"], "a=1; b=2; c=3")

    def test_attached_short_option(self):
        """curl's -H'...' form (no space) must still be recognised."""
        p = md.CurlProfile.parse("curl 'https://x.example/' -H'X-Foo: bar'")
        self.assertEqual(dict(p.headers)["X-Foo"], "bar")

    def test_non_get_warns_and_still_parses(self):
        """-X POST / --data are ignored (we scrape GET-only), headers survive."""
        p = md.CurlProfile.parse(
            "curl 'https://x.example/' -X POST --data 'k=v' -H 'X-Keep: 1'"
        )
        self.assertEqual(dict(p.headers)["X-Keep"], "1")

    def test_refuses_non_curl(self):
        with self.assertRaises(ValueError):
            md.CurlProfile.parse("wget https://x.example/")

    def test_malformed_header_rejected(self):
        with self.assertRaises(ValueError):
            md.CurlProfile.parse("curl 'https://x.example/' -H 'no-colon-here'")


class TestCurlProfileScope(unittest.TestCase):

    def _profile(self):
        return md.CurlProfile.parse(
            "curl 'https://target.example/a' "
            "-H 'cookie: s=1' "
            "-H 'authorization: Bearer t' "
            "-H 'x-api-key: K' "
            "-H 'accept: text/html'"
        )

    def test_in_scope_sends_everything(self):
        p = self._profile()
        headers = p.headers_for("https://target.example/other")
        self.assertEqual(headers.get("Cookie"), "s=1")
        self.assertEqual(headers.get("authorization"), "Bearer t")
        self.assertEqual(headers.get("x-api-key"), "K")
        self.assertEqual(headers.get("accept"), "text/html")

    def test_cross_host_strips_credentials(self):
        """A --follow-extern hop must drop cookies, auth and CSRF/API keys."""
        p = self._profile()
        headers = p.headers_for("https://other.example/a")
        self.assertNotIn("Cookie", headers)
        self.assertNotIn("authorization", headers)
        self.assertNotIn("x-api-key", headers)
        self.assertEqual(headers.get("accept"), "text/html")

    def test_user_agent_never_in_headers_for(self):
        """UA is resolved globally so --user-agent can override it."""
        p = md.CurlProfile.parse(
            "curl 'https://target.example/' -H 'user-agent: Mozilla/5.0'"
        )
        headers = p.headers_for("https://target.example/x")
        self.assertNotIn("User-Agent", headers)
        self.assertNotIn("user-agent", headers)
        self.assertEqual(p.user_agent, "Mozilla/5.0")


class TestCurlProfileFromFile(unittest.TestCase):

    def test_from_file_strips_utf8_bom(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt",
                                         encoding="utf-8-sig", delete=False) as fh:
            fh.write("curl 'https://target.example/' -H 'X: 1'")
            path = fh.name
        try:
            p = md.CurlProfile.from_file(path)
            self.assertEqual(p.url, "https://target.example/")
            self.assertEqual(dict(p.headers)["X"], "1")
        finally:
            os.unlink(path)

    def test_from_file_missing_path_raises(self):
        with self.assertRaises(ValueError):
            md.CurlProfile.from_file("/nonexistent/does-not-exist.txt")


class TestBuildRequestHeadersWithProfile(unittest.TestCase):
    """build_request_headers() must honour the active CURL_PROFILE and still
    pin the User-Agent to the globally resolved USER_AGENT."""

    def setUp(self):
        self.saved_profile = md.CURL_PROFILE
        self.saved_ua = md.USER_AGENT

    def tearDown(self):
        md.CURL_PROFILE = self.saved_profile
        md.USER_AGENT = self.saved_ua

    def test_no_profile_sends_only_user_agent(self):
        md.CURL_PROFILE = None
        md.USER_AGENT = "MetaDetective/test"
        self.assertEqual(
            md.build_request_headers("https://x.example/"),
            {"User-Agent": "MetaDetective/test"},
        )

    def test_profile_in_scope_sends_cookies(self):
        md.CURL_PROFILE = md.CurlProfile.parse(
            "curl 'https://target.example/' "
            "-H 'cookie: s=1' -H 'accept: text/html'"
        )
        md.USER_AGENT = "MetaDetective/test"
        got = md.build_request_headers("https://target.example/a")
        self.assertEqual(got["User-Agent"], "MetaDetective/test")  # global wins
        self.assertEqual(got["Cookie"], "s=1")

    def test_profile_cross_host_drops_cookies(self):
        md.CURL_PROFILE = md.CurlProfile.parse(
            "curl 'https://target.example/' -H 'cookie: s=1' -H 'accept: text/html'"
        )
        md.USER_AGENT = "MetaDetective/test"
        got = md.build_request_headers("https://other.example/a")
        self.assertNotIn("Cookie", got)
        self.assertEqual(got["accept"], "text/html")


class TestScopedRedirectHandler(unittest.TestCase):

    def test_cross_host_redirect_strips_cookies(self):
        profile = md.CurlProfile.parse(
            "curl 'https://target.example/' -H 'cookie: s=1' -H 'authorization: Bearer t'"
        )
        handler = md._ScopedRedirectHandler(profile)
        req = urllib_request.Request(
            "https://target.example/a",
            headers={"Cookie": "s=1", "Authorization": "Bearer t", "Accept": "text/html"},
        )
        # Minimal stand-in for the parent-handler response headers; the base
        # class only consults them to decide the method on a 303.
        fp = Mock()
        fp.read = Mock(return_value=b"")
        new = handler.redirect_request(
            req, fp, 302, "Found", http.client.HTTPMessage(), "https://other.example/b"
        )
        self.assertIsNotNone(new)
        header_names = {k.lower() for k in new.headers}
        self.assertNotIn("cookie", header_names)
        self.assertNotIn("authorization", header_names)
        self.assertIn("accept", header_names)


class TestCliCurlFileScopeMismatchWarns(unittest.TestCase):
    """A curl command copied from host A used on host B must warn, not fail."""

    def test_mismatched_host_warns(self):
        # urlparse().hostname lowercases, so scope_host comes back lowered.
        p = md.CurlProfile.parse(
            "curl 'https://sourceA.example/x' -H 'cookie: s=1'"
        )
        self.assertEqual(p.scope_host, "sourcea.example")
        self.assertFalse(p.in_scope("https://targetB.example/y"))


# ============================================================================
# AI-assisted triage (--classify)
# ============================================================================


class _FakeHTTPResp:
    """Minimal context-manager stand-in for urlopen() return value."""

    def __init__(self, body: bytes, code: int = 200):
        self._body = body
        self.code = code

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n=-1):
        if n is None or n < 0:
            return self._body
        return self._body[:n]


class TestResolveLLMProvider(unittest.TestCase):

    def test_explicit_name_is_passed_through(self):
        self.assertEqual(md.resolve_llm_provider("ollama"), "ollama")
        self.assertEqual(md.resolve_llm_provider("anthropic"), "anthropic")

    def test_explicit_unknown_name_raises(self):
        with self.assertRaises(md.LLMError):
            md.resolve_llm_provider("bogus")

    def test_auto_prefers_claude_code_when_cli_present(self):
        with patch("shutil.which", return_value="/usr/local/bin/claude"):
            self.assertEqual(md.resolve_llm_provider(None), "claude-code")

    def test_auto_falls_back_to_ollama_when_cli_missing_and_daemon_up(self):
        with patch("shutil.which", return_value=None), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   return_value=_FakeHTTPResp(b"{}")):
            self.assertEqual(md.resolve_llm_provider(None), "ollama")

    def test_auto_falls_back_to_anthropic_env_when_no_local(self):
        with patch("shutil.which", return_value=None), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   side_effect=OSError("conn refused")), \
             patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k",
                                     "OPENAI_API_KEY": ""}, clear=False):
            self.assertEqual(md.resolve_llm_provider(None), "anthropic")

    def test_auto_falls_back_to_openai_env_when_no_other(self):
        with patch("shutil.which", return_value=None), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   side_effect=OSError("conn refused")), \
             patch.dict(os.environ, {"ANTHROPIC_API_KEY": "",
                                     "OPENAI_API_KEY": "k"}, clear=False):
            self.assertEqual(md.resolve_llm_provider(None), "openai")

    def test_auto_no_backend_raises_unavailable(self):
        with patch("shutil.which", return_value=None), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   side_effect=OSError("conn refused")), \
             patch.dict(os.environ, {"ANTHROPIC_API_KEY": "",
                                     "OPENAI_API_KEY": ""}, clear=False):
            with self.assertRaises(md.LLMUnavailable):
                md.resolve_llm_provider(None)


class TestLLMCallOllama(unittest.TestCase):

    def test_posts_prompt_and_returns_response_text(self):
        body = json.dumps({"response": "ok"}).encode("utf-8")
        with patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   return_value=_FakeHTTPResp(body)) as uo:
            out = md._llm_call_ollama("hi", None, "llama3.2",
                                      "http://127.0.0.1:11434", 5.0)
        self.assertEqual(out, "ok")
        # The urlopen gets a prepared Request as positional arg.
        req = uo.call_args[0][0]
        self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/generate")
        self.assertEqual(req.get_method(), "POST")
        payload = json.loads(req.data)
        self.assertEqual(payload["model"], "llama3.2")
        self.assertEqual(payload["prompt"], "hi")
        self.assertFalse(payload["stream"])

    def test_empty_response_raises(self):
        body = json.dumps({"response": ""}).encode("utf-8")
        with patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   return_value=_FakeHTTPResp(body)):
            with self.assertRaises(md.LLMError):
                md._llm_call_ollama("hi", None, "llama3.2",
                                    "http://127.0.0.1:11434", 5.0)

    def test_connection_refused_bubbles_as_unavailable(self):
        with patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   side_effect=OSError("refused")):
            with self.assertRaises(md.LLMUnavailable):
                md._llm_call_ollama("hi", None, "llama3.2",
                                    "http://127.0.0.1:11434", 5.0)


class TestLLMCallAnthropic(unittest.TestCase):

    def test_sends_auth_headers_and_parses_content(self):
        body = json.dumps({"content": [
            {"type": "text", "text": "classified"}
        ]}).encode("utf-8")
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sekret"}, clear=False), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   return_value=_FakeHTTPResp(body)) as uo:
            out = md._llm_call_anthropic("hi", "sys", "claude-opus-5-5",
                                         "https://api.anthropic.com", 5.0)
        self.assertEqual(out, "classified")
        req = uo.call_args[0][0]
        self.assertEqual(req.get_header("X-api-key"), "sekret")
        self.assertEqual(req.get_header("Anthropic-version"), "2023-06-01")

    def test_missing_api_key_raises_auth_error(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}, clear=False):
            with self.assertRaises(md.LLMAuthError):
                md._llm_call_anthropic("hi", None, "m", "https://x", 5.0)

    def test_http_401_surfaces_as_auth_error(self):
        import urllib.error as uerr
        http_err = uerr.HTTPError("https://api.anthropic.com/v1/messages", 401,
                                  "unauth", {}, None)
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}, clear=False), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   side_effect=http_err):
            with self.assertRaises(md.LLMAuthError):
                md._llm_call_anthropic("hi", None, "m", "https://x", 5.0)


class TestLLMCallOpenAI(unittest.TestCase):

    def test_sends_bearer_and_parses_message(self):
        body = json.dumps({"choices": [
            {"message": {"content": "yo"}}
        ]}).encode("utf-8")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-xxx"}, clear=False), \
             patch("src.MetaDetective.MetaDetective.urllib.request.urlopen",
                   return_value=_FakeHTTPResp(body)) as uo:
            out = md._llm_call_openai("hi", "sys", "gpt-4o-mini",
                                      "https://api.openai.com", 5.0)
        self.assertEqual(out, "yo")
        req = uo.call_args[0][0]
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-xxx")

    def test_missing_api_key_raises_auth_error(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=False):
            with self.assertRaises(md.LLMAuthError):
                md._llm_call_openai("hi", None, "m", "https://x", 5.0)


class _FakeProc:
    def __init__(self, stdout="", stderr="", rc=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = rc


class TestLLMCallClaudeCode(unittest.TestCase):

    def test_runs_cli_in_print_mode_and_returns_stdout(self):
        with patch("src.MetaDetective.MetaDetective.subprocess.run",
                   return_value=_FakeProc(stdout="hello\n")) as m:
            out = md._llm_call_claude_code("hi", None, "", 5.0)
        self.assertEqual(out, "hello")
        cmd = m.call_args[0][0]
        self.assertIn("claude", cmd)
        self.assertIn("-p", cmd)

    def test_model_override_passed_to_cli(self):
        with patch("src.MetaDetective.MetaDetective.subprocess.run",
                   return_value=_FakeProc(stdout="ok")) as m:
            md._llm_call_claude_code("hi", None, "claude-opus-5-5", 5.0)
        cmd = m.call_args[0][0]
        self.assertIn("--model", cmd)
        self.assertIn("claude-opus-5-5", cmd)

    def test_binary_missing_raises_unavailable(self):
        with patch("src.MetaDetective.MetaDetective.subprocess.run",
                   side_effect=FileNotFoundError("no claude")):
            with self.assertRaises(md.LLMUnavailable):
                md._llm_call_claude_code("hi", None, "", 5.0)

    def test_nonzero_rc_raises_error(self):
        with patch("src.MetaDetective.MetaDetective.subprocess.run",
                   return_value=_FakeProc(rc=1, stderr="boom")):
            with self.assertRaises(md.LLMError):
                md._llm_call_claude_code("hi", None, "", 5.0)


class TestParseClassificationJson(unittest.TestCase):

    def test_direct_json(self):
        self.assertEqual(md.parse_classification_json('{"a":1}'), {"a": 1})

    def test_markdown_fenced_json(self):
        raw = "Here you go:\n```json\n{\"a\":2}\n```\nThanks."
        self.assertEqual(md.parse_classification_json(raw), {"a": 2})

    def test_fenced_json_without_language_tag(self):
        raw = "```\n[1,2,3]\n```"
        self.assertEqual(md.parse_classification_json(raw), [1, 2, 3])

    def test_brace_balanced_scan(self):
        raw = "noise before {\"items\":[]} and trailing"
        self.assertEqual(md.parse_classification_json(raw), {"items": []})

    def test_nested_braces_and_strings(self):
        raw = 'prefix {"a": {"b": "has } brace"}, "c": 1} suffix'
        self.assertEqual(md.parse_classification_json(raw),
                         {"a": {"b": "has } brace"}, "c": 1})

    def test_unparseable_raises(self):
        with self.assertRaises(md.LLMError):
            md.parse_classification_json("totally not json")


class TestBuildPrompts(unittest.TestCase):

    def test_email_prompt_lists_items_and_schema(self):
        p = md._build_email_prompt(["a@x.com", "b@y.com"])
        self.assertIn("a@x.com", p)
        self.assertIn("b@y.com", p)
        for cat in md.EMAIL_CATEGORIES:
            self.assertIn(cat, p)

    def test_author_prompt_lists_items_and_schema(self):
        p = md._build_author_prompt(["John Smith", "Administrator"])
        self.assertIn("John Smith", p)
        self.assertIn("Administrator", p)
        for cat in md.AUTHOR_CATEGORIES:
            self.assertIn(cat, p)


class TestCoerceItems(unittest.TestCase):

    def test_preserves_input_order_even_if_llm_reorders(self):
        raw = {"items": [
            {"value": "b", "category": "real_human"},
            {"value": "a", "category": "role_based"},
        ]}
        out = md._coerce_items(raw, md.EMAIL_CATEGORIES, ["a", "b"])
        self.assertEqual([r["value"] for r in out], ["a", "b"])
        self.assertEqual(out[0]["category"], "role_based")
        self.assertEqual(out[1]["category"], "real_human")

    def test_unknown_category_falls_back_to_last_category(self):
        raw = {"items": [{"value": "a", "category": "banana"}]}
        out = md._coerce_items(raw, md.EMAIL_CATEGORIES, ["a"])
        self.assertEqual(out[0]["category"], md.EMAIL_CATEGORIES[-1])

    def test_missing_input_gets_fallback_category(self):
        raw = {"items": [{"value": "a", "category": "real_human"}]}
        out = md._coerce_items(raw, md.EMAIL_CATEGORIES, ["a", "b"])
        self.assertEqual(out[1]["category"], md.EMAIL_CATEGORIES[-1])

    def test_non_list_raises(self):
        with self.assertRaises(md.LLMError):
            md._coerce_items("not a list", md.EMAIL_CATEGORIES, ["a"])


class TestClassifyEndToEnd(unittest.TestCase):

    def test_classify_emails_dispatches_through_llm_complete(self):
        canned = json.dumps({"items": [
            {"value": "a@x.com", "category": "real_human"},
            {"value": "noreply@x.com", "category": "role_based"},
        ]})
        with patch("src.MetaDetective.MetaDetective.llm_complete",
                   return_value=canned) as m:
            out = md.classify_emails(["a@x.com", "noreply@x.com"],
                                     provider="ollama")
        self.assertEqual(out[0]["category"], "real_human")
        self.assertEqual(out[1]["category"], "role_based")
        # system prompt should be forwarded
        self.assertEqual(m.call_args.kwargs["system"], md._EMAIL_SYSTEM)

    def test_classify_authors_empty_input_returns_empty_without_llm(self):
        with patch("src.MetaDetective.MetaDetective.llm_complete") as m:
            out = md.classify_authors([], provider="ollama")
        self.assertEqual(out, [])
        m.assert_not_called()


class TestCorrelateIdentities(unittest.TestCase):

    def test_matches_full_name_against_email_local_part(self):
        authors = [{"value": "John Smith", "category": "real_human"},
                   {"value": "Administrator", "category": "service_account"}]
        emails = [{"value": "johnsmith@acme.com", "category": "real_human"},
                  {"value": "noreply@acme.com", "category": "role_based"}]
        hits = md.correlate_identities(authors, emails)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["author"], "John Smith")
        self.assertEqual(hits[0]["email"], "johnsmith@acme.com")

    def test_non_human_rows_never_match(self):
        authors = [{"value": "Microsoft Office User",
                    "category": "template_default"}]
        emails = [{"value": "microsoftofficeuser@x.com",
                   "category": "real_human"}]
        self.assertEqual(md.correlate_identities(authors, emails), [])

    def test_short_tokens_do_not_trigger_false_positive(self):
        # Single-letter tokens are skipped so 'A B' does not match everything.
        authors = [{"value": "A B", "category": "real_human"}]
        emails = [{"value": "zzz@x.com", "category": "real_human"}]
        self.assertEqual(md.correlate_identities(authors, emails), [])


class TestDisplayClassification(unittest.TestCase):

    def test_dry_run_prints_prompt_without_network(self):
        md_mod = md
        meta = [{"Author": "John Smith",
                 "Hyperlinks": "mailto:johnsmith@acme.com"}]
        with patch("src.MetaDetective.MetaDetective.llm_complete") as net, \
             patch("sys.stdout", new_callable=StringIO) as out:
            md_mod.display_classification(meta, [], provider="ollama",
                                          model=None, endpoint=None,
                                          dry_run=True)
        net.assert_not_called()
        content = out.getvalue()
        self.assertIn("CLASSIFICATION (dry-run", content)
        self.assertIn("John Smith", content)
        self.assertIn("johnsmith@acme.com", content)

    def test_llm_error_is_surfaced_and_does_not_crash(self):
        meta = [{"Author": "John Smith",
                 "Hyperlinks": "mailto:a@x.com"}]
        with patch("src.MetaDetective.MetaDetective.llm_complete",
                   side_effect=md.LLMError("down")), \
             patch("sys.stdout", new_callable=StringIO), \
             patch("sys.stderr", new_callable=StringIO) as err:
            md.display_classification(meta, [], provider="ollama",
                                      model=None, endpoint=None,
                                      dry_run=False)
        self.assertIn("author classification failed", err.getvalue())
        self.assertIn("email classification failed", err.getvalue())

    def test_empty_metadata_prints_nothing_sensitive(self):
        with patch("sys.stdout", new_callable=StringIO) as out:
            md.display_classification([], [], provider="ollama", model=None,
                                      endpoint=None, dry_run=False)
        self.assertIn("No identities to classify.", out.getvalue())


class TestCliClassifyRejectsScraping(unittest.TestCase):

    def test_classify_with_scraping_errors(self):
        with patch.object(md.sys, "argv",
                          ["prog", "--scraping", "--scan",
                           "--url", "https://ex.com", "--classify"]), \
             patch("src.MetaDetective.MetaDetective.check_exiftool_installed"), \
             patch("src.MetaDetective.MetaDetective.show_banner"):
            with self.assertRaises(SystemExit) as cm:
                md.main()
            self.assertEqual(cm.exception.code, 2)


class TestCliLlmFlagsRequireClassify(unittest.TestCase):

    def test_llm_provider_alone_errors(self):
        with patch.object(md.sys, "argv",
                          ["prog", "-d", ".", "--llm-provider", "ollama"]), \
             patch("src.MetaDetective.MetaDetective.check_exiftool_installed"), \
             patch("src.MetaDetective.MetaDetective.show_banner"):
            with self.assertRaises(SystemExit) as cm:
                md.main()
            self.assertEqual(cm.exception.code, 2)


# ============================================================================
# Business brief (--brief)
# ============================================================================


class TestNormalizeEmail(unittest.TestCase):

    def test_strips_mailto_prefix(self):
        self.assertEqual(md._normalize_email("mailto:john@x.com"), "john@x.com")

    def test_case_insensitive_prefix(self):
        self.assertEqual(md._normalize_email("MailTo:J@x.com"), "J@x.com")

    def test_strips_angle_brackets(self):
        self.assertEqual(md._normalize_email("<john@x.com>"), "john@x.com")

    def test_plain_address_passes_through(self):
        self.assertEqual(md._normalize_email("john@x.com"), "john@x.com")


class TestCollectIdentitiesNormalizesEmails(unittest.TestCase):

    def test_hyperlinks_field_strips_mailto_in_output(self):
        meta = [{"Hyperlinks": "mailto:john@x.com, mailto:jane@x.com"}]
        _, emails = md._collect_identities(meta, [])
        self.assertEqual(emails, ["jane@x.com", "john@x.com"])


class TestInferTarget(unittest.TestCase):

    def _ns(self, **kw):
        return argparse.Namespace(**{"url": None, "directory": None,
                                     "files": None, "target": None, **kw})

    def test_url_wins_hostname_only(self):
        self.assertEqual(
            md._infer_target(self._ns(url="https://Target.example.com/a")),
            "target.example.com",
        )

    def test_directory_uses_basename(self):
        self.assertEqual(
            md._infer_target(self._ns(directory="/tmp/loot/")),
            "loot",
        )

    def test_files_count_shape(self):
        self.assertEqual(
            md._infer_target(self._ns(files=["a.pdf", "b.pdf"])),
            "2 file(s)",
        )

    def test_no_signal_returns_dash(self):
        self.assertEqual(md._infer_target(self._ns()), "-")


class TestExtractPeriod(unittest.TestCase):

    def test_colon_separated_dates_are_normalized(self):
        meta = [
            {"Create Date": "2023:04:15 09:12:33"},
            {"Modify Date": "2024:11:02 18:00:01"},
        ]
        self.assertEqual(md._extract_period(meta), ("2023-04-15", "2024-11-02"))

    def test_dash_separated_dates_pass_through(self):
        meta = [{"Create Date": "2024-06-01"}, {"Modify Date": "2024-06-30"}]
        self.assertEqual(md._extract_period(meta), ("2024-06-01", "2024-06-30"))

    def test_no_dates_returns_none(self):
        self.assertIsNone(md._extract_period([{"Author": "John"}]))

    def test_malformed_dates_are_ignored(self):
        meta = [{"Create Date": "yesterday"},
                {"Modify Date": "2024:07:01 12:00:00"}]
        self.assertEqual(md._extract_period(meta), ("2024-07-01", "2024-07-01"))


class TestCollectSoftwareTools(unittest.TestCase):

    def test_dedup_and_sort_across_three_fields(self):
        meta = [
            {"Creator Tool": "Adobe Illustrator", "Producer": "LaTeX"},
            {"Creator Tool": "Adobe Illustrator", "Software": "Microsoft Word"},
        ]
        self.assertEqual(
            md._collect_software_tools(meta, []),
            ["Adobe Illustrator", "LaTeX", "Microsoft Word"],
        )

    def test_ignore_patterns_suppress_matches(self):
        meta = [{"Creator Tool": "Adobe Illustrator"},
                {"Producer": "LaTeX"}]
        self.assertEqual(
            md._collect_software_tools(meta, [r"^Adobe"]),
            ["LaTeX"],
        )


class TestCountGpsExposed(unittest.TestCase):

    def test_counts_distinct_gps_fields(self):
        meta = [
            {"GPS Position": "48.8566, 2.3522"},
            {"Formatted GPS Position": "Paris, FR"},
            {"Author": "nobody"},
        ]
        self.assertEqual(md._count_gps_exposed(meta), 2)


class TestCollectInternalHints(unittest.TestCase):

    def test_windows_hostname_pattern(self):
        meta = [{"Author": "WIN-DC01-ACME\\bob"}]
        self.assertEqual(md._collect_internal_hints(meta), ["WIN-DC01-ACME"])

    def test_dot_local_email_pattern(self):
        meta = [{"Author": "jane@corp.local"}]
        self.assertEqual(md._collect_internal_hints(meta), ["jane@corp.local"])

    def test_no_match_returns_empty(self):
        meta = [{"Author": "John Smith"}, {"Author": "jane@acme.com"}]
        self.assertEqual(md._collect_internal_hints(meta), [])


class TestBuildBrief(unittest.TestCase):

    def _build(self, meta, authors_c, emails_c, correlations, target="acme.com"):
        return md.build_brief(meta, [], authors_c, emails_c, correlations, target)

    def test_matched_and_unmatched_employees(self):
        meta = [{"Create Date": "2024:01:01 00:00:00"}]
        authors_c = [
            {"value": "John Smith", "category": "real_human"},
            {"value": "Alice Johnson", "category": "real_human"},
            {"value": "Marie Dubois", "category": "real_human"},
            {"value": "Administrator", "category": "service_account"},
        ]
        emails_c = [
            {"value": "john.smith@acme.com", "category": "real_human"},
            {"value": "alice.johnson@acme.com", "category": "real_human"},
        ]
        correlations = [
            {"author": "John Smith", "email": "john.smith@acme.com"},
            {"author": "Alice Johnson", "email": "alice.johnson@acme.com"},
        ]
        out = self._build(meta, authors_c, emails_c, correlations)
        self.assertIn("John Smith", out)
        self.assertIn("<john.smith@acme.com>", out)
        self.assertIn("Marie Dubois", out)
        self.assertIn("(email not found)", out)
        # Administrator must not leak into the employees section
        self.assertNotIn("* Administrator", out)
        self.assertIn("2 personal email address(es)", out)
        self.assertIn("1 named target(s) without email", out)

    def test_target_and_counts_appear(self):
        meta = [{"Create Date": "2023:05:05 10:00:00"}] * 5
        out = self._build(meta, [], [], [])
        self.assertIn("Target             : acme.com", out)
        self.assertIn("Documents scanned  : 5", out)
        self.assertIn("Period             : 2023-05-05 -> 2023-05-05", out)
        self.assertIn("(none identified)", out)

    def test_software_and_gps_lines(self):
        meta = [
            {"Creator Tool": "Adobe Illustrator",
             "GPS Position": "48.8, 2.3"},
            {"Producer": "LaTeX"},
        ]
        out = self._build(meta, [], [], [])
        self.assertIn("Adobe Illustrator, LaTeX", out)
        self.assertIn("GPS-exposed      : 1 file(s)", out)

    def test_internal_hint_surfaces(self):
        meta = [{"Author": "WIN-DC01\\ops"}]
        out = self._build(meta, [], [], [])
        self.assertIn("Internal hints   : WIN-DC01", out)

    def test_no_ai_slop_tokens_in_output(self):
        meta = [{"Create Date": "2024:01:01 00:00:00"}]
        out = self._build(meta, [], [], [])
        for token in ("robust", "comprehensive", "powerful", "seamless",
                      "concerning", "significant", "elevate"):
            self.assertNotIn(token.lower(), out.lower(),
                             f"AI-slop token {token!r} leaked into brief")

    def test_no_em_or_en_dash_in_output(self):
        meta = [{"Create Date": "2024:01:01 00:00:00"},
                {"Modify Date": "2024:02:02 00:00:00"}]
        out = self._build(meta, [], [], [])
        self.assertNotIn("–", out)  # en-dash
        self.assertNotIn("—", out)  # em-dash


class TestDisplayBrief(unittest.TestCase):

    def test_empty_metadata_prints_no_data(self):
        with patch("sys.stdout", new_callable=StringIO) as out:
            md.display_brief([], [], None, "-")
        self.assertIn("No data.", out.getvalue())

    def test_dry_run_or_no_classified_prints_explanation(self):
        with patch("sys.stdout", new_callable=StringIO) as out:
            md.display_brief([{"Author": "John"}], [], None, "x")
        self.assertIn("No classification data", out.getvalue())

    def test_classified_tuple_drives_full_brief(self):
        with patch("sys.stdout", new_callable=StringIO) as out:
            md.display_brief(
                [{"Author": "John", "Create Date": "2024:01:01 00:00:00"}],
                [],
                (
                    [{"value": "John", "category": "real_human"}],
                    [{"value": "j@x.com", "category": "real_human"}],
                    [{"author": "John", "email": "j@x.com"}],
                ),
                "x.com",
            )
        content = out.getvalue()
        self.assertIn("BRIEF", content)
        self.assertIn("Target             : x.com", content)
        self.assertIn("<j@x.com>", content)


class TestCliBriefRequiresClassify(unittest.TestCase):

    def test_brief_without_classify_errors(self):
        with patch.object(md.sys, "argv",
                          ["prog", "-d", ".", "--brief"]), \
             patch("src.MetaDetective.MetaDetective.check_exiftool_installed"), \
             patch("src.MetaDetective.MetaDetective.show_banner"):
            with self.assertRaises(SystemExit) as cm:
                md.main()
            self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
