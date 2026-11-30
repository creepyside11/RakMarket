"""Select a complete RakMarket source tree before importing the application.

Bothost may bind-mount its Git checkout over /app. The Docker image keeps a
complete copy under /opt/rakmarket; an incomplete mount must never shadow it.
"""
import os
import re
import sys
from pathlib import Path


IMAGE_ROOT = Path("/opt/rakmarket")
MOUNT_ROOT = Path("/app")
REQUIRED_FILES = (
    "rakmarket/__init__.py", "rakmarket/app.py", "rakmarket/config.py",
    "rakmarket/store.py", "rakmarket/schema.sql", "rakmarket/bot.py",
    "rakmarket/crypto.py", "rakmarket/security.py", "rakmarket/release.py", "rakmarket/avatar.py", "rakmarket/servers.py",
    "web/index.html", "web/style.css", "web/app.js", "web/icons.svg", "web/logo.webp",
    *(f"web/backgrounds/{name}.webp" for name in ("market", "sell", "orders", "wallet", "profile", "admin", "seller", "reviews", "listing", "topup", "secure", "support", "servers", "search", "levels", "history", "avatar", "feedback")),
)


def source_version(root):
    """Return the version only for a complete, matching package and web tree."""
    try:
        # stat() can itself raise PermissionError on Bothost's host-mounted
        # directories. Reject that candidate instead of aborting startup.
        for name in REQUIRED_FILES:
            path = root / name
            if not path.is_file() or not os.access(path, os.R_OK):
                return None
        release = (root / "rakmarket/release.py").read_text(encoding="utf-8")
        match = re.search(r'^RELEASE\s*=\s*"((\d{4})\.(\d{2})\.(\d{2})-r(\d+))"', release, re.M)
        if not match:
            return None
        html = (root / "web/index.html").read_text(encoding="utf-8")
        if f'name="rakmarket-release" content="{match.group(1)}"' not in html:
            return None
        return tuple(int(n) for n in match.groups()[1:])
    except PermissionError:
        print(f"RakMarket: inaccessible source candidate {root}; trying image copy", file=sys.stderr, flush=True)
        return None
    except (OSError, UnicodeError):
        return None


def canonical(root):
    try:
        return root.resolve()
    except (OSError, RuntimeError):
        return root.absolute()


def select_source(script_root, image_root=IMAGE_ROOT, mount_root=MOUNT_ROOT):
    script_root, image_root, mount_root = map(canonical, (script_root, image_root, mount_root))
    roots = [script_root, image_root]
    if script_root in (image_root, mount_root):
        roots.append(mount_root)
    candidates = [(version, root) for root in dict.fromkeys(roots)
                  if (version := source_version(root)) is not None]
    if not candidates:
        raise RuntimeError("No complete RakMarket source tree. Rebuild the Docker image from main.")
    # Prefer the newest complete tree. On a tie, prefer the immutable image.
    return max(candidates, key=lambda item: (item[0], item[1] == image_root))[1]


def launch():
    root = select_source(Path(__file__).absolute().parent)
    # Resolve the entire package and static assets from the same source tree.
    sys.path.insert(0, str(root))
    print(f"RakMarket source: {root}", flush=True)
    from rakmarket.app import main
    main()


if __name__ == "__main__":
    launch()
