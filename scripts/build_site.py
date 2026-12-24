"""Build the static dashboard shell into the publish directory.

``build_site(web_dir, site_dir, config)`` renders the Jinja2 templates from
``web_dir/templates`` into ``site_dir`` and mirrors ``web_dir/static`` into
``site_dir/static``. ``config`` is either the parsed ``config/app.yml`` mapping
or a path to that YAML file.

The build is additive for everything outside ``static/`` and the rendered
HTML pages: generated API payloads under ``site/api/`` (written by the
collector) are never removed or overwritten. The output ``static/`` directory
is replaced as a whole so stale assets do not survive a rebuild.

Run from the repository root with::

    python3 scripts/build_site.py
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
    select_autoescape,
)

DEFAULT_WEB_DIR = "web"
DEFAULT_SITE_DIR = "site"
DEFAULT_CONFIG_PATH = "config/app.yml"
DEFAULT_WINDOW_DAYS = 7
WINDOW_OPTIONS = (7, 14)

_PAGE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_PAGE_PATH_RE = re.compile(r"^/(?:[A-Za-z0-9][A-Za-z0-9._-]*/)*$")
_BASE_PATH_RE = re.compile(r"^(?:/[A-Za-z0-9][A-Za-z0-9._-]*)+$")

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_SITE_DIR",
    "DEFAULT_WEB_DIR",
    "WINDOW_OPTIONS",
    "build_environment",
    "build_parser",
    "build_site",
    "load_app_config",
    "main",
    "validate_app_config",
]


def load_app_config(path: str | Path) -> dict[str, Any]:
    """Load ``config/app.yml`` from ``path`` and return the normalized config."""
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return validate_app_config(raw)


def validate_app_config(raw: Any) -> dict[str, Any]:
    """Validate and normalize the site config mapping.

    Raises:
        ValueError: if a required field is missing or has an invalid value.
    """
    if not isinstance(raw, Mapping):
        raise ValueError("app config must be a mapping")

    site_title = raw.get("site_title")
    if not isinstance(site_title, str) or not site_title.strip():
        raise ValueError("site_title must be a non-empty string")
    site_title = site_title.strip()

    raw_base_path = raw.get("base_path", "")
    if not isinstance(raw_base_path, str):
        raise ValueError("base_path must be a string (empty or a path like /sglang-ci)")
    stripped_base = raw_base_path.strip().strip("/")
    base_path = f"/{stripped_base}" if stripped_base else ""
    if base_path and not _BASE_PATH_RE.fullmatch(base_path):
        raise ValueError(
            f"base_path must be empty or a URL path prefix like /sglang-ci, got {raw_base_path!r}"
        )

    default_window_days = raw.get("default_window_days", DEFAULT_WINDOW_DAYS)
    if (
        isinstance(default_window_days, bool)
        or not isinstance(default_window_days, int)
        or default_window_days not in WINDOW_OPTIONS
    ):
        raise ValueError(
            f"default_window_days must be one of {list(WINDOW_OPTIONS)}, "
            f"got {default_window_days!r}"
        )

    raw_pages = raw.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise ValueError("pages must be a non-empty list of page mappings")

    pages: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for index, raw_page in enumerate(raw_pages):
        if not isinstance(raw_page, Mapping):
            raise ValueError(f"pages[{index}] must be a mapping")
        page_id = raw_page.get("id")
        label = raw_page.get("label")
        path = raw_page.get("path")
        if not isinstance(page_id, str) or not _PAGE_ID_RE.fullmatch(page_id):
            raise ValueError(
                f"pages[{index}].id must be a lowercase slug like nightly-ci, got {page_id!r}"
            )
        if page_id in seen_ids:
            raise ValueError(f"pages[{index}].id duplicates page id {page_id!r}")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"pages[{index}].label must be a non-empty string")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"pages[{index}].path must be a non-empty path string")
        normalized_path = path.strip()
        if not normalized_path.startswith("/"):
            normalized_path = f"/{normalized_path}"
        if not normalized_path.endswith("/"):
            normalized_path = f"{normalized_path}/"
        if normalized_path == "/" or not _PAGE_PATH_RE.fullmatch(normalized_path):
            raise ValueError(
                f"pages[{index}].path must be a non-root path like /nightly-ci/, "
                f"got {path!r}"
            )
        pages.append({"id": page_id, "label": label.strip(), "path": normalized_path})
        seen_ids.add(page_id)

    return {
        "site_title": site_title,
        "base_path": base_path,
        "default_window_days": default_window_days,
        "pages": pages,
    }


def build_environment(web_dir: str | Path) -> Environment:
    """Return the Jinja2 environment used to render the site templates.

    Templates use ``StrictUndefined`` (a missing context variable is an error,
    not an empty string) and autoescaping for HTML.
    """
    templates_dir = Path(web_dir) / "templates"
    if not templates_dir.is_dir():
        raise FileNotFoundError(f"templates directory not found: {templates_dir}")
    return Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "htm", "xml"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def _base_context(
    config: Mapping[str, Any], page_id: str | None
) -> dict[str, Any]:
    """Build the shared template context for one rendered page."""
    base_path = config["base_path"]
    pages = [
        {
            "id": page["id"],
            "label": page["label"],
            "path": page["path"],
            "href": f"{base_path}{page['path']}",
            "active": page["id"] == page_id,
        }
        for page in config["pages"]
    ]
    app_config = {
        "site_title": config["site_title"],
        "base_path": base_path,
        "default_window_days": config["default_window_days"],
        "window_options": list(WINDOW_OPTIONS),
        "pages": [
            {"id": page["id"], "label": page["label"], "path": page["path"]}
            for page in config["pages"]
        ],
    }
    return {
        "site_title": config["site_title"],
        "base_path": base_path,
        "default_window_days": config["default_window_days"],
        "window_options": list(WINDOW_OPTIONS),
        "pages": pages,
        "page_id": page_id or "not-found",
        "app_config": app_config,
    }


def _render_root_redirect(config: Mapping[str, Any]) -> str:
    """Return the small root ``index.html`` that redirects to the first page."""
    first_page = config["pages"][0]
    target = f"{config['base_path']}{first_page['path']}"
    target_attr = html.escape(target, quote=True)
    title = html.escape(config["site_title"], quote=True)
    label = html.escape(first_page["label"], quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'  <meta http-equiv="refresh" content="0; url={target_attr}">\n'
        f'  <link rel="canonical" href="{target_attr}">\n'
        f"  <title>{title}</title>\n"
        "</head>\n"
        "<body>\n"
        f'  <p>Redirecting to <a href="{target_attr}">{label}</a>…</p>\n'
        "</body>\n"
        "</html>\n"
    )


def _replace_static(source: Path, target: Path) -> None:
    """Replace ``target`` with a fresh recursive copy of ``source``."""
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)


def build_site(
    web_dir: str | Path,
    site_dir: str | Path,
    config: Mapping[str, Any] | str | Path,
) -> None:
    """Render the site shell into ``site_dir``.

    Args:
        web_dir: source directory containing ``templates/`` and ``static/``.
        site_dir: output directory; existing files outside ``static/`` (such as
            ``api/`` payloads) are preserved.
        config: parsed app config mapping or a path to ``config/app.yml``.

    Raises:
        TypeError: if the config is neither a mapping nor a path.
        ValueError: if the config is invalid.
        FileNotFoundError: if the templates or static directory is missing.
        jinja2.TemplateError: if a template cannot be rendered.
    """
    if isinstance(config, (str, Path)):
        normalized = load_app_config(config)
    elif isinstance(config, Mapping):
        normalized = validate_app_config(config)
    else:
        raise TypeError("config must be a mapping or a path to app.yml")

    web_path = Path(web_dir)
    site_path = Path(site_dir)
    static_dir = web_path / "static"
    if not static_dir.is_dir():
        raise FileNotFoundError(f"static directory not found: {static_dir}")

    env = build_environment(web_path)

    # Render everything in memory first so a template error does not leave a
    # half-written site behind.
    rendered: list[tuple[Path, str]] = []
    for page in normalized["pages"]:
        template = env.get_template(f"{page['id']}.html")
        context = _base_context(normalized, page["id"])
        segments = [segment for segment in page["path"].split("/") if segment]
        rendered.append(
            (site_path.joinpath(*segments, "index.html"), template.render(**context))
        )
    not_found = env.get_template("404.html").render(**_base_context(normalized, None))
    rendered.append((site_path / "404.html", not_found))
    rendered.append((site_path / "index.html", _render_root_redirect(normalized)))

    site_path.mkdir(parents=True, exist_ok=True)
    _replace_static(static_dir, site_path / "static")
    for output_path, document in rendered:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(document, encoding="utf-8", newline="\n")


def build_parser() -> argparse.ArgumentParser:
    """Return the CLI argument parser for ``scripts/build_site.py``."""
    parser = argparse.ArgumentParser(
        prog="build_site.py",
        description="Render the static dashboard shell into the site directory.",
    )
    parser.add_argument(
        "--web",
        default=DEFAULT_WEB_DIR,
        help=f"web source directory (default: {DEFAULT_WEB_DIR})",
    )
    parser.add_argument(
        "--site",
        default=DEFAULT_SITE_DIR,
        help=f"output site directory (default: {DEFAULT_SITE_DIR})",
    )
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help=f"site config YAML (default: {DEFAULT_CONFIG_PATH})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns 0 on success and 1 on a build error."""
    args = build_parser().parse_args(argv)
    try:
        config = load_app_config(args.config)
        build_site(Path(args.web), Path(args.site), config)
    except (OSError, TypeError, ValueError, TemplateError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Built site in {args.site}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
