"""Where Cairn keeps a repository's state: outside the repository, readable only by you.

    ~/.local/state/cairn/<repo>-<hash>/
        data/      cairn.db (ledger, journal, plan cache, memory), signing key,
                   run logs, role files, the STOP file
        wt/<run>/  one git worktree per run, on branch cairn/<run>

Agent sessions and the commands Cairn runs for them work in wt/<run> and are
sandboxed so they can neither read nor write data/. That is what keeps the
journal and the signing key out of reach of the code being judged.
Set CAIRN_STATE_DIR to put the state somewhere else.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..errors import CairnError


def git_top(repo: str) -> Optional[str]:
    """The repository's top folder, or None if git cannot say."""
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def require_repo(repo: str) -> str:
    """The resolved top of the git repository at `repo`; refuse anything else.

    A run needs git for its worktree, and refusing here means a broken git or a
    stray --repo (your home folder, say) never gets agents running in place.
    """
    top = git_top(repo)
    if top is None:
        raise CairnError(f"{Path(repo).resolve()} is not a working git repository "
                         "(run `cairn doctor` to see why)")
    if Path(top).resolve() != Path(repo).resolve():
        raise CairnError(f"run Cairn from the repository's top folder: {top}")
    return str(Path(top).resolve())


def _private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


@dataclass(frozen=True)
class Home:
    repo: Path
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def db(self) -> str:
        return str(self.data / "cairn.db")

    @property
    def stop(self) -> Path:
        return self.data / "STOP"

    @property
    def public_key(self) -> Path:
        return self.data / "signing.pub"

    @property
    def runs(self) -> Path:
        return self.data / "runs"

    @property
    def worktrees(self) -> Path:
        return self.root / "wt"


def state_root(env: Optional[dict] = None) -> Path:
    env = os.environ if env is None else env
    if env.get("CAIRN_STATE_DIR"):
        return Path(env["CAIRN_STATE_DIR"]).expanduser()
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "cairn"


def home_for(repo: str) -> Home:
    """The state for the repository that contains `repo`, from any folder inside it."""
    top = Path(git_top(repo) or repo).resolve()
    tag = hashlib.sha256(str(top).encode()).hexdigest()[:12]
    return Home(top, state_root() / f"{top.name}-{tag}")


def open_home(repo: str) -> tuple[Home, Ed25519PrivateKey]:
    home = home_for(repo)
    _private_dir(state_root())
    _private_dir(home.root)
    _private_dir(home.data)
    _private_dir(home.runs)
    _private_dir(home.worktrees)
    return home, _signing_key(home.data)


def _signing_key(data: Path) -> Ed25519PrivateKey:
    path = data / "signing.key"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return _new_key(data)
    except OSError as exc:
        raise CairnError(f"refusing to load {path}: {exc}") from exc
    with os.fdopen(fd, "rb") as fh:
        info = os.fstat(fh.fileno())
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise CairnError(f"{path} must be yours and readable only by you (chmod 600)")
        return serialization.load_pem_private_key(fh.read(), password=None)


def _new_key(data: Path) -> Ed25519PrivateKey:
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    try:
        fd = os.open(data / "signing.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return _signing_key(data)  # another run created it first; use that one
    with os.fdopen(fd, "wb") as fh:
        fh.write(pem)
    (data / "signing.pub").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return key


def fingerprint(public_pem: bytes) -> str:
    """A short id for a public key, to compare against a copy kept elsewhere."""
    return hashlib.sha256(public_pem).hexdigest()[:16]
