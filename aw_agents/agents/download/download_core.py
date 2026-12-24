"""
Download Agent: Smart content downloader with context-aware naming and intelligent link handling.

This agent can download content from URLs with special handling for:
- Indirect download links (landing pages with actual download links)
- Scientific papers (PDFs from various sources)
- Data from HuggingFace, Kaggle, GitHub
- Context-aware file naming based on conversation context
"""

from email.message import Message
from email.utils import collapse_rfc2231_value
from pathlib import Path, PureWindowsPath
from typing import Optional, Union, List, Dict, Any, TYPE_CHECKING
from collections.abc import Iterable
from urllib.parse import urlparse, urljoin
import filecmp
import itertools
import mimetypes
import os
import re
import stat
import tempfile
import unicodedata

import requests
from bs4 import BeautifulSoup
from graze import clean_filename

# Import routing from aw package
if TYPE_CHECKING:
    from aw.routing import ExtensionRouter

try:
    from aw.routing import ExtensionRouter as _ExtensionRouter
except ImportError:
    # Fallback if aw.routing not available
    _ExtensionRouter = None


# Extensions that should be treated as placeholders and replaced when better
# information becomes available from response headers or sniffed bytes.
PLACEHOLDER_EXTENSIONS = {".bin", ".tmp", ".dat", ".download"}

# What servers call a file they know nothing about: GitHub serves every raw text file as
# text/plain. The name of the file says more.
VAGUE_CONTENT_TYPES = {
    "",
    "text/plain",
    "application/octet-stream",
    "binary/octet-stream",
}

# An address that ends in one of these may make the file rather than be the file: when the
# server says what the file is, that counts.
SERVER_PAGE_EXTENSIONS = {
    ".action",
    ".ashx",
    ".asp",
    ".aspx",
    ".cfm",
    ".cgi",
    ".do",
    ".jsp",
    ".php",
    ".xhtml",
}


# What many kinds of file are inside: a .docx is a zip, a .tgz is a gzip.
CONTAINER_EXTENSIONS = {".gz", ".zip"}


# A longer header names no file: real ones are far shorter, and parsing slows with length.
MAX_CONTENT_DISPOSITION_CHARS = 4096
MAX_FILENAME_BYTES = 255  # what most file systems store


# One or two plain, short suffixes, such as '.pdf' or '.tar.gz'.
_EXTENSION_RE = re.compile(r"(?:\.[A-Za-z0-9_+-]{1,16}){1,2}")

# One that tells the type of a file, not a part of a name such as 'v1.2-beta'.
_TYPE_EXTENSION_RE = re.compile(
    r"\.([a-z][a-z0-9]{0,11}|x_[bt]|7z|2bit|3dm|3ds|3g[p2]|3mf)"
)


def _normalize_extension(extension: Optional[str]) -> Optional[str]:
    """
    Return a cleaned extension or None if it's unusable.

    >>> _normalize_extension('pdf'), _normalize_extension('.bin'), _normalize_extension('.a:b')
    ('.pdf', None, None)
    """

    if not extension:
        return None

    if not extension.startswith("."):
        extension = f".{extension}"

    if extension.lower() in PLACEHOLDER_EXTENSIONS:
        return None

    return extension if _EXTENSION_RE.fullmatch(extension) else None


def _file_extension(name: str) -> Optional[str]:
    """
    The extension that a file name or the path of an address gives, or None.

    >>> _file_extension('/raw/Data.CSV'), _file_extension('notes.ipynb')
    ('.csv', '.ipynb')
    >>> [_file_extension(x) for x in ('/v1.2', '/v2.0-beta', '/get', '/x.bin')]
    [None, None, None, None]
    """
    extension = _normalize_extension(Path(name).suffix.lower())
    return extension if _TYPE_EXTENSION_RE.fullmatch(extension or "") else None


def _name_stem(name: str) -> str:
    """
    A file name without its extension.

    >>> _name_stem('data.csv'), _name_stem('get.bin'), _name_stem('LICENSE-2.0')
    ('data', 'get', 'LICENSE-2.0')
    """
    path = Path(name)
    is_extension = (
        _file_extension(name) or path.suffix.lower() in PLACEHOLDER_EXTENSIONS
    )
    return path.stem if is_extension else name


def _says_less_than(extension: str, name: str) -> bool:
    """
    Whether an extension found for a whole name adds nothing to how that name ends.

    >>> _says_less_than('.txt', 'git.1'), _says_less_than('.zip', 'x.zip.001')
    (True, True)
    >>> _says_less_than('.pdf', '2103.00020'), _says_less_than('.txt', 'LICENSE')
    (False, False)
    """
    end = Path(name).suffix
    if not _normalize_extension(end) or _file_extension(name):
        return False
    is_part = re.fullmatch(r"\.\d{3}", end)  # of an archive cut in pieces
    return extension == ".txt" or bool(is_part and extension in CONTAINER_EXTENSIONS)


def _get_home_downloads() -> Path:
    """Get the system-independent Downloads folder."""
    return Path.home() / "Downloads"


# Zero-width non-joiner and joiner: Persian, Sinhala and Bengali, among others, spell
# with them.
_JOINERS = "\u200c\u200d"


def _sanitize_filename(name: str, max_length: int = 200) -> str:
    """
    Sanitize a string to be a valid filename, never a hidden one.

    >>> _sanitize_filename("My Document"), _sanitize_filename(".config")
    ('My_Document', 'config')
    """
    # Replace invalid characters with underscores
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    # Replace multiple spaces/underscores with single underscore
    name = re.sub(r"[\s_]+", "_", name)
    # Drop control and other invisible characters, but not the joiners that words need
    name = "".join(
        c
        for c in name
        if c in _JOINERS or unicodedata.category(c) not in ("Cc", "Cf", "Cs")
    )
    # Remove leading/trailing underscores, and leading dots
    name = name.lstrip("._" + _JOINERS).rstrip("_" + _JOINERS)
    # Limit length
    if len(name) > max_length:
        name = name[:max_length]
    return name


def _clean_last_part(name: str) -> str:
    """
    The last part of a name that comes from outside, as a valid filename or ''.

    >>> _clean_last_part('../a/My Report.pdf'), _clean_last_part('..')
    ('My_Report.pdf', '')
    """
    name = name.encode(
        errors="ignore"
    ).decode()  # half a surrogate pair is no character
    last_part = _shorten_filename(re.split(r"[/\\]", name)[-1])  # with its extension
    return _sanitize_filename(clean_filename(last_part), max_length=MAX_FILENAME_BYTES)


def _filename_from_content_disposition(content_disposition: str) -> str:
    """
    The file name a server suggests, as a clean last part; '' when it gives none.

    >>> _filename_from_content_disposition('attachment; filename="a/My Report.pdf"')
    'My_Report.pdf'
    >>> _filename_from_content_disposition("attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf")
    'résumé.pdf'
    >>> _filename_from_content_disposition('inline')
    ''

    `filename*`, which can spell any name, comes before `filename` (RFC 6266).
    """
    if len(content_disposition) > MAX_CONTENT_DISPOSITION_CHARS:
        return ""
    header = Message()
    header["Content-Disposition"] = content_disposition
    try:
        params = header.get_params([], header="content-disposition")
        names = [value for key, value in params if key.lower() == "filename"]
        names.sort(key=lambda value: not isinstance(value, tuple))  # `filename*`
        names = [collapse_rfc2231_value(name).strip() for name in names]
    except (TypeError, ValueError):  # what `email` raises on a broken `filename*`
        return ""
    return next(filter(None, map(_clean_last_part, names)), "")


def _content_disposition(response: requests.Response) -> str:
    """The Content-Disposition header of a response, the first when it has several."""
    all_headers = getattr(response.raw, "headers", None)
    if hasattr(all_headers, "getlist"):  # `response.headers` joins them with a comma
        for value in all_headers.getlist("content-disposition"):
            return value
    return response.headers.get("content-disposition", "")


def _split_extension(name: str) -> tuple[str, str]:
    """
    A file name as its stem and its extension, '' when it has none.

    >>> _split_extension('data.csv'), _split_extension('a.tar.gz'), _split_extension('LICENSE')
    (('data', '.csv'), ('a', '.tar.gz'), ('LICENSE', ''))
    """
    extension = Path(name).suffix
    if not _EXTENSION_RE.fullmatch(extension):
        return name, ""
    stem = name.removesuffix(extension)
    if stem.endswith(".tar"):
        stem, extension = stem.removesuffix(".tar"), ".tar" + extension
    return stem, extension


def _shorten_filename(name: str, max_bytes: int = MAX_FILENAME_BYTES) -> str:
    """
    Cut a name to what a file system stores, keeping its extension.

    >>> _shorten_filename('abcdef.pdf', 8), _shorten_filename('éé.pdf', 7)
    ('abcd.pdf', 'é.pdf')
    """
    stem, extension = _split_extension(name)
    room = max_bytes - len(extension)
    return stem.encode()[:room].decode(errors="ignore") + extension


def _numbered(name: str, number: int) -> str:
    """
    The name with a number before its extension, no longer than a file system stores.

    >>> _numbered('data.csv', 2), _numbered('data.tar.gz', 3), _numbered('LICENSE', 2)
    ('data_2.csv', 'data_3.tar.gz', 'LICENSE_2')
    """
    stem, extension = _split_extension(name)
    end = f"_{number}{extension}"
    return stem.encode()[: MAX_FILENAME_BYTES - len(end)].decode(errors="ignore") + end


def _same_content(content: Path, path: Path) -> bool:
    """
    Whether `path` is a file with this content. An empty one may be a claimed name, and
    a link may lead anywhere: neither counts.
    """
    try:
        return (
            path.is_file()
            and not path.is_symlink()
            and path.stat().st_size > 0
            and filecmp.cmp(content, path, shallow=False)
        )
    except OSError:  # not readable
        return False


def _claim_path(path: Path, content: Path) -> tuple[Path, Optional[int]]:
    """
    `path`, or else its first numbered variant, that is free or already holds `content`;
    and the mode of the file made for a free one, else None.

    A free one is created at once, empty, so that no other download takes it.
    """
    for number in itertools.count(1):
        candidate = path
        if number > 1:
            candidate = path.with_name(_numbered(path.name, number))
        try:
            with candidate.open("x") as f:
                return candidate, os.fstat(f.fileno()).st_mode
        except FileExistsError:
            pass
        except PermissionError:
            if not candidate.exists():
                raise
            # a folder with that name, on Windows
        if _same_content(content, candidate):
            return candidate, None


def _save(
    chunks: Iterable[bytes], path: Path, *, overwrite: bool = False
) -> tuple[Path, bool]:
    """
    Write `chunks` to a file. Returns its path: `path`, or a numbered variant of it when
    another file is there, unless `overwrite`; and whether it was written: a file that
    already holds the content is left as it is.

    The file gets its content once it is complete: a failure leaves nothing behind.
    """
    handle, part_name = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".part")
    part = Path(part_name)
    created = False
    final = path
    try:
        with os.fdopen(handle, "wb") as f:
            for chunk in chunks:
                f.write(chunk)
        if overwrite:
            final = path.resolve()  # once: a link may be pointed elsewhere at any time
            created = not final.exists()
            with final.open("ab") as f:  # raises when the file may not be written
                mode = os.fstat(f.fileno()).st_mode
        else:
            # a new file: a link found there later is somebody else's, and not followed
            final, mode = _claim_path(path, part)
            created = mode is not None
        if mode is not None:
            part.chmod(stat.S_IMODE(mode))
            os.replace(part, final)
            created = False
    finally:
        part.unlink(missing_ok=True)
        if created:
            final.unlink(missing_ok=True)
    return path if overwrite else final, mode is not None


def _is_plain(name: Union[str, Path]) -> bool:
    """
    Whether a path only goes down from where it starts, on any system.

    >>> _is_plain("papers/new"), _is_plain("*.pdf")
    (True, True)
    >>> _is_plain("1:1 notes.csv")  # on Windows, the disk "1:"
    True
    >>> [_is_plain(x) for x in ("a/../b", "/etc", "~/x", "C:x", r"\\\\host\\share")]
    [False, False, False, False, False]
    """
    if os.name == "nt" and ":" in str(name):  # there, it names a stream of a file
        return False
    name = re.sub(r"^[^A-Za-z/\\]:", "_", str(name))  # "1:" is no disk elsewhere
    path = PureWindowsPath(name)  # reads both kinds of separator
    return not (path.anchor or ".." in path.parts or path.parts[:1] == ("~",))


def _path_inside(folder: Path, filename: Union[str, Path]) -> Path:
    """
    The path of `filename` in `folder`; raises if it is outside, links followed.

    >>> _path_inside(Path("downloads"), "../x.pdf")
    Traceback (most recent call last):
      ...
    ValueError: The file name '../x.pdf' leads outside the download folder
    """
    path = folder / filename
    resolved, resolved_folder = path.resolve(), folder.resolve()
    if resolved == resolved_folder:
        raise ValueError(f"{str(filename)!r} is the download folder, not a file name")
    if not resolved.is_relative_to(resolved_folder):
        raise ValueError(
            f"The file name {str(filename)!r} leads outside the download folder"
        )
    return path


def _infer_extension_from_content_type(content_type: str) -> str:
    """
    Infer file extension from content type.

    >>> _infer_extension_from_content_type('application/pdf')
    '.pdf'
    >>> _infer_extension_from_content_type('text/html')
    '.html'
    """
    ext = mimetypes.guess_extension(content_type.split(";")[0].strip())
    return ext or ""


def _is_likely_landing_page(response: requests.Response) -> bool:
    """
    Check if response is likely a landing page rather than direct content.

    Returns True if:
    - Content type is HTML
    - Content is relatively small (< 1MB)
    - Contains common download link patterns
    """
    content_type = response.headers.get("content-type", "").lower()

    if "text/html" not in content_type:
        return False

    # If HTML is very large, it's probably the actual content
    if len(response.content) > 1_000_000:
        return False

    # Look for download link patterns
    soup = BeautifulSoup(response.content, "html.parser")

    # Common patterns for download links
    download_patterns = [
        "download",
        "get file",
        "direct link",
        "pdf",
        ".zip",
        ".tar",
        ".csv",
        ".json",
    ]

    # Check links and buttons
    links = soup.find_all(["a", "button"])
    for link in links:
        text = link.get_text().lower()
        href = link.get("href", "").lower()

        if any(pattern in text or pattern in href for pattern in download_patterns):
            return True

    return False


def _find_download_link(url: str, response: requests.Response) -> Optional[str]:
    """
    Try to find the actual download link from a landing page.

    Returns the most likely download URL, or None if not found.
    """
    soup = BeautifulSoup(response.content, "html.parser")

    # Priority patterns for download links
    priority_patterns = [
        (r"\.pdf$", 10),  # Direct PDF links
        (r"download", 8),
        (r"\.zip$", 7),
        (r"\.tar\.gz$", 7),
        (r"\.csv$", 6),
        (r"\.json$", 6),
        (r"/raw/", 5),  # GitHub raw links
        (r"/blob/", 3),  # GitHub blob (need to convert to raw)
    ]

    candidates = []

    for link in soup.find_all("a", href=True):
        href = link.get("href", "")
        text = link.get_text().lower()

        # Make absolute URL
        abs_url = urljoin(url, href)

        # Score this link
        score = 0
        for pattern, points in priority_patterns:
            if re.search(pattern, abs_url.lower()) or re.search(pattern, text):
                score += points

        if score > 0:
            candidates.append((score, abs_url))

    if candidates:
        # Return highest scoring candidate
        candidates.sort(reverse=True)
        return candidates[0][1]

    return None


def _handle_github_url(url: str) -> str:
    """
    Convert GitHub blob URLs to raw URLs for direct download.

    >>> _handle_github_url('https://github.com/user/repo/blob/main/file.pdf')
    'https://raw.githubusercontent.com/user/repo/main/file.pdf'
    """
    if "github.com" in url and "/blob/" in url:
        # Convert blob to raw
        url = url.replace("github.com", "raw.githubusercontent.com")
        url = url.replace("/blob/", "/")
    return url


def _handle_huggingface_url(url: str) -> str:
    """
    Ensure HuggingFace URLs point to direct download.

    >>> _handle_huggingface_url('https://huggingface.co/datasets/user/dataset/blob/main/data.csv')
    'https://huggingface.co/datasets/user/dataset/resolve/main/data.csv'
    """
    if "huggingface.co" in url and "/blob/" in url:
        # Convert blob to resolve for direct download
        url = url.replace("/blob/", "/resolve/")
    return url


def _remove_url_crap(url: str) -> str:
    url = url.replace("?utm_source=chatgpt.com", "")
    url = url.replace("&utm_source=chatgpt.com", "")
    return url


def _leads_outside(name: Union[str, Path]) -> ValueError:
    return ValueError(f"{str(name)!r} leads outside the download folder")


class DownloadEngine:
    """
    Core download engine with smart link handling and context-aware naming.

    >>> engine = DownloadEngine()
    >>> # engine.download("https://example.com/paper.pdf", context="Important ML Paper")
    """

    def __init__(
        self,
        default_download_dir: Optional[Union[str, Path]] = None,
        *,
        user_agent: str = "DownloadAgent/1.0",
        timeout: int = 30,
        max_redirects: int = 5,
        extension_router: Optional["ExtensionRouter"] = None,
        confined: bool = False,
    ):
        """
        Initialize the download agent.

        Args:
            default_download_dir: Default directory for downloads (default: ~/Downloads)
            user_agent: User agent string for HTTP requests
            timeout: Request timeout in seconds
            max_redirects: Maximum number of redirects to follow
            extension_router: Custom extension router (uses default if None)
            confined: Keep to the default directory: `download_dir`, `filename` and
                patterns only go down from it (no "..", "~" or absolute path)
        """
        self.default_download_dir = Path(default_download_dir or _get_home_downloads())
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.confined = confined

        # Initialize extension router
        # (None when aw.routing is not available)
        self._default_router = _ExtensionRouter() if _ExtensionRouter else None
        self.extension_router = extension_router or self._default_router

        # Session for requests
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent})

    def resolve_dir(self, download_dir: Optional[Union[str, Path]] = None) -> Path:
        """
        The directory a caller's `download_dir` means (default: the default directory).

        >>> engine = DownloadEngine("downloads", confined=True)
        >>> engine.resolve_dir("papers").as_posix()
        'downloads/papers'
        >>> engine.resolve_dir("../papers")
        Traceback (most recent call last):
          ...
        ValueError: '../papers' leads outside the download folder
        """
        if not download_dir:
            return self.default_download_dir
        if not self.confined:
            return Path(download_dir)
        self.check_name(download_dir)
        folder = self.default_download_dir / download_dir
        if not self.allows(folder):  # by a link
            raise _leads_outside(download_dir)
        return folder

    def check_name(self, name: Union[str, Path]) -> None:
        """Raise if a caller may not use this folder, file name or pattern."""
        if self.confined and not _is_plain(name):
            raise _leads_outside(name)

    def allows(self, path: Path) -> bool:
        """Whether a caller may reach `path`, links followed."""
        return not self.confined or path.resolve().is_relative_to(
            self.default_download_dir.resolve()
        )

    def _resolve_download_url(self, url: str) -> tuple[str, Optional[str]]:
        """
        Resolve the actual download URL, handling landing pages.

        Returns:
            (download_url, warning_message)
        """
        # Handle special domains
        url = _handle_github_url(url)
        url = _handle_huggingface_url(url)

        # Make initial request
        try:
            response = self.session.head(
                url, timeout=self.timeout, allow_redirects=True
            )

            # If HEAD doesn't work, try GET with streaming
            if response.status_code >= 400:
                response = self.session.get(
                    url, timeout=self.timeout, stream=True, allow_redirects=True
                )
        except Exception as e:
            return (
                url,
                f"Warning: Could not verify URL ({e}). Will attempt download anyway.",
            )

        # Check if this is a landing page
        if _is_likely_landing_page(response):
            # Try to find actual download link
            actual_url = _find_download_link(url, response)

            if actual_url:
                return (
                    actual_url,
                    f"Detected landing page, found download link: {actual_url}",
                )
            else:
                return (
                    url,
                    "Warning: This appears to be a landing page, but couldn't find download link. Please verify.",
                )

        return url, None

    def _has_default_router(self) -> bool:
        """Whether no router was given: one that was is a rule of the caller's own."""
        return self.extension_router is self._default_router

    def _detect_extension(
        self,
        url: str,
        content_type: str = "",
        *,
        content: bytes = b"",
        server_filename: str = "",
        explicit_extension: Optional[str] = None,
    ) -> Optional[str]:
        """
        The extension for what a URL gives, or None when nothing tells.

        A router of the caller's own has the last word, unless it answers with a
        placeholder such as `.bin`. The default one is weighed against the names: a vague
        type (`VAGUE_CONTENT_TYPES`) gives way to the name of the file, and an address
        that names no file gives way to the type.

        >>> engine = DownloadEngine()
        >>> engine._detect_extension('https://e.org/data.csv', 'text/plain')
        '.csv'
        >>> engine._detect_extension('https://e.org/export.php', 'text/csv')
        '.csv'
        """
        bare_type = content_type.split(";")[0].strip().lower()
        is_vague = bare_type in VAGUE_CONTENT_TYPES

        def route(url):
            if not self.extension_router:
                return _normalize_extension(explicit_extension)
            found = self.extension_router(
                url=url,
                content=content,
                content_type=content_type,
                explicit_extension=explicit_extension,
            )
            return _normalize_extension(found)

        is_default = self._has_default_router()
        if explicit_extension or not is_default:
            routed = route(url)
            if routed:
                return routed

        from_url = _file_extension(urlparse(url).path)
        if from_url in SERVER_PAGE_EXTENSIONS and not is_vague:
            from_url = None
        from_name = _file_extension(server_filename) or from_url
        from_type = _normalize_extension(_infer_extension_from_content_type(bare_type))
        routed = route(url if from_url else "") if is_default else None
        if from_name and from_type in CONTAINER_EXTENSIONS:
            from_type = None
        is_news = routed not in (from_url, from_type)  # e.g. told by the content
        if is_news and routed in CONTAINER_EXTENSIONS and (from_name or from_type):
            routed = None
        if is_vague:
            return (routed if is_news else None) or from_name or from_type
        return routed or from_type or from_name

    def _generate_filename(
        self,
        url: str,
        context: Optional[str] = None,
        response: Optional[requests.Response] = None,
        explicit_extension: Optional[str] = None,
    ) -> str:
        """
        Generate a good filename based on context and URL.

        Priority:
        1. Context provided by user
        2. Content-Disposition header
        3. URL path
        4. Fallback to URL-based name

        The server's name is reduced to its last part and cleaned.
        For the extension, see `_detect_extension`.
        """
        return "".join(
            self._generate_name_parts(url, context, response, explicit_extension)
        )

    def _generate_name_parts(
        self,
        url: str,
        context: Optional[str] = None,
        response: Optional[requests.Response] = None,
        explicit_extension: Optional[str] = None,
    ) -> tuple[str, str]:
        """
        The file name of `_generate_filename`, as its stem and its extension: another
        extension, when the content tells it, takes the place of the second.
        """
        content_type = server_filename = ""
        if response:
            content_type = response.headers.get("content-type", "")
            server_filename = _filename_from_content_disposition(
                _content_disposition(response)
            )

        def split(name):
            stem = _name_stem(name)
            return stem, name[len(stem) :]

        name = _sanitize_filename(context) if context else ""

        # The server's name is complete (it has its extension)
        if server_filename and not name:
            return split(server_filename)

        path = urlparse(url).path
        in_address = _clean_last_part(path.rstrip("/"))
        extension = (
            self._detect_extension(
                url,
                content_type,
                server_filename=server_filename,
                explicit_extension=explicit_extension,
            )
            or _normalize_extension(Path(path).suffix)
            or _normalize_extension(Path(server_filename).suffix)
            or ".bin"
        )
        if not name:
            is_guess = self._has_default_router() and not explicit_extension
            if is_guess and _says_less_than(extension, in_address):
                return split(in_address)
            name = _name_stem(in_address) or "download"

        return split(name) if name.endswith(extension) else (name, extension)

    def _ensure_extension_matches_content(
        self,
        filename: str,
        *,
        url: str,
        response: Optional[requests.Response],
        content_sample: bytes,
        user_supplied: bool,
        stem: Optional[str] = None,
    ) -> tuple[str, Optional[str]]:
        """
        Make sure the filename extension aligns with detected content type.

        `stem` is the part of a generated name that stays (default: all but its extension).

        Returns the (maybe updated) filename and an optional warning message.
        """

        if response is None:
            return filename, None

        detected_extension = self._detect_extension(
            url,
            response.headers.get("content-type", ""),
            content=content_sample,
            server_filename=_filename_from_content_disposition(
                _content_disposition(response)
            ),
        )

        if not detected_extension:
            return filename, None

        current_ext = Path(filename).suffix
        if current_ext.lower() == detected_extension.lower():
            return filename, None

        can_replace = (
            not user_supplied
            or not current_ext
            or current_ext.lower() in PLACEHOLDER_EXTENSIONS
        )

        if not can_replace:
            return filename, None

        path = Path(filename)
        whole_stem = _name_stem(path.name)
        if (
            self._has_default_router()
            and stem == whole_stem
            and _says_less_than(detected_extension, path.name)
        ):
            return filename, None

        new_filename = str(path.with_name((stem or whole_stem) + detected_extension))
        content_type = response.headers.get("content-type")
        warning = (
            "Adjusted filename extension to match detected content type"
            f" ({content_type or 'unknown'}): {filename} -> {new_filename}"
        )
        return new_filename, warning

    def download(
        self,
        url: str,
        *,
        context: Optional[str] = None,
        download_dir: Optional[Union[str, Path]] = None,
        filename: Optional[str] = None,
        force_redownload: bool = False,
    ) -> Dict[str, Any]:
        """
        Download content from a URL with smart handling.

        Args:
            url: URL to download from
            context: Context about the content (used for filename generation)
            download_dir: Directory to download to (default: self.default_download_dir)
            filename: Override automatic filename generation (a name inside
                the download folder; a subfolder in it is made when missing)
            force_redownload: Replace a file that already has the name. A new file takes
                its place once it is complete; nothing is written into the old one. By
                default the old file is left, and this one gets a number (`x_2.pdf`)

        Returns:
            Dictionary with:
                - 'path': Path to downloaded file
                - 'url': Final URL downloaded from
                - 'warnings': List of warning messages
                - 'metadata': Additional metadata

        Example:
            >>> engine = DownloadEngine()
            >>> # result = engine.download("https://example.com/paper.pdf", context="ML Paper")
            >>> # print(result['path'])
        """
        target_dir = self.resolve_dir(download_dir)
        if filename:
            self.check_name(filename)

        url = _remove_url_crap(url)

        warnings = []

        # Resolve actual download URL
        final_url, warning = self._resolve_download_url(url)
        if warning:
            warnings.append(warning)

        # Generate filename if not provided
        user_provided_filename = bool(filename)
        stem = None
        if not filename:
            # Need to make a request to get headers for filename generation
            try:
                head_response = self.session.head(final_url, timeout=self.timeout)
                parts = self._generate_name_parts(final_url, context, head_response)
            except Exception:
                parts = self._generate_name_parts(final_url, context, None)
            stem, filename = parts[0], "".join(parts)

        try:
            # Before an extension is added: "..", with one, would be a file name
            if user_provided_filename and Path(filename).name in ("", ".."):
                raise ValueError(f"{str(filename)!r} is a folder, not a file name")

            # Download
            response = self.session.get(final_url, timeout=self.timeout, stream=True)
            response.raise_for_status()

            chunk_iter = response.iter_content(chunk_size=8192)
            first_chunk = next(chunk_iter, b"")

            filename, extension_warning = self._ensure_extension_matches_content(
                filename,
                url=final_url,
                response=response,
                content_sample=first_chunk,
                user_supplied=user_provided_filename,
                stem=stem,
            )
            if extension_warning:
                warnings.append(extension_warning)

            if not user_provided_filename:
                filename = _shorten_filename(filename)
            named_path = _path_inside(target_dir, filename)
            if not self.allows(
                named_path
            ):  # a link may have come since the first check
                raise _leads_outside(filename)
            target_dir.mkdir(parents=True, exist_ok=True)
            named_path.parent.resolve().mkdir(parents=True, exist_ok=True)
            file_path, written = _save(
                itertools.chain([first_chunk], chunk_iter),
                named_path,
                overwrite=force_redownload,
            )
            if file_path != named_path:
                done = "Saved as" if written else "Already there as"
                warnings.append(
                    f"{done} {file_path.name}: another {named_path.name} was there"
                )

            metadata = {
                "content_type": response.headers.get("content-type"),
                "content_length": response.headers.get("content-length"),
                "final_url": final_url,
            }

            return {
                "path": str(file_path),
                "url": final_url,
                "warnings": warnings,
                "metadata": metadata,
            }

        except Exception as e:
            raise RuntimeError(f"Failed to download {final_url}: {e}") from e

    def download_multiple(
        self,
        urls: List[str],
        *,
        contexts: Optional[List[str]] = None,
        download_dir: Optional[Union[str, Path]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Download multiple URLs.

        Args:
            urls: List of URLs to download
            contexts: Optional list of contexts (same length as urls)
            download_dir: Directory to download to

        Returns:
            List of result dictionaries (one per URL)
        """
        if contexts is None:
            contexts = [None] * len(urls)

        if len(contexts) != len(urls):
            raise ValueError("contexts must be same length as urls")

        results = []
        for url, context in zip(urls, contexts):
            try:
                result = self.download(url, context=context, download_dir=download_dir)
                results.append(result)
            except Exception as e:
                results.append(
                    {
                        "path": None,
                        "url": url,
                        "warnings": [f"Failed: {e}"],
                        "metadata": {},
                    }
                )

        return results


# Convenience function
def download_content(
    url: str,
    *,
    context: Optional[str] = None,
    download_dir: Optional[Union[str, Path]] = None,
) -> str:
    """
    Convenience function to download a single URL and return the path.

    Example:
        >>> # path = download_content("https://example.com/file.pdf", context="Important doc")
    """
    engine = DownloadEngine(default_download_dir=download_dir)
    result = engine.download(url, context=context)
    return result["path"]
