"""Where the skill keeps its runtime state, and the one door into it.

State lives outside the skill folder, because installing or updating the skill replaces that folder (`npx skills add`
removes it before copying): SNS_DATA_DIR when set (tests and contrast runs), else
${XDG_STATE_HOME:-~/.local/state}/agentic-sns/. Every install of the skill on this computer shares it, so a block one
install recorded stops the others. Under it, <platform>/<aside account>/<kind>/ holds one platform's state for one Aside
account (protection, session, a platform's own store); <kind>/ holds what the whole skill shares (handles, images).

An install from before the move kept its state in data/ beside SKILL.md; legacy_dir() names it so it can be imported.
"""
import os
import re
from pathlib import Path

from sns.errors import SnsError

SKILL_DIR = Path(__file__).resolve().parents[2]
_NAME = re.compile(r'[A-Za-z0-9_-]{1,64}')


def data_dir():
    """The state directory: SNS_DATA_DIR, else ${XDG_STATE_HOME:-~/.local/state}/agentic-sns."""
    override = os.environ.get('SNS_DATA_DIR')
    if override:
        return Path(override)
    base = os.environ.get('XDG_STATE_HOME')
    base = Path(base) if base and os.path.isabs(base) else Path.home() / '.local' / 'state'
    return base / 'agentic-sns'


def legacy_dir():
    """This install's data/ from before the state moved, when there is one to import; never with SNS_DATA_DIR (a test
    or contrast run has its own state and must not take in the real one)."""
    if os.environ.get('SNS_DATA_DIR'):
        return None
    old = SKILL_DIR / 'data'
    return old if old.is_dir() and old.resolve() != data_dir().resolve() else None


def _make(path):
    try:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError:
        raise SnsError('blocked', f'The skill\'s state directory {path} cannot be created.',
                       f'Make {data_dir()} writable (or set SNS_DATA_DIR to a writable directory), then retry.',
                       reason='unreadable') from None
    return path


def scope(platform, account, kind):
    """<state>/<platform>/<account>/<kind>/, created private on first use."""
    for name in (platform, account, kind):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError(f'unsafe state path part {name!r}')
    return _make(data_dir() / platform / account / kind)


def shared(kind):
    """<state>/<kind>/ for state the whole skill shares, created private on first use."""
    if not _NAME.fullmatch(kind):
        raise ValueError(f'unsafe state path part {kind!r}')
    return _make(data_dir() / kind)


def out_dir():
    """<state>/out/: where the user's --out collections may go so Read opens them unasked; the skill never removes them."""
    return data_dir() / 'out'


def _within(place, folder, strict, follow=True):
    """Whether `place` is `folder` (unless strict) or below it, by name or, for an existing folder, by identity (a
    disk that ignores case, a folder reached through a link). follow=False judges the folder as itself: when it is a
    link, the folder it points to does not count as it."""
    names = {Path(os.path.normpath(folder))}
    names.add(Path(os.path.realpath(folder)) if follow else Path(os.path.realpath(folder.parent)) / folder.name)
    if any(name in place.parents or (not strict and name == place) for name in names):
        return True
    try:
        identity = os.stat(folder) if follow else os.lstat(folder)
    except OSError:
        return False
    for candidate in place.parents if strict else (place, *place.parents):
        try:
            if os.path.samestat(os.stat(candidate), identity):
                return True
        except OSError:
            continue
    return False


def outside_data(path):
    """Refuse a user file (an --out path) that would sit inside the skill's state directory, or inside an old data/;
    a file strictly below <state>/out/ is the one exception, when the path by its letters, where it opens (every link
    before its last part followed) and where its last part leads all stay there (out itself, a link out of it into the
    state, out being a link into the state, or a climb with .. is refused)."""
    target = Path(path).expanduser().absolute()
    places = (Path(os.path.normpath(target)), Path(os.path.realpath(target.parent)) / target.name,
              Path(os.path.realpath(target)))
    state = data_dir().absolute()
    for data in filter(None, (state, SKILL_DIR / 'data')):
        data = data.absolute()
        for place in places:
            if _within(place, data, False) and \
                    not (data == state and _within(place, out_dir().absolute(), True, follow=False)):
                raise SnsError('argument', f'The --out file would sit inside the skill\'s state directory ({data}).',
                               f'Pass --out a file in {out_dir()}/, or a path outside {data} (and outside the '
                               'skill folder).')
